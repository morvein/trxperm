from trxperm.core.permissions import operation_allowed
from trxperm.models import Signature
from trxperm.utils.addresses import normalize_address
from trxperm.utils.crypto import recover_signer


def analyze_signatures(tx, account, block, position, timestamp, permissions=None):
    contracts = tx.get("raw_data", {}).get("contract", [])
    if len(contracts) != 1:
        raise ValueError("Expected one TRON transaction contract")
    contract = contracts[0]
    value = contract.get("parameter", {}).get("value", {})
    # Only attach observed signatures to the contract's own account, never its recipient.
    if not value.get("owner_address") or normalize_address(value["owner_address"]) != account:
        return []
    pid = contract.get("Permission_id", 0)
    kind = contract.get("type", "UNKNOWN")
    permission = next((p for p in permissions or [] if p.id == pid), None)
    results = []
    for index, signature in enumerate(tx.get("signature", [])):
        result = Signature(
            txid=tx["txID"],
            signature_index=index,
            account=account,
            permission_id=pid,
            transaction_type=kind,
            timestamp=timestamp,
            block=block,
            position=position,
            verification="UNAVAILABLE",
        )
        if not tx.get("raw_data_hex"):
            result.error = "raw_data_hex unavailable; cannot reconstruct hash from JSON"
        else:
            try:
                result.signer = recover_signer(tx["raw_data_hex"], tx["txID"], signature)
                result.verification = "VERIFIED"
                result.self_key = result.signer == account
            except (ValueError, TypeError) as exc:
                result.verification = "INVALID"
                result.error = str(exc)
        if result.verification == "VERIFIED" and permissions is not None:
            if not permission:
                result.authorization = "PERMISSION_ABSENT"
            elif not permission.weight(result.signer):
                result.authorization = "UNAUTHORIZED_KEY"
            else:
                allowed = operation_allowed(permission, kind)
                result.authorization = (
                    ("AUTHORIZED_KEY" if allowed else "OPERATION_DENIED")
                    if allowed is not None
                    else "UNKNOWN"
                )
        results.append(result)
    if permissions is not None:
        valid_keys = {s.signer for s in results if s.verification == "VERIFIED"}
        allowed = operation_allowed(permission, kind) if permission else False
        weight = sum(permission.weight(k) for k in valid_keys) if permission else 0
        meets = (
            (
                len(valid_keys) == len(results)
                and all(s.verification == "VERIFIED" and s.authorization == "AUTHORIZED_KEY" for s in results)
                and bool(permission)
                and weight >= permission.threshold
            )
            if allowed is not None
            else None
        )
        for result in results:
            result.threshold_met = meets
    return results
