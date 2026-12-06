from trxperm.core.permissions import parse_permissions
from trxperm.providers.trongrid import ProviderError, ProviderPaused, RequestBudgetExceeded
from trxperm.storage.repositories import now
from trxperm.utils.addresses import normalize_address


class ReverseSearch:
    def __init__(self, rpc, repository):
        self.rpc, self.repository = rpc, repository

    async def search(self, address, *, mode="all", limit=100):
        address = normalize_address(address)
        candidates = self.repository.candidates(address)
        results = []
        warnings = []
        pause_reason = None
        for account in sorted(candidates)[:limit]:
            historical = []
            for update in self.repository.updates(account):
                for p in update.permissions:
                    for k in p.keys:
                        if k.address == address:
                            historical.append(
                                {
                                    "txid": update.txid,
                                    "block": update.block,
                                    "position": update.position,
                                    "timestamp": update.timestamp,
                                    "permission_id": p.id,
                                    "type": p.type,
                                    "weight": k.weight,
                                    "threshold": p.threshold,
                                    "operations": p.operations,
                                    "can_sign_alone": p.can_sign_alone(address),
                                }
                            )
            current = []
            checked_at = None
            status = "UNAVAILABLE: current verification paused"
            if pause_reason is None:
                try:
                    raw = await self.rpc.account(account, fresh=True)
                    status = "NOT_FOUND" if not raw else "AVAILABLE"
                    for p in parse_permissions(raw):
                        if weight := p.weight(address):
                            current.append(
                                {
                                    "permission_id": p.id,
                                    "type": p.type,
                                    "weight": weight,
                                    "threshold": p.threshold,
                                    "operations": p.operations,
                                    "can_sign_alone": p.can_sign_alone(address),
                                }
                            )
                    checked_at = now()
                except (RequestBudgetExceeded, ProviderPaused) as exc:
                    pause_reason = str(exc)
                    warnings.append(pause_reason)
                    status = f"UNAVAILABLE: {pause_reason}"
                except (ProviderError, ValueError, KeyError, TypeError) as exc:
                    status = f"UNAVAILABLE: {exc}"
            # Preserve uncertainty instead of declaring unavailable candidates removed.
            if mode == "current" and not current and not status.startswith("UNAVAILABLE"):
                continue
            results.append(
                {
                    "account": account,
                    "key": address,
                    "current_status": status,
                    "current": current,
                    "historical": historical,
                    "source": self.rpc.endpoint,
                    "checked_at": checked_at,
                }
            )
        return {
            "results": results,
            "mode": mode,
            "coverage": self.repository.coverage(),
            "warnings": warnings,
            "candidate_limit_reached": len(candidates) > limit,
            "warning": "Results cover observed updates only; no results do not establish global absence.",
        }
