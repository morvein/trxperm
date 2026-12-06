"""Bounded read-only transport and resumable TronGrid v1 pagination."""

import asyncio
import hashlib
import json
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from urllib.parse import urlsplit

import httpx


class ProviderError(RuntimeError):
    pass


class RequestBudgetExceeded(ProviderError):
    pass


class ProviderPaused(ProviderError):
    """The provider rejected continued requests for this run."""


def retry_after_seconds(value):
    if not value:
        return 0
    try:
        seconds = float(value)
        return max(0, seconds) if isfinite(seconds) else 0
    except ValueError:
        try:
            return max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0


def rate_limit_payload(data):
    return isinstance(data, dict) and (
        str(data.get("statusCode")) == "429"
        or any(
            word in str(data.get("Error") or data.get("error") or "").lower()
            for word in ("rate limit", "rate exceeded", "frequency", "credit", "quota")
        )
    )


@dataclass
class Settings:
    rpc_endpoint: str = "https://api.trongrid.io"
    grid_endpoint: str = "https://api.trongrid.io"
    api_key: str = ""
    timeout: float = 30
    concurrency: int = 2
    requests_per_second: float = 1
    max_requests: int = 500
    retries: int = 4
    cache_ttl: float = 60
    backoff: float = 1

    def __post_init__(self):
        if not all(
            isfinite(n) for n in (self.timeout, self.requests_per_second, self.cache_ttl, self.backoff)
        ):
            raise ValueError("Timeout, rate, cache TTL and backoff must be finite")
        if min(self.timeout, self.concurrency, self.requests_per_second, self.max_requests) <= 0:
            raise ValueError("Timeout, concurrency, rate and request budget must be positive")
        if self.retries < 0 or self.cache_ttl < 0 or self.backoff < 0:
            raise ValueError("Retries, cache TTL and backoff cannot be negative")
        for url in (self.rpc_endpoint, self.grid_endpoint):
            parsed = urlsplit(url)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "Endpoint must be an HTTP(S) base URL without credentials, query or fragment"
                )


class Transport:
    def __init__(self, settings, repository, client=None):
        self.settings = settings
        self.repository = repository
        self.client = client or httpx.AsyncClient(timeout=settings.timeout, follow_redirects=False)
        self.semaphore = asyncio.Semaphore(settings.concurrency)
        self.rate_lock = asyncio.Lock()
        self.next_request = 0.0
        self.requests = 0
        self.paused = {}

    async def close(self):
        await self.client.aclose()

    async def _pace(self, origin):
        async with self.rate_lock:
            if origin in self.paused:
                raise ProviderPaused(self.paused[origin])
            if self.requests >= self.settings.max_requests:
                raise RequestBudgetExceeded("API request budget exhausted; saved progress can be resumed")
            await asyncio.sleep(max(0, self.next_request - time.monotonic()))
            if origin in self.paused:
                raise ProviderPaused(self.paused[origin])
            self.requests += 1
            self.next_request = time.monotonic() + 1 / self.settings.requests_per_second

    async def request(self, base, path, *, body=None, params=None, ttl=None, fresh=False):
        # Paths come only from fixed read-only provider methods, never pagination links.
        method = "POST" if body is not None else "GET"
        url = base.rstrip("/") + path
        parsed = urlsplit(base)
        origin = (parsed.scheme, parsed.netloc)
        grid = urlsplit(self.settings.grid_endpoint)
        key = hashlib.sha256(json.dumps([url, body, params], sort_keys=True).encode()).hexdigest()
        if not fresh:
            cached = self.repository.cache_get(key)
            if cached is not None:
                return cached
        retry_error = "Request failed"
        rate_limited = False
        for attempt in range(self.settings.retries + 1):
            delay = min(60, self.settings.backoff * 2 ** min(attempt, 10)) + random.uniform(
                0, self.settings.backoff
            )
            rate_limited = False
            try:
                async with self.semaphore:
                    await self._pace(origin)
                    headers = {}
                    # Do not leak a TronGrid credential to a custom RPC host.
                    if (
                        self.settings.api_key
                        and origin == (grid.scheme, grid.netloc)
                        and grid.scheme == "https"
                    ):
                        headers["TRON-PRO-API-KEY"] = self.settings.api_key
                    response = await self.client.request(
                        method, url, json=body, params=params, headers=headers, timeout=self.settings.timeout
                    )
                rate_limited = response.status_code == 429
                if response.status_code == 403:
                    try:
                        rate_limited = rate_limit_payload(response.json())
                    except ValueError:
                        pass
                    if not rate_limited:
                        message = f"HTTP 403 at {path}; check API key/quota and wait before resuming"
                        self.paused[origin] = message
                        raise ProviderPaused(message)
                if rate_limited or response.status_code in (503, 502, 504, 500):
                    retry_error = f"HTTP {response.status_code} at {path}"
                    delay = max(
                        delay,
                        retry_after_seconds(response.headers.get("Retry-After")),
                        5 if response.status_code == 403 else 0,
                    )
                else:
                    response.raise_for_status()
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise ProviderError(f"Invalid JSON at {path}") from exc
                    if not isinstance(data, dict):
                        raise ProviderError(f"Expected JSON object at {path}")
                    error = data.get("Error") or data.get("error")
                    if error or data.get("success") is False:
                        rate_limited = rate_limit_payload(data)
                        if rate_limited:
                            retry_error = f"API rate limit at {path}"
                            delay = max(delay, 5)
                        else:
                            raise ProviderError(f"API rejected read at {path}")
                    else:
                        if data:  # Empty node responses must not become immutable negative cache entries.
                            self.repository.cache_put(
                                key, data, self.settings.cache_ttl if ttl is None else ttl
                            )
                        return data
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                retry_error = f"{type(exc).__name__} at {path}"
            except httpx.HTTPStatusError as exc:
                raise ProviderError(f"HTTP {exc.response.status_code} at {path}") from exc
            if rate_limited:
                self.next_request = max(self.next_request, time.monotonic() + delay)
            if attempt < self.settings.retries:
                await asyncio.sleep(delay)
        if rate_limited:
            message = f"{retry_error}; retries exhausted, wait before resuming"
            self.paused[origin] = message
            raise ProviderPaused(message)
        raise ProviderError(f"{retry_error}; retries exhausted")


