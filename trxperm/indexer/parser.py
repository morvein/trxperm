from trxperm.core.permissions import parse_permissions
from trxperm.models import PermissionUpdate
from trxperm.utils.addresses import normalize_address


def successful(tx: dict, receipt: dict) -> bool:
    if not receipt or receipt.get("id") != tx.get("txID"):
        return False
    if receipt.get("result", "SUCESS") not in ("SUCESS", "SUCCESS", 0):
        return False
    if receipt.get("receipt", {}).get("result", "SUCCESS") not in ("SUCCESS", 1):
        return False
    return all(r.get("contractRet") == "SUCCESS" for r in tx.get("ret", []))


def permission_updates(tx: dict, receipt: dict, block: int, position: int, timestamp: int):
    if not successful(tx, receipt):
        return []
    result = []
    for contract in tx.get("raw_data", {}).get("contract", []):
        if contract.get("type") != "AccountPermissionUpdateContract":
            continue
        value = contract["parameter"]["value"]
        result.append(
            PermissionUpdate(
                txid=tx["txID"],
                account=normalize_address(value["owner_address"]),
                block=block,
                position=position,
                timestamp=timestamp,
                permissions=parse_permissions(value, update=True),
            )
        )
    return result
