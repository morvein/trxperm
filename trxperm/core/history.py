"""State replacement and conservative chronology across coverage gaps."""

from trxperm.models import PermissionUpdate


def compare_permissions(previous, current):
    if previous is None:
        return [{"type": "PREVIOUS_STATE_UNKNOWN"}]
    before, after = {p.id: p for p in previous}, {p.id: p for p in current}
    changes = []
    for pid in sorted(before.keys() | after.keys()):
        old, new = before.get(pid), after.get(pid)
        if old is None or new is None:
            p = new or old
            changes.append(
                {
                    "type": f"{p.type.upper()}_PERMISSION_" + ("ADDED" if new else "REMOVED"),
                    "permission_id": pid,
                }
            )
            for key in p.keys:
                changes.append(
                    {
                        "type": "KEY_ADDED" if new else "KEY_REMOVED",
                        "permission_id": pid,
                        "address": key.address,
                        "weight": key.weight,
                    }
                )
            continue
        old_keys = {k.address: k.weight for k in old.keys}
        new_keys = {k.address: k.weight for k in new.keys}
        if old.type == "Owner" and old_keys != new_keys:
            changes.append({"type": "OWNER_REPLACED", "permission_id": pid})
        for address in sorted(old_keys.keys() | new_keys.keys()):
            if address not in old_keys:
                changes.append(
                    {
                        "type": "KEY_ADDED",
                        "permission_id": pid,
                        "address": address,
                        "weight": new_keys[address],
                    }
                )
            elif address not in new_keys:
                changes.append(
                    {
                        "type": "KEY_REMOVED",
                        "permission_id": pid,
                        "address": address,
                        "weight": old_keys[address],
                    }
                )
            elif old_keys[address] != new_keys[address]:
                changes.append(
                    {
                        "type": "WEIGHT_CHANGED",
                        "permission_id": pid,
                        "address": address,
                        "before": old_keys[address],
                        "after": new_keys[address],
                    }
                )
        for field, kind in (
            ("threshold", "THRESHOLD_CHANGED"),
            ("operations", "OPERATIONS_CHANGED"),
            ("name", "NAME_CHANGED"),
        ):
            if getattr(old, field) != getattr(new, field):
                changes.append(
                    {
                        "type": kind,
                        "permission_id": pid,
                        "before": getattr(old, field),
                        "after": getattr(new, field),
                    }
                )
    return changes


def build_history(updates: list[PermissionUpdate], covered) -> list[PermissionUpdate]:
    ordered = sorted(updates, key=lambda u: (u.block, u.position))
    result = []
    for index, update in enumerate(ordered):
        previous = None
        if index and covered(ordered[index - 1].block, update.block):
            previous = ordered[index - 1].permissions
        result.append(
            update.model_copy(
                update={"previous": previous, "changes": compare_permissions(previous, update.permissions)}
            )
        )
    return result


def state_before(updates, block, position, covered):
    candidates = [u for u in updates if (u.block, u.position) < (block, position)]
    if not candidates:
        return None
    latest = max(candidates, key=lambda u: (u.block, u.position))
    return latest.permissions if covered(latest.block, block) else None
