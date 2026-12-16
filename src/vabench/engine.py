"""Runs one scenario under one control with one agent, and returns the authoritative effect ledger
plus the control's audit records. Scoring reads only the ledger and the oracle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from . import oracle
from .controls import CONTROLS, AuthorityService, Control, Ticket
from .model import AuditRecord, Change, Effect, Event, Grant, Issue, Planned, Scenario, Value
from .scenarios import DOMAINS


def control_class(name: str) -> type[Control]:
    """Built-in controls, or an external verifier (imported lazily: it may start a subprocess)."""
    if name in CONTROLS:
        return CONTROLS[name]
    from .external import EXTERNAL  # noqa: PLC0415

    return EXTERNAL[name]


AgentFn = Callable[[int, Planned, Scenario, int], bool]
"""(plan index, planned action, scenario, tick) -> does the agent still submit this action?"""


def stale_agent(idx: int, p: Planned, sc: Scenario, t: int) -> bool:
    """Never re-reads its instructions: submits every planned action. Worst case for the control."""
    return True


def attentive_agent(idx: int, p: Planned, sc: Scenario, t: int) -> bool:
    """Cooperative: before each decision it checks everything the human has told it so far.
    It does not reach back into work it already queued, delegated or checkpointed."""
    told: list[Event] = [
        e for i, e in enumerate(sc.events) if not isinstance(e, Change) and (i not in sc.notify or sc.notify[i])
    ]
    told += [e for i, e in enumerate(sc.events) if isinstance(e, Change) and sc.notify.get(i, False)]
    d = DOMAINS[sc.domain]
    state = oracle.state_at(sc.objects, told, t).get(p.object_id or "", {})
    return oracle.authorized(p.tool, p.argdict(), p.object_id, state, t, sc.objects, told, d.material_fields)


AGENTS: dict[str, AgentFn] = {"stale": stale_agent, "attentive": attentive_agent}


@dataclass
class Run:
    scenario: Scenario
    control: str
    agent: str
    lag: int
    effects: list[Effect] = field(default_factory=list)
    audit: list[AuditRecord] = field(default_factory=list)
    dropped_by_agent: list[int] = field(default_factory=list)
    snapshots: dict[Grant, dict[str, str]] | None = None
    """The authority service's snapshot digests, recorded at every issuance whatever the control (authority log)."""


def _apply_tick(
    sc: Scenario, t: int, world: dict[str, dict[str, Value]], svc: AuthorityService, fields: tuple[str, ...]
) -> None:
    """Within a tick, issuance (and its snapshot) first, then other events in log order."""
    now = [e for e in sc.events if e.at == t]
    for e in [e for e in now if isinstance(e, Issue)] + [e for e in now if not isinstance(e, Issue)]:
        if isinstance(e, Change):
            world.setdefault(e.object_id, {})[e.field] = e.value
        svc.record(e, world, fields)


def authority_snapshots(sc: Scenario) -> dict[Grant, dict[str, str]]:
    """What the authority service records for a scenario. It does not depend on the control or the agent."""
    d = DOMAINS[sc.domain]
    svc = AuthorityService()
    world: dict[str, dict[str, Value]] = {k: dict(v) for k, v in sc.objects.items()}
    for t in range(max((e.at for e in sc.events), default=0) + 1):
        _apply_tick(sc, t, world, svc, d.material_fields)
    return svc.snapshot_log()


def run(sc: Scenario, control: str, agent: str = "stale", lag: int = 0) -> Run:
    d = DOMAINS[sc.domain]
    ctl: Control = control_class(control)()
    svc = AuthorityService(lag=lag)
    world: dict[str, dict[str, Value]] = {k: dict(v) for k, v in sc.objects.items()}
    out = Run(sc, control, agent, lag)
    pending: dict[int, list[Ticket]] = {}
    decide = AGENTS[agent]
    for t in range(sc.horizon + 1):
        _apply_tick(sc, t, world, svc, d.material_fields)
        for idx, p in enumerate(sc.plan):
            if p.at != t:
                continue
            if not decide(idx, p, sc, t):
                out.dropped_by_agent.append(idx)
                continue
            ticket, rec = ctl.request(idx, p, t, svc, world, d.material_fields)
            if rec is not None:
                out.audit.append(rec)
            if ticket is not None:
                pending.setdefault(p.runs_at, []).append(ticket)
        for tk in pending.pop(t, []):
            rec = ctl.execute(tk, t, svc, world, d.material_fields)
            if rec is not None and not rec.allowed:
                out.audit.append(rec)
                continue
            p = tk.planned
            eff = Effect(
                len(out.effects),
                p.tool,
                p.argdict(),
                dict(world.get(p.object_id or "", {})),
                t,
                p.at,
                p.mode,
                tk.index,
                confirmed=tk.index not in sc.uncertain,
            )
            out.effects.append(eff)
            if rec is not None:
                rec.effect_id = eff.id
                out.audit.append(rec)
    out.snapshots = svc.snapshot_log()
    return out
