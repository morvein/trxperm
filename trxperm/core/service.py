import asyncio
from itertools import islice

from trxperm.core.history import build_history, state_before
from trxperm.core.permissions import parse_permissions
from trxperm.core.signatures import analyze_signatures
from trxperm.indexer.parser import permission_updates
from trxperm.models import AccountAnalysis
from trxperm.providers.trongrid import ProviderError, ProviderPaused, RequestBudgetExceeded
from trxperm.storage.repositories import now
from trxperm.utils.addresses import normalize_address


class Analyzer:
    def __init__(
        self,
        rpc,
        grid,
        repository,
        *,
        max_pages=2,
        page_size=50,
        refresh=False,
        concurrency=2,
        progress=lambda text: None,
    ):
        self.rpc, self.grid, self.repository = rpc, grid, repository
        self.max_pages, self.page_size, self.refresh = max_pages, page_size, refresh
        self.progress = progress
        self.concurrency = concurrency
        self.results = {}

    async def _resolve(self, account, listed):
        txid = listed["txID"]
        number = listed.get("blockNumber")
        receipt = None
        if number is None:
            receipt = await self.rpc.receipt(txid)
            number = receipt["blockNumber"]
        block = await self.rpc.block(number)
        entries = [(i, tx) for i, tx in enumerate(block.get("transactions", [])) if tx.get("txID") == txid]
        if len(entries) != 1:
            raise ProviderError("Transaction missing or duplicated in solidified block")
        position, tx = entries[0]
        timestamp = block["block_header"]["raw_data"]["timestamp"]
        contracts = tx["raw_data"]["contract"]
        if len(contracts) != 1:
            raise ProviderError("Unexpected contract count")
        contract = contracts[0]
        owner = contract["parameter"]["value"].get("owner_address")
        if not owner or normalize_address(owner) != account:
            self.repository.resolve_transaction(account, txid, None, [], self.rpc.endpoint)
            return None
        updates = []
        if contract["type"] == "AccountPermissionUpdateContract":
            receipt = receipt or await self.rpc.receipt(txid)
            if receipt["blockNumber"] != number:
                raise ProviderError("Receipt block mismatch")
            updates = permission_updates(tx, receipt, number, position, timestamp)
        if tx.get("signature") and not tx.get("raw_data_hex"):
            tx = await self.rpc.transaction(txid)
        signed_data = {k: tx[k] for k in ("txID", "raw_data_hex", "signature") if k in tx}
        signed_data["raw_data"] = {
            "contract": [
                {
                    "type": contract["type"],
                    "Permission_id": contract.get("Permission_id", 0),
                    "parameter": {"value": {"owner_address": account}},
                }
            ]
        }
        observation = [signed_data, number, position, timestamp]
        self.repository.resolve_transaction(account, txid, observation, updates, self.rpc.endpoint)
        return observation

    async def analyze(self, address):
        address = normalize_address(address)
        if address in self.results:
            return self.results[address]
        result = AccountAnalysis(address=address, source=self.rpc.endpoint, fetched_at=now())
        self.progress(f"[TRON] Fetching account permissions: {address}")
        try:
            raw = await self.rpc.account(address)
            if raw:
                result.permissions = parse_permissions(raw)
            else:
                result.status = "NOT_FOUND"
        except RequestBudgetExceeded:
            raise
        except (ProviderError, ValueError, KeyError, TypeError) as exc:
            result.status = "UNAVAILABLE"
            result.warnings.append(str(exc))
        self.repository.put_account(result)
        self.progress("[TRON] Analyzing permission history...")
        transactions = []
        try:
            checkpoint = self.repository.checkpoint(f"history:{address}")
            if checkpoint and not self.refresh and checkpoint.get("source") == self.grid.endpoint:
                max_timestamp = checkpoint["max_timestamp"]
            else:
                latest = await self.rpc.latest_block()
                max_timestamp = latest["block_header"]["raw_data"]["timestamp"]
            transactions, result.history_status = await self.grid.history(
                address,
                max_timestamp,
                max_pages=self.max_pages,
                page_size=self.page_size,
                refresh=self.refresh,
            )
        except RequestBudgetExceeded:
            result.history_status = "PARTIAL_REQUEST_BUDGET"
            result.warnings.append("API request budget exhausted")
            transactions = self.repository.history_transactions(address)
        except (ProviderError, ValueError, KeyError, TypeError) as exc:
            result.history_status = "UNAVAILABLE_OR_PARTIAL"
            result.warnings.append(str(exc))
            transactions = self.repository.history_transactions(address)
        resolved = self.repository.resolved_transactions(address)
        pending = iter(tx for tx in transactions if tx["txID"] not in resolved)
        stopped = False
        while not stopped and (batch := list(islice(pending, self.concurrency))):
            self.progress(
                f"[TRON] Resolving confirmed transactions ({len(resolved)}/{len(transactions)} saved)"
            )
            outcomes = await asyncio.gather(
                *(self._resolve(address, tx) for tx in batch), return_exceptions=True
            )
            for listed, outcome in zip(batch, outcomes, strict=True):
                txid = listed["txID"]
                if isinstance(outcome, (RequestBudgetExceeded, ProviderPaused)):
                    stopped = True
                    result.history_status = (
                        "PARTIAL_REQUEST_BUDGET"
                        if isinstance(outcome, RequestBudgetExceeded)
                        else "PARTIAL_API_PAUSED"
                    )
                    result.warnings.append(str(outcome))
                elif isinstance(outcome, (ProviderError, ValueError, KeyError, TypeError)):
                    result.warnings.append(f"{txid}: {outcome}")
                    if not stopped:
                        result.history_status = "PARTIAL_UNAVAILABLE_TRANSACTIONS"
                elif isinstance(outcome, BaseException):
                    raise outcome
                else:
                    resolved[txid] = outcome
        result.updates = build_history(self.repository.updates(address), self.repository.covered)
        with self.repository.db:
            for update in result.updates:
                self.repository.update_history_comparison(update)
        self.progress("[TRON] Recovering transaction signers...")
        observations = sorted((o for o in resolved.values() if o is not None), key=lambda o: (o[1], o[2]))
        for tx, block, position, timestamp in observations:
            permissions = state_before(result.updates, block, position, self.repository.covered)
            result.signatures.extend(analyze_signatures(tx, address, block, position, timestamp, permissions))
        self.repository.put_signatures(result.signatures, self.rpc.endpoint)
        if result.history_status == "PROVIDER_EXHAUSTED":
            result.warnings.append(
                "Provider pagination exhausted; complete blockchain history is not established"
            )
        self.results[address] = result
        return result
