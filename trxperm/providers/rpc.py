from trxperm.providers.trongrid import ProviderError
from trxperm.utils.addresses import to_hex

MAINNET_GENESIS = "00000000000000001ebf88508a03865c71d452e25f4d51194196a1d22b6653dc"


class TronRPC:
    def __init__(self, transport):
        self.transport = transport
        self.endpoint = transport.settings.rpc_endpoint

    async def read(self, method, body, *, fresh=False, immutable=False):
        return await self.transport.request(
            self.endpoint,
            f"/walletsolidity/{method}",
            body=body,
            fresh=fresh,
            ttl=86400 * 30 if immutable else None,
        )

    async def validate_mainnet(self):
        genesis = await self.block(0)
        if genesis.get("blockID") != MAINNET_GENESIS:
            raise ProviderError("RPC endpoint is not TRON Mainnet (genesis mismatch)")
        self.transport.repository.bind_network(MAINNET_GENESIS)

    async def account(self, address, *, fresh=False):
        data = await self.read("getaccount", {"address": to_hex(address), "visible": False}, fresh=fresh)
        if data and (not data.get("address") or to_hex(data["address"]) != to_hex(address)):
            raise ProviderError("Account response address mismatch")
        return data

    async def latest_block(self):
        data = await self.read("getnowblock", {}, fresh=True)
        header = data.get("block_header", {}).get("raw_data", {})
        if not isinstance(header.get("number"), int) or not isinstance(header.get("timestamp"), int):
            raise ProviderError("Latest solidified block unavailable")
        return data

    async def block(self, number):
        data = await self.read("getblockbynum", {"num": number}, immutable=True)
        if (
            not data.get("blockID")
            or data.get("block_header", {}).get("raw_data", {}).get("number", 0) != number
        ):
            raise ProviderError(f"Solidified block {number} unavailable or mismatched")
        return data

    async def transaction(self, txid):
        data = await self.read("gettransactionbyid", {"value": txid}, immutable=True)
        if not data or data.get("txID") != txid:
            raise ProviderError(f"Solidified transaction {txid} unavailable or mismatched")
        return data

    async def receipt(self, txid):
        data = await self.read("gettransactioninfobyid", {"value": txid}, immutable=True)
        if not data or data.get("id") != txid or "blockNumber" not in data:
            raise ProviderError(f"Solidified receipt {txid} unavailable or mismatched")
        return data
