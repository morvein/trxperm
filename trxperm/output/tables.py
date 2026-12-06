from rich import box
from rich.table import Table

from trxperm.output.details import details, utc
from trxperm.utils.addresses import short

COMPACT_BOX = box.Box("    \n    \n----\n    \n    \n----\n    \n----\n", ascii=True)


def compact_table(*columns):
    table = Table(box=COMPACT_BOX, padding=(0, 1), pad_edge=False, highlight=False)
    for name in columns:
        table.add_column(name, no_wrap=True)
    return table


def label(value):
    return value.replace("_", " ").capitalize()


def tx_short(value):
    return value[:18] + "..." if len(value) > 21 else value


def time_utc(timestamp):
    return utc(timestamp)[11:19] if timestamp is not None else "Unknown"


def show_coverage(console, coverage):
    if coverage["start_block"] is None:
        console.print("Index: no blocks scanned; cross-account coverage is incomplete.")
        return
    console.print(
        f"Index: blocks {coverage['start_block']}..{coverage['end_block']} | "
        f"processed {coverage['processed_blocks']} | updates {coverage['indexed_updates']}",
        markup=False,
    )
    console.print(
        f"Unavailable {coverage['unavailable_blocks']} | skipped {coverage['skipped_blocks']} | "
        f"gaps {coverage['unrequested_gaps']} | partial coverage",
        markup=False,
    )


def show_account(console, account, records=None):
    records = [] if records is None else records
    console.print(f"\nAccount: {account['address']}", markup=False)
    console.print(
        f"Status: {label(account['status'])} | History: {label(account['history_status'])}",
        markup=False,
    )
    table = compact_table("#", "Permission", "Key (short)", "Weight/need", "Alone", "Key type")
    for permission in account["permissions"]:
        for key in permission["keys"]:
            records.append(
                {"account": account["address"], "permission": permission, "selected_key": key["address"]}
            )
            alone = "No"
            if key["weight"] >= permission["threshold"]:
                alone = (
                    "Scope?" if permission["type"] == "Active" and permission["operations"] is None else "Yes"
                )
            table.add_row(
                str(len(records)),
                f"{permission['type']} ({permission['id']})",
                short(key["address"]),
                f"{key['weight']}/{permission['threshold']}",
                alone,
                "Self" if key["address"] == account["address"] else "External",
            )
    if account["permissions"]:
        console.print(table)
    if account["updates"]:
        table = compact_table("#", "Update TXID (short)", "Block", "Previous state", "Time UTC")
        for update in account["updates"]:
            records.append(update)
            table.add_row(
                str(len(records)),
                tx_short(update["txid"]),
                str(update["block"]),
                "Unknown" if update["previous"] is None else "Compared",
                time_utc(update["timestamp"]),
            )
        console.print(table)
    if account["signatures"]:
        table = compact_table("#", "TXID (short)", "Signer (short)", "Verify", "Auth", "Time UTC")
        auth_labels = {
            "AUTHORIZED_KEY": "Key OK",
            "UNAUTHORIZED_KEY": "Key denied",
            "PERMISSION_ABSENT": "No perm.",
            "OPERATION_DENIED": "Op denied",
            "UNKNOWN": "Unknown",
        }
        for signature in account["signatures"]:
            records.append(signature)
            table.add_row(
                str(len(records)),
                tx_short(signature["txid"]),
                short(signature["signer"]) if signature["signer"] else "Unknown",
                label(signature["verification"]),
                auth_labels.get(signature["authorization"], label(signature["authorization"])),
                time_utc(signature["timestamp"]),
            )
        console.print(table)
        console.print("Auth: historical key authorization; signature verification is separate.")
    console.print(f"Updates: {len(account['updates'])} | Signatures: {len(account['signatures'])}")
    for warning in account["warnings"]:
        console.print(f"! {warning}", markup=False)
    return records


def show_relationships(console, relationships, records=None):
    records = [] if records is None else records
    if relationships:
        table = compact_table("#", "Accounts (short)", "Key (short)", "Relation", "Status", "Temporal")
        for rel in relationships:
            records.append(rel)
            table.add_row(
                str(len(records)),
                "\n".join(short(a) for a in rel["accounts"]),
                short(rel["key"]),
                label(rel["type"]),
                rel["status"],
                label(rel["temporal_relation"]),
            )
        console.print(table)
    console.print(f"Found: {len(relationships)} technical relationship(s)")
    if relationships:
        console.print("A technical relationship does not establish common personal ownership.")
    return records


def show_reverse_results(console, result, records):
    table = compact_table("#", "Account (short)", "Current", "Historical", "Status")
    for item in result["results"]:
        records.append(item)
        table.add_row(
            str(len(records)),
            short(item["account"]),
            str(len(item["current"])) if result["mode"] in ("all", "current") else "-",
            str(len(item["historical"])) if result["mode"] in ("all", "historical") else "-",
            label(item["current_status"].split(":", 1)[0]),
        )
    if result["results"]:
        console.print(table)
    console.print(f"Found: {len(result['results'])} candidate account(s)")


def select_details(console, records):
    while records:
        try:
            answer = console.input("\nEnter # for full details (or Enter to skip) > ").strip()
        except EOFError:
            break
        if not answer:
            break
        if not answer.isascii() or not answer.isdigit() or not 1 <= int(answer) <= len(records):
            console.print(f"Enter a number from 1 to {len(records)}")
            continue
        console.print(f"\nDetails #{answer}:", markup=False)
        details(console, records[int(answer) - 1])
