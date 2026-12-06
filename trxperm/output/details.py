from datetime import UTC, datetime

from trxperm.core.permissions import decode_operations


def utc(milliseconds):
    return (
        datetime.fromtimestamp(milliseconds / 1000, UTC).isoformat()
        if milliseconds is not None
        else "UNKNOWN"
    )


def details(console, record):
    addresses, txids = set(), set()
    if record.get("txid"):
        console.print("Full TXID:")
        console.print(record["txid"], markup=False, soft_wrap=True)
        console.print()

    def walk(value, key="", depth=0):
        prefix = "  " * depth
        name = "TXID" if key == "txid" else key.replace("_", " ").capitalize()
        if isinstance(value, dict):
            if key:
                console.print(f"{prefix}{name}:", markup=False)
            for child_key, child in value.items():
                if depth == 0 and not key and child_key == "txid":
                    txids.add(child)
                    continue
                if child_key == "operations" and child is None:
                    kind = value.get("type") or value.get("permission_type")
                    scope = {"Owner": "All contract types", "Witness": "Block production only"}.get(
                        kind, "Unknown"
                    )
                    console.print(f"{prefix}Operation scope: {scope}", markup=False)
                    continue
                walk(child, child_key, depth + bool(key))
        elif isinstance(value, (list, tuple)):
            console.print(f"{prefix}{name}:" + (" none" if not value else ""), markup=False)
            for index, item in enumerate(value, 1):
                walk(item, str(index), depth + 1)
        else:
            displayed = (
                "Unknown"
                if value is None
                else "Yes"
                if value is True
                else "No"
                if value is False
                else str(value)
            )
            if key in ("timestamp", "valid_until_timestamp") and value is not None:
                displayed = utc(value)
            if key == "operations" and value is not None:
                displayed = f"{value}\n{prefix}  " + ", ".join(decode_operations(value))
            console.print(f"{prefix}{name}: {displayed}", markup=False, soft_wrap=True)
            if isinstance(value, str):
                if value.startswith("T") and len(value) == 34:
                    addresses.add(value)
                if key == "txid" and len(value) == 64:
                    txids.add(value)

    walk(record)
    if addresses or txids:
        console.print("\nTronScan:")
    for address in sorted(addresses):
        console.print(f"https://tronscan.org/#/address/{address}", markup=False, soft_wrap=True)
    for txid in sorted(txids):
        console.print(f"https://tronscan.org/#/transaction/{txid}", markup=False, soft_wrap=True)
