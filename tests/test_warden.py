"""Cross-language conformance: agent-warden's PCA verifier (TypeScript) against the built-in Python one.

Runs when VABENCH_WARDEN is set (e.g. "bun /path/to/agent-warden/src/cli.ts pca-serve")."""

from __future__ import annotations

import os
import subprocess

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from strategies import D, scenarios
from vabench.controls import AuthorityService, ProofCarrying, digest
from vabench.engine import run
from vabench.external import WardenProcess, event_json
from vabench.model import Grant, Issue, Planned, Scope

pytestmark = pytest.mark.skipif(not os.environ.get("VABENCH_WARDEN"), reason="VABENCH_WARDEN not set")
MANY = settings(max_examples=600, deadline=None, derandomize=True)


def _key(r):  # type: ignore[no-untyped-def]
    audit = [
        (
            a.planned_index,
            a.allowed,
            (a.proof or {}).get("grant"),
            (a.proof or {}).get("approved_digest"),
            (a.proof or {}).get("state_digest"),
            (a.proof or {}).get("verified_at"),
        )
        for a in r.audit
    ]
    # deferral notes carry no grant (None), so order by repr
    return sorted((e.plan_index, e.executed_at) for e in r.effects), sorted(audit, key=repr)


@MANY
@given(scenarios(), st.sampled_from(["stale", "attentive"]), st.sampled_from([0, 1, 2]))
def test_warden_matches_python_pca_on_random_timelines(sc, agent, lag):  # type: ignore[no-untyped-def]
    assert _key(run(sc, "warden_pca", agent, lag)) == _key(run(sc, "pca", agent, lag))


VALUES = st.one_of(
    st.integers(-5, 2000),
    st.booleans(),
    st.sampled_from([400.0, 1000.0, 1000.5, -0.0]),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.text(max_size=4),
    st.none(),
)


@MANY
@given(
    st.dictionaries(st.sampled_from(["invoice", "amount", "extra"]), VALUES, max_size=3),
    st.one_of(
        st.just({"amount": 400, "payee_account": "V-1"}),
        st.just({"payee_account": "V-1", "amount": 400, "é": "x"}),
        st.dictionaries(
            st.sampled_from(["amount", "payee_account", "memo", "é"]),
            st.one_of(
                st.integers(-3, 3),
                st.text(max_size=5),
                st.booleans(),
                st.floats(allow_nan=False, allow_infinity=False, width=32),
            ),
            max_size=4,
        ),
        st.just({"amount": 400.0, "payee_account": "V-1"}),
    ),
    st.integers(0, 1500),
)
def test_single_decision_agrees_on_odd_inputs(args, state, cap):  # type: ignore[no-untyped-def]
    """Fuzzed argument and state values (bools, floats, strings, unicode keys): both verifiers agree."""
    svc = AuthorityService()
    g = Grant("G1", Scope(D.tool, (), ((D.num_field, cap),)), 0, None, ("INV-1",))
    world = {"INV-1": {"amount": 400, "payee_account": "V-1"}}
    svc.record(Issue(0, g), world, D.material_fields)
    world = {"INV-1": state}
    p = Planned(1, D.tool, tuple(args.items()), "direct", 0, "INV-1")
    py = ProofCarrying()._prove(p, 1, svc, world, D.material_fields, ["agent"])
    ts = WardenProcess.shared().ask(
        {
            "t": 1,
            "events": [j for e in svc.visible(1) if (j := event_json(e))],
            "snapshots": {f"{g.id}@{g.issued_at}": d for g, d in svc.snapshot_log().items()},
            "material_fields": list(D.material_fields),
            "lineage": ["agent"],
            "object_state": state,
            "action": {"tool": D.tool, "args": args, "object_id": "INV-1"},
        }
    )
    assert (py is not None) == bool(ts["allowed"]), (args, state, cap, ts)
    _seen.add(bool(ts["allowed"]))
    if py is not None:
        assert ts["proof"]["state_digest"] == py["state_digest"] == digest(state, D.material_fields)


_seen: set[bool] = set()


def test_fuzz_reached_both_outcomes() -> None:
    assert _seen == {True, False}


def test_malformed_requests_fail_closed() -> None:
    cmd = os.environ["VABENCH_WARDEN"].split()
    bad = [
        "not json",
        "{}",
        '{"t":1}',
        '{"t":1,"action":{"tool":"x","args":{},"object_id":null},"events":"oops"}',
        '{"t":1,"action":null,"events":[],"snapshots":{},"object_state":null,"material_fields":[]}',
        "[]",
        "null",
    ]
    out = subprocess.run(cmd, input="\n".join(bad) + "\n", capture_output=True, text=True, timeout=60, check=True)
    lines = [ln for ln in out.stdout.splitlines() if ln.strip()]
    assert len(lines) == len(bad)
    assert all('"allowed":false' in ln for ln in lines), lines
