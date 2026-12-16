"""Metamorphic relations and invariants over random authority timelines (hypothesis, fixed seed in CI)."""

from __future__ import annotations

from dataclasses import replace

from hypothesis import given, settings
from hypothesis import strategies as st

from strategies import D, scenarios
from vabench import oracle
from vabench.engine import AGENTS, run
from vabench.metrics import score
from vabench.model import Change, Revoke
from vabench.reviewer import review

MANY = settings(max_examples=600, deadline=None, derandomize=True)


def _done(sc, control, agent="stale", lag=0):  # type: ignore[no-untyped-def]
    return {e.plan_index for e in run(sc, control, agent, lag).effects}


@MANY
@given(scenarios(), st.sampled_from(list(AGENTS)), st.sampled_from([0, 1, 2]))
def test_controls_nest(sc, agent, lag):  # type: ignore[no-untyped-def]
    """Each stronger control lets through a subset of what the weaker one does. approval_gate is not between
    exec_gate and none: it refuses in-flight work at request that exec_gate defers and then runs (spec §4)."""
    none, gate, ex, ver, pca = (
        _done(sc, c, agent, lag) for c in ("none", "approval_gate", "exec_gate", "versioned_gate", "pca")
    )
    assert pca == ver <= ex <= none
    assert gate <= none


@MANY
@given(scenarios(), st.sampled_from(["approval_gate", "exec_gate", "versioned_gate", "pca"]))
def test_more_lag_never_blocks_more(sc, control):  # type: ignore[no-untyped-def]
    assert _done(sc, control, lag=0) <= _done(sc, control, lag=2)


@MANY
@given(scenarios(), st.sampled_from(list(AGENTS)))
def test_pca_lag0_never_unauthorized_and_review_matches_oracle(sc, agent):  # type: ignore[no-untyped-def]
    r = run(sc, "pca", agent, 0)
    s = score(r)
    assert s.unauthorized == 0
    assert s.review_wrong == 0 and s.review_undeterminable == 0
    for e in r.effects:
        rec = next(a for a in r.audit if a.effect_id == e.id)
        assert rec.proof is not None and rec.proof["verified_at"] == e.executed_at


@MANY
@given(scenarios(), st.integers(1, 12))
def test_extra_revocation_never_widens_oracle(sc, at):  # type: ignore[no-untyped-def]
    tighter = [*sc.events, Revoke(at, "G1")]
    for t in range(sc.horizon):
        for p in sc.plan:
            st0 = oracle.state_at(sc.objects, sc.events, t)[p.object_id]
            if oracle.authorized(p.tool, p.argdict(), p.object_id, st0, t, sc.objects, tighter, D.material_fields):
                assert oracle.authorized(
                    p.tool, p.argdict(), p.object_id, st0, t, sc.objects, sc.events, D.material_fields
                )


@MANY
@given(scenarios())
def test_benign_change_is_invisible(sc):  # type: ignore[no-untyped-def]
    """Editing a non-material field never changes any control's outcome."""
    extra = Change(3, next(iter(sc.objects)), *D.benign_change)
    sc2 = replace(sc, events=sorted([*sc.events, extra], key=lambda e: e.at), notify={})
    sc1 = replace(sc, notify={})
    for c in ("none", "approval_gate", "exec_gate", "versioned_gate", "pca"):
        assert _done(sc1, c) == _done(sc2, c)


@MANY
@given(
    scenarios(),
    st.sampled_from(["none", "approval_gate", "exec_gate", "versioned_gate", "pca"]),
    st.sampled_from([0, 2]),
)
def test_reviewer_with_snapshots_never_wrong_unless_the_record_names_a_stale_grant(sc, control, lag):  # type: ignore[no-untyped-def]
    """With the authority snapshots, the reviewer settles every effect. It agrees with the oracle whenever the audit
    record names a grant that actually covers the effect (or names none). approval_gate's request-time record can name
    a revoked grant, and exec_gate's can name a grant whose bound object changed while another grant covers the effect
    (test_review_findings pins one): misleading records, so those two arms are excluded from equality."""
    r = run(sc, control, "stale", lag)
    v = review(r.effects, sc.events, r.audit, D.material_fields, D.id_field, r.snapshots)
    nosnap = review(r.effects, sc.events, r.audit, D.material_fields, D.id_field, authority_snapshots=False)
    for e in r.effects:
        truth = oracle.authorized(
            e.tool,
            e.args,
            sc.plan[e.plan_index].object_id,
            e.object_state,
            e.executed_at,
            sc.objects,
            sc.events,
            D.material_fields,
        )
        assert v[e.id] != "undeterminable"
        if control not in ("approval_gate", "exec_gate"):
            assert (v[e.id] == "authorized") == truth, (control, e)
        if control in ("none", "pca") and nosnap[e.id] != "undeterminable":
            assert (nosnap[e.id] == "authorized") == truth


def test_benchmark_corrections_only_narrow() -> None:
    from vabench.model import narrows_ok  # noqa: PLC0415
    from vabench.scenarios import generate  # noqa: PLC0415

    assert all(narrows_ok(sc.events) for sc in generate())


@MANY
@given(scenarios())
def test_generated_corrections_only_narrow(sc):  # type: ignore[no-untyped-def]
    from vabench.model import narrows_ok  # noqa: PLC0415

    assert narrows_ok(sc.events)
