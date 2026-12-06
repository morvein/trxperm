from itertools import combinations

from trxperm.models import Relationship


def _evidence(analysis, p, key, update=None, end=None):
    return {
        "account": analysis.address,
        "permission_id": p.id,
        "permission_type": p.type,
        "permission_name": p.name,
        "weight": key.weight,
        "threshold": p.threshold,
        "can_sign_alone": p.can_sign_alone(key.address),
        "operations": p.operations,
        "txid": update.txid if update else None,
        "valid_from": [update.block, update.position] if update else None,
        "valid_until": [end.block, end.position] if end else None,
        "valid_until_timestamp": end.timestamp if end else None,
        "timestamp": update.timestamp if update else None,
        "source": analysis.source,
        "fetched_at": analysis.fetched_at,
        "observation": "HISTORICAL_UPDATE" if update else "CURRENT_SOLIDIFIED_SNAPSHOT",
    }


def _observations(analysis, covered):
    observations = []
    for p in analysis.permissions if analysis.status == "AVAILABLE" else []:
        for k in p.keys:
            observations.append((p.type, k.address, "Current", _evidence(analysis, p, k)))
    for i, update in enumerate(analysis.updates):
        end = analysis.updates[i + 1] if i + 1 < len(analysis.updates) else None
        if end and not covered(update.block, end.block):
            end = None
        for p in update.permissions:
            for k in p.keys:
                observations.append((p.type, k.address, "Historical", _evidence(analysis, p, k, update, end)))
    return observations


def temporal_relation(a, b):
    if a["observation"] == b["observation"] == "CURRENT_SOLIDIFIED_SNAPSHOT":
        return "CO_OBSERVED_CURRENT"  # Reads may occur at slightly different solidified heights.
    sa, ea, sb, eb = (
        tuple(value) if value is not None else None
        for value in (
            a["valid_from"],
            a["valid_until"],
            b["valid_from"],
            b["valid_until"],
        )
    )
    if sa is None or sb is None:
        return "UNKNOWN"
    if sa == sb:
        return "SIMULTANEOUS"
    earlier_end, later_start = (ea, sb) if sa < sb else (eb, sa)
    if earlier_end is None:
        return "UNKNOWN"
    return "SIMULTANEOUS" if later_start < earlier_end else "SEQUENTIAL"


def correlate(analyses, covered=lambda start, end: False):
    result = []
    for a, b in combinations(analyses, 2):
        if a.address == b.address:
            continue
        observations_a, observations_b = _observations(a, covered), _observations(b, covered)
        for owner, other, observations in ((a, b, observations_a), (b, a, observations_b)):
            for kind, key, status, evidence in observations:
                if key == other.address and key != owner.address:
                    result.append(
                        Relationship(
                            accounts=(owner.address, other.address),
                            key=key,
                            type="DIRECT_AUTHORITY",
                            status=status,
                            evidence=[evidence],
                        )
                    )
        for kind_a, key_a, status_a, ev_a in observations_a:
            if kind_a not in ("Owner", "Active"):
                continue
            for kind_b, key_b, status_b, ev_b in observations_b:
                if key_a != key_b or kind_a != kind_b:
                    continue
                current = status_a == status_b == "Current"
                relation = ("SHARED_" if current else "HISTORICAL_") + kind_a.upper()
                result.append(
                    Relationship(
                        accounts=(a.address, b.address),
                        key=key_a,
                        type=relation,
                        status="Current" if current else "Historical",
                        temporal_relation=temporal_relation(ev_a, ev_b),
                        evidence=[ev_a, ev_b],
                    )
                )
        sa = {s.signer for s in a.signatures if s.verification == "VERIFIED"}
        sb = {s.signer for s in b.signatures if s.verification == "VERIFIED"}
        for key in sorted(sa & sb):
            evidence = [
                s.model_dump()
                for x in (a, b)
                for s in x.signatures
                if s.signer == key and s.verification == "VERIFIED"
            ]
            result.append(
                Relationship(
                    accounts=(a.address, b.address),
                    key=key,
                    type="SHARED_SIGNER",
                    status="Observed",
                    evidence=evidence,
                )
            )
    # Retain distinct supporting updates; only remove exact duplicates.
    return list({r.model_dump_json(): r for r in result}.values())