class TronGrid:
    def __init__(self, transport):
        self.transport = transport
        self.repository = transport.repository
        self.endpoint = transport.settings.grid_endpoint

    async def history(self, address, max_timestamp, *, max_pages=2, page_size=50, refresh=False):
        name = f"history:{address}"
        checkpoint = self.repository.checkpoint(name)
        if refresh or not checkpoint or checkpoint.get("source") != self.endpoint:
            checkpoint = {
                "max_timestamp": max_timestamp,
                "fingerprint": None,
                "page_size": page_size,
                "complete": False,
                "seen": [],
                "source": self.endpoint,
            }
        if checkpoint["complete"]:
            return self.repository.history_transactions(address), "PROVIDER_EXHAUSTED"
        params = {
            "only_confirmed": "true",
            "only_from": "true",
            "limit": checkpoint["page_size"],
            "order_by": "block_timestamp,asc",
            "max_timestamp": checkpoint["max_timestamp"],
        }
        for _ in range(max_pages):
            if checkpoint["fingerprint"]:
                params["fingerprint"] = checkpoint["fingerprint"]
            response = await self.transport.request(
                self.endpoint, f"/v1/accounts/{address}/transactions", params=params
            )
            transactions = response.get("data")
            if not isinstance(transactions, list) or any(
                not isinstance(tx, dict) or not isinstance(tx.get("txID"), str) for tx in transactions
            ):
                raise ProviderError("History response has invalid transaction data")
            meta = response.get("meta", {})
            if not isinstance(meta, dict):
                raise ProviderError("History response has invalid pagination metadata")
            fingerprint = meta.get("fingerprint")
            if fingerprint is not None and not isinstance(fingerprint, str):
                raise ProviderError("History response has an invalid fingerprint")
            if not fingerprint and isinstance(meta.get("links"), dict) and meta["links"].get("next"):
                raise ProviderError("History response provides a next page without a fingerprint")
            if fingerprint and fingerprint in checkpoint["seen"]:
                raise ProviderError("Pagination fingerprint repeated; refusing an infinite loop")
            if fingerprint:
                checkpoint["seen"].append(fingerprint)
            checkpoint["fingerprint"] = fingerprint
            checkpoint["complete"] = not fingerprint
            self.repository.history_page(address, transactions, checkpoint, self.endpoint)
            if checkpoint["complete"]:
                break
        status = "PROVIDER_EXHAUSTED" if checkpoint["complete"] else "PARTIAL_PAGE_LIMIT"
        return self.repository.history_transactions(address), status
