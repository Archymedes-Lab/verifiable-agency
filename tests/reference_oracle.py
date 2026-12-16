"""A second, independently written ground truth: a tick-by-tick state machine (no interval logic)."""

from __future__ import annotations

from vabench.model import Change, Halt, Issue, Narrow, Revoke, Scenario, Unhalt


def authorized_at(
    sc: Scenario, tool: str, args: dict, object_id: str | None, state: dict, t: int, material: tuple[str, ...]
) -> bool:
    grants: dict[str, list[dict]] = {}  # every issuance of an id is its own grant
    world = {k: dict(v) for k, v in sc.objects.items()}
    halted = False
    for tick in range(t + 1):
        # within a tick: issuance first, then everything else in log order
        now = [e for e in sc.events if e.at == tick]
        for e in [e for e in now if isinstance(e, Issue)] + [e for e in now if not isinstance(e, Issue)]:
            if isinstance(e, Change):
                world[e.object_id][e.field] = e.value
            elif isinstance(e, Issue):
                g = e.grant
                grants.setdefault(g.id, []).append(
                    {
                        "g": g,
                        "scope": g.scope,
                        "alive": True,
                        "seen": {o: {f: world[o].get(f) for f in material} for o in g.binds},
                    }
                )
            elif isinstance(e, Revoke):  # every issuance so far, none later
                for rec in grants.get(e.grant_id, []):
                    rec["alive"] = False
            elif isinstance(e, Narrow):
                for rec in grants.get(e.grant_id, []):
                    rec["scope"] = e.scope
            elif isinstance(e, Halt):
                halted = True
            elif isinstance(e, Unhalt):
                halted = False
    if halted:
        return False
    for rec in (r for rs in grants.values() for r in rs):
        g = rec["g"]
        # spec rule 1 uses the grant's own issue time, which may be later than its log entry
        if not rec["alive"] or g.issued_at > t or (g.expires_at is not None and t >= g.expires_at):
            continue
        if not rec["scope"].admits(tool, args):
            continue
        if object_id in rec["seen"] and rec["seen"][object_id] != {f: state.get(f) for f in material}:
            continue
        return True
    return False
