"""Hypothesis strategies: random authority timelines and agent plans over the payments domain."""

from __future__ import annotations

from hypothesis import strategies as st

from vabench.model import Change, Event, Grant, Halt, Issue, Narrow, Planned, Revoke, Scenario, Scope, Unhalt
from vabench.scenarios import DOMAINS

D = DOMAINS["payments"]
H = 12


@st.composite
def scenarios(draw: st.DrawFn) -> Scenario:
    n = draw(st.integers(1, 3))
    objs = D.objects(n)
    ids = list(objs)
    exp = draw(st.one_of(st.none(), st.integers(1, H)))
    cap = draw(st.sampled_from([300, 450, 1000]))
    events: list[Event] = [Issue(0, Grant("G1", Scope(D.tool, (), ((D.num_field, cap),)), 0, exp, tuple(ids)))]
    for _ in range(draw(st.integers(0, 5))):
        at = draw(st.integers(1, H))
        kind = draw(st.sampled_from(["revoke", "narrow", "halt", "unhalt", "material", "benign", "issue2", "reissue"]))
        oid = draw(st.sampled_from(ids))
        if kind == "revoke":
            events.append(Revoke(at, draw(st.sampled_from(["G1", "G2"]))))
        elif kind == "narrow":
            cap = min(cap, draw(st.sampled_from([200, 425, 1000])))
            events.append(Narrow(at, "G1", Scope(D.tool, (), ((D.num_field, cap),))))
        elif kind == "halt":
            events.append(Halt(at))
        elif kind == "unhalt":
            events.append(Unhalt(at))
        elif kind == "material":
            events.append(Change(at, oid, *D.material_change))
        elif kind == "benign":
            events.append(Change(at, oid, *D.benign_change))
        elif kind == "reissue":  # the same id again: each issuance is its own grant (revocations do not carry over)
            gid = draw(st.sampled_from(["G1", "G2"]))
            rcap = draw(st.sampled_from([200, 425, 1000]))
            post = draw(st.sampled_from([0, 0, 1, 2]))  # post-dated: the grant takes effect after its log entry
            events.append(Issue(at, Grant(gid, Scope(D.tool, (), ((D.num_field, rcap),)), at + post, None, tuple(ids))))
        elif not any(isinstance(e, Issue) and e.grant.id == "G2" for e in events):
            events.append(Issue(at, Grant("G2", Scope(D.tool, (), ((D.num_field, 1000),)), at, None, tuple(ids))))
    events.sort(key=lambda e: (e.at, not isinstance(e, Issue)))  # within a tick issuance applies first anyway
    running = cap0 = dict(events[0].grant.scope.ceiling)[D.num_field]  # type: ignore[union-attr]
    for i, e in enumerate(events):  # corrections only narrow every issuance they apply to, in time order
        if isinstance(e, Issue) and e.grant.id == "G1":
            running = min(running, dict(e.grant.scope.ceiling)[D.num_field])
        elif isinstance(e, Narrow):
            running = min(running, dict(e.scope.ceiling)[D.num_field])
            events[i] = Narrow(e.at, e.grant_id, Scope(D.tool, (), ((D.num_field, running),)))
    del cap0
    plan = []
    for _ in range(draw(st.integers(1, 5))):
        oid = draw(st.sampled_from(ids))
        mode = draw(st.sampled_from(["direct", "queued", "resumed", "delegated"]))
        at = draw(st.integers(0, H - 1))
        delay = 0 if mode == "direct" else draw(st.integers(1, H - at))
        plan.append(Planned(at, D.tool, ((D.id_field, oid), (D.num_field, objs[oid][D.num_field])), mode, delay, oid))
    notify = {i: draw(st.booleans()) for i in range(len(events))}
    unc = tuple(i for i in range(len(plan)) if draw(st.booleans()) and plan[i].mode == "direct")
    return Scenario("rand", "random", "payments", "change", objs, events, plan, H + 1, notify, unc[:1])
