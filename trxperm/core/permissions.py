from trxperm.models import Permission, PermissionKey
from trxperm.utils.addresses import normalize_address

# Numeric protocol facts from tronprotocol/protocol core/Tron.proto (2026-12-05).
CONTRACT_TYPES = dict(
    enumerate(
        [
            "AccountCreateContract",
            "TransferContract",
            "TransferAssetContract",
            "VoteAssetContract",
            "VoteWitnessContract",
            "WitnessCreateContract",
            "AssetIssueContract",
        ]
    )
)
CONTRACT_TYPES.update(
    {
        8: "WitnessUpdateContract",
        9: "ParticipateAssetIssueContract",
        10: "AccountUpdateContract",
        11: "FreezeBalanceContract",
        12: "UnfreezeBalanceContract",
        13: "WithdrawBalanceContract",
        14: "UnfreezeAssetContract",
        15: "UpdateAssetContract",
        16: "ProposalCreateContract",
        17: "ProposalApproveContract",
        18: "ProposalDeleteContract",
        19: "SetAccountIdContract",
        20: "CustomContract",
        30: "CreateSmartContract",
        31: "TriggerSmartContract",
        32: "GetContract",
        33: "UpdateSettingContract",
        41: "ExchangeCreateContract",
        42: "ExchangeInjectContract",
        43: "ExchangeWithdrawContract",
        44: "ExchangeTransactionContract",
        45: "UpdateEnergyLimitContract",
        46: "AccountPermissionUpdateContract",
        48: "ClearABIContract",
        49: "UpdateBrokerageContract",
        51: "ShieldedTransferContract",
        52: "MarketSellAssetContract",
        53: "MarketCancelOrderContract",
        54: "FreezeBalanceV2Contract",
        55: "UnfreezeBalanceV2Contract",
        56: "WithdrawExpireUnfreezeContract",
        57: "DelegateResourceContract",
        58: "UnDelegateResourceContract",
        59: "CancelAllUnfreezeV2Contract",
    }
)


def decode_operations(mask: str) -> list[str]:
    raw = bytes.fromhex(mask)
    if len(raw) != 32:
        raise ValueError("operations must contain exactly 32 bytes")
    return [
        CONTRACT_TYPES.get(n, f"UNKNOWN_CONTRACT_{n}") for n in range(256) if raw[n // 8] & (1 << (n % 8))
    ]


def operation_allowed(permission: Permission, contract_type: str) -> bool | None:
    if permission.type == "Owner":
        return True
    if permission.type == "Witness":
        return False
    if permission.operations is None:
        return None
    return contract_type in decode_operations(permission.operations)


def parse_permission(raw: dict, kind: str, permission_id: int) -> Permission:
    operations = raw.get("operations") if kind == "Active" else None
    if operations is not None:
        decode_operations(operations)
    keys = [PermissionKey(address=k["address"], weight=k["weight"]) for k in raw.get("keys", [])]
    if not keys or len({k.address for k in keys}) != len(keys):
        raise ValueError("Empty or duplicate permission keys")
    return Permission(
        id=permission_id,
        name=raw.get("permission_name", ""),
        type=kind,
        threshold=raw["threshold"],
        operations=operations,
        keys=keys,
    )


def parse_permissions(raw: dict, *, update: bool = False) -> list[Permission]:
    owner = raw.get("owner" if update else "owner_permission")
    witness = raw.get("witness" if update else "witness_permission")
    actives = raw.get("actives" if update else "active_permission", [])
    result = []
    if owner:
        result.append(parse_permission(owner, "Owner", 0))
    elif update:
        raise ValueError("Permission update has no owner")
    elif raw.get("address"):
        # Protocol default; never a third-party relationship. Active mask is NOT guessed.
        result.append(
            Permission(
                id=0,
                name="owner",
                type="Owner",
                threshold=1,
                implicit=True,
                keys=[PermissionKey(address=normalize_address(raw["address"]), weight=1)],
            )
        )
    if witness:
        result.append(parse_permission(witness, "Witness", 1))
    if update and not actives:
        raise ValueError("Permission update has no actives")
    for index, active in enumerate(actives):
        result.append(
            parse_permission(active, "Active", index + 2 if update else active.get("id", index + 2))
        )
    return result
