from collections import deque

from trxperm.core.correlation import correlate
from trxperm.providers.trongrid import RequestBudgetExceeded
from trxperm.utils.addresses import normalize_address


async def explore(seeds, analyzer, repository, *, depth=2, max_addresses=25, progress=lambda text: None):
    seeds = list(dict.fromkeys(normalize_address(a) for a in seeds))
    if depth < 0 or max_addresses < len(seeds) or max_addresses < 1:
        raise ValueError("Invalid depth or address limit smaller than seed count")
    queue = deque((address, 0, [address]) for address in seeds)
    scheduled = set(seeds)
    analyses, paths, warnings = [], {}, []
    while queue:
        address, level, path = queue.popleft()
        progress(f"[INDEX] Depth: {level}/{depth}; addresses: {len(analyses) + 1}/{max_addresses}")
        try:
            result = await analyzer.analyze(address)
        except RequestBudgetExceeded as exc:
            warnings.append(str(exc))
            break
        analyses.append(result)
        paths[address] = path
        if level >= depth:
            continue
        neighbors = {k.address for p in result.permissions for k in p.keys}
        neighbors.update(k.address for u in result.updates for p in u.permissions for k in p.keys)
        neighbors.update(s.signer for s in result.signatures if s.verification == "VERIFIED")
        neighbors.update(repository.candidates(address))
        for neighbor in sorted(neighbors - scheduled):
            if len(scheduled) >= max_addresses:
                if "Address limit reached; recursive exploration is partial" not in warnings:
                    warnings.append("Address limit reached; recursive exploration is partial")
                break
            scheduled.add(neighbor)
            queue.append((neighbor, level + 1, path + [neighbor]))
    relationships = correlate(analyses, repository.covered)
    repository.put_relationships(relationships)
    return {
        "analyses": [a.model_dump() for a in analyses],
        "relationships": [r.model_dump() for r in relationships],
        "paths": paths,
        "coverage": repository.coverage(),
        "warnings": warnings,
        "interpretation": "Each relationship is direct evidence between its listed accounts. A path is indirect discovery only.",
    }
