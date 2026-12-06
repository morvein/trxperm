from trxperm.indexer.parser import permission_updates
from trxperm.providers.trongrid import ProviderError, ProviderPaused, RequestBudgetExceeded


class Scanner:
    def __init__(self, rpc, repository, progress=lambda text: None):
        self.rpc, self.repository, self.progress = rpc, repository, progress

    async def scan(self, start: int, end: int):
        if start < 0 or end < start:
            raise ValueError("Expected explicit nonnegative inclusive block range")
        latest = await self.rpc.latest_block()
        tip = latest["block_header"]["raw_data"]["number"]
        if end > tip:
            raise ValueError(f"End block {end} exceeds solidified height {tip}")
        for number in range(start, end + 1):
            if self.repository.block_status(number) == "OK":
                continue
            self.progress(f"[INDEX] Block {number}/{end}")
            try:
                block = await self.rpc.block(number)
                header = block["block_header"]["raw_data"]
                updates = []
                for position, tx in enumerate(block.get("transactions", [])):
                    if not any(
                        c.get("type") == "AccountPermissionUpdateContract"
                        for c in tx.get("raw_data", {}).get("contract", [])
                    ):
                        continue
                    receipt = await self.rpc.receipt(tx["txID"])
                    if receipt["blockNumber"] != number:
                        raise ProviderError("Receipt block mismatch")
                    updates.extend(permission_updates(tx, receipt, number, position, header["timestamp"]))
                self.repository.save_block(number, block.get("blockID"), updates, self.rpc.endpoint)
            except (RequestBudgetExceeded, ProviderPaused):
                raise
            except (ProviderError, ValueError, KeyError, TypeError) as exc:
                # An unavailable receipt leaves the whole block incomplete, never falsely OK.
                self.repository.skip_block(number, str(exc), self.rpc.endpoint)
                self.progress(f"[INDEX] Block {number}: SKIPPED ({exc})")
        return self.repository.coverage()
