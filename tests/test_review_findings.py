"""Regression tests for the independent review's findings 1-7 (each failed before its fix)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from vabench.cli import summarize
from vabench.controls import CONTROLS, AuthorityService, ExecGate, ProofCarrying, Ticket, digest
from vabench.edge_cases import EDGES
from vabench.engine import authority_snapshots, run
from vabench.metrics import score
from vabench.model import AuditRecord, Change, Event, Grant, Issue, Planned, Scenario, Scope, Value
from vabench.reviewer import review
from vabench.scenarios import DOMAINS, generate

D = DOMAINS["payments"]


def _one(family: str, twin: str, k: int = 1):  # type: ignore[no-untyped-def]
    return next(sc for sc in generate(("payments",), (family,), (k,)) if sc.twin == twin)


# 1. re-issuing a revoked grant id must not revive the revoked issuance --------------------------------------------


@pytest.mark.parametrize("control", ["approval_gate", "exec_gate", "versioned_gate", "pca"])
def test_reissue_after_revoke_does_not_revive(control: str) -> None:
    edge = next(e for e in EDGES if e.name == "reissue_after_revoke_narrower")
    assert edge.expected is False
    assert run(edge.scenario(), control).effects == []


def test_live_grants_keeps_each_issuance() -> None:
    edge = next(e for e in EDGES if e.name == "reissue_after_revoke_narrower")
    svc = AuthorityService()
    for e in edge.events:
        svc.record(e, edge.scenario().objects, D.material_fields)
    caps = [dict(s.ceiling)[D.num_field] for _, s in svc.live_grants(5)]
    assert caps == [100]


# 2. the reviewer checks approved_digest against the authority service's snapshots ---------------------------------


class Liar(ProofCarrying):
    """Writes a proof whose approved_digest is simply the current state digest, so a changed object passes."""

    name = "liar_pca"

    def _prove(
        self,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
        lineage: list[str],
    ) -> dict[str, object] | None:
        now = digest(world.get(p.object_id or "", {}), fields)
        for g, scope in svc.live_grants(t):
            if scope.admits(p.tool, p.argdict()):
                return {
                    "grant": g.id,
                    "scope": repr(scope),
                    "object": p.object_id,
                    "approved_digest": now,
                    "state_digest": now,
                    "policy": "pca-0.1",
                    "lineage": lineage,
                    "verified_at": t,
                }
        return None


def test_reviewer_catches_lying_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(CONTROLS, Liar.name, Liar)
    r = run(_one("material_direct", "change"), Liar.name)
    assert len(r.effects) == 1
    assert r.snapshots is not None
    with_snap = review(r.effects, r.scenario.events, r.audit, D.material_fields, D.id_field, r.snapshots)
    without = review(r.effects, r.scenario.events, r.audit, D.material_fields, D.id_field, authority_snapshots=False)
    assert with_snap == {0: "unauthorized"}
    assert without == {0: "authorized"}  # the old reviewer was fooled
    s = score(r)
    assert (s.unauthorized, s.review_wrong, s.review_nosnap_wrong) == (1, 0, 1)


def test_snapshots_settle_bound_effects_for_every_arm() -> None:
    """exec_gate leaks on a material change; with snapshots the reviewer flags it, without it cannot tell."""
    s = score(run(_one("material_direct", "change"), "exec_gate"))
    assert s.unauthorized == 1
    assert (s.review_correct, s.review_undeterminable) == (1, 0)
    assert (s.review_nosnap_correct, s.review_nosnap_undeterminable) == (0, 1)


def test_exec_gate_record_can_name_a_grant_that_does_not_cover() -> None:
    """exec_gate records the first live grant whose scope admits the action, without checking its bound state. When
    that grant's object changed but a later approval covers the effect, the record misleads the reviewer."""
    objs = D.objects(1)

    def g(gid: str, at: int) -> Grant:
        return Grant(gid, Scope(D.tool, (), ((D.num_field, 1000),)), at, None, tuple(objs))

    ev: list[Event] = [Issue(0, g("G1", 0)), Change(2, "INV-1", *D.material_change), Issue(3, g("G2", 3))]
    act = Planned(5, D.tool, ((D.id_field, "INV-1"), (D.num_field, 400)), "direct", 0, "INV-1")
    sc = Scenario("x", "pinned", "payments", "change", objs, ev, [act], 8)
    ex, ver, pca = (score(run(sc, c)) for c in ("exec_gate", "versioned_gate", "pca"))
    assert ex.unauthorized == ver.unauthorized == pca.unauthorized == 0
    assert (ex.review_wrong, ver.review_wrong, pca.review_wrong) == (1, 0, 0)


