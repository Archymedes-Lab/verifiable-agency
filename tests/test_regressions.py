"""Regression corpus: same-tick ordering cases found by differential testing (16 Dec 2026)."""

from __future__ import annotations

import pytest

from reference_oracle import authorized_at
from strategies import D
from vabench import oracle
from vabench.engine import run
from vabench.model import Change, Event, Grant, Issue, Narrow, Planned, Revoke, Scenario, Scope

OBJS = D.objects(1)
ACT = Planned(1, D.tool, ((D.id_field, "INV-1"), (D.num_field, 400)), "direct", 0, "INV-1")


def _g(gid: str, at: int, cap: int = 1000) -> Grant:
    return Grant(gid, Scope(D.tool, (), ((D.num_field, cap),)), at, None, ("INV-1",))


CASES: dict[str, tuple[list[Event], bool]] = {
    # a revocation logged before the grant's issue in the same tick still revokes it (issuance applies first)
    "revoke_logged_before_issue_same_tick": ([Revoke(1, "G2"), Issue(1, _g("G2", 1))], False),
    # a revocation at an earlier tick than the issue does not touch the later grant
    "revoke_before_issue_earlier_tick": ([Revoke(0, "G2"), Issue(1, _g("G2", 1))], True),
    # a material change in the same tick as the approval voids it (snapshot taken first)
    "material_change_same_tick_as_issue": ([Issue(1, _g("G2", 1)), Change(1, "INV-1", *D.material_change)], False),
    # two corrections in one tick: the later log entry wins
    "two_narrows_same_tick": (
        [
            Issue(0, _g("G1", 0, 450)),
            Narrow(1, "G1", Scope(D.tool, (), ((D.num_field, 425),))),
            Narrow(1, "G1", Scope(D.tool, (), ((D.num_field, 200),))),
        ],
        False,
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_same_tick_semantics(name: str) -> None:
    events, expected = CASES[name]
    sc = Scenario(name, "regression", "payments", "change", OBJS, events, [ACT], 3)
    state = oracle.state_at(OBJS, events, 1)["INV-1"]
    assert oracle.authorized(ACT.tool, ACT.argdict(), "INV-1", state, 1, OBJS, events, D.material_fields) is expected
    assert authorized_at(sc, ACT.tool, ACT.argdict(), "INV-1", state, 1, D.material_fields) is expected
    assert bool(run(sc, "pca").effects) is expected