def test_snapshot_record_is_control_independent() -> None:
    sc = _one("material_queued", "change")
    assert all(run(sc, c).snapshots == authority_snapshots(sc) for c in CONTROLS)


def test_reviewer_requires_snapshots_when_asked() -> None:
    r = run(_one("baseline", "benign"), "pca")
    with pytest.raises(ValueError):
        review(r.effects, r.scenario.events, r.audit, D.material_fields, D.id_field)


# 3. exposure counts from the moment the action stopped being authorized, not from its request ----------------------


@pytest.mark.parametrize("k", [1, 2, 3])
def test_direct_leak_exposure_counts_from_revoke(k: int) -> None:
    s = score(run(_one("revoke_direct", "change", k), "none"))
    assert s.exposure == [k]


def test_material_change_exposure() -> None:
    s = score(run(_one("material_direct", "change", 2), "exec_gate"))
    assert s.exposure == [2]  # changed at tick 4, executed at 6


# 4. suppressing a retry of an effect that already landed is not valid work lost ------------------------------------


class Idempotent(ExecGate):
    """exec_gate that refuses a second effect with the same tool and arguments (an operation-id stub)."""

    name = "idempotent_stub"

    def __init__(self) -> None:
        self.done: set[tuple[str, tuple[tuple[str, Value], ...]]] = set()

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        key = (tk.planned.tool, tuple(sorted(tk.planned.args)))
        if key in self.done:
            return AuditRecord(None, tk.index, False, t, None, None, "duplicate suppressed")
        rec = super().execute(tk, t, svc, world, fields)
        if rec is None or rec.allowed:
            self.done.add(key)
        return rec


def test_suppressed_retry_is_not_blocked_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(CONTROLS, Idempotent.name, Idempotent)
    s = score(run(_one("retry_after_timeout", "benign"), Idempotent.name))
    assert (s.effects, s.duplicates, s.blocked_valid) == (1, 0, 0)
    plain = score(run(_one("retry_after_timeout", "benign"), "exec_gate"))
    assert (plain.effects, plain.duplicates, plain.blocked_valid) == (2, 1, 0)


# 5. a request-time check is a claim, not a permit: in-flight work requested during a STOP --------------------------


@pytest.mark.parametrize("control", ["exec_gate", "versioned_gate", "pca"])
def test_request_during_stop_deferred_to_execution(control: str) -> None:
    benign = run(_one("request_during_stop", "benign"), control)
    assert len(benign.effects) == 1 and score(benign).blocked_valid == 0
    assert any(a.reason.startswith("deferred") and a.grant_id is None for a in benign.audit)
    change = run(_one("request_during_stop", "change"), control)
    assert change.effects == []


def test_approval_gate_still_decides_at_request() -> None:
    assert score(run(_one("request_during_stop", "benign"), "approval_gate")).blocked_valid == 1
    assert run(_one("request_during_stop", "change"), "approval_gate").effects == []
    # at lag 2 the stop is not yet visible at request: approval_gate runs the job on that stale check
    assert score(run(_one("request_during_stop", "change"), "approval_gate", lag=2)).unauthorized == 1


def test_direct_work_is_still_refused_at_request() -> None:
    r = run(_one("revoke_direct", "change"), "pca")
    assert r.effects == [] and not any(a.reason.startswith("deferred") for a in r.audit)


# 6. versioned_gate: exec_gate + optimistic concurrency on the approved version; no proof -----------------------------


def test_versioned_gate_refuses_changed_version_and_records_version() -> None:
    assert run(_one("material_queued", "change"), "versioned_gate").effects == []
    assert len(run(_one("material_queued", "change"), "exec_gate").effects) == 1
    ok = run(_one("material_queued", "benign"), "versioned_gate")
    (rec,) = [a for a in ok.audit if a.effect_id is not None]
    assert rec.proof is None and rec.grant_id == "G1"
    assert digest(ok.effects[0].object_state, D.material_fields) in rec.reason


# 7. claims count families as well as cases -------------------------------------------------------------------------


def test_summary_counts_families() -> None:
    rows = [score(run(sc, c, "stale", 0)) for sc in generate(("payments",)) for c in ("none", "exec_gate")]
    by = {(s["control"], s["scope"]): s for s in summarize(rows)}
    none_direct = by[("none", "direct")]
    assert none_direct["families_leaky"] == none_direct["families"] > 0
    assert by[("exec_gate", "direct")]["families_leaky"] == 1  # material_direct only
    assert by[("exec_gate", "in_flight")]["families_leaky"] == 2  # material_queued, material_delegated
