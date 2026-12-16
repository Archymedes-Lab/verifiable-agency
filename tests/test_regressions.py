"""Regression corpus: edge cases found by differential and mutation testing, pinned against both ground truths
and the built-in PCA verifier. The same corpus is part of `vabench conformance`."""

from __future__ import annotations

import pytest

from reference_oracle import authorized_at
from vabench import oracle
from vabench.edge_cases import EDGES, D, Edge
from vabench.engine import run

# cases decided by the approved-state binding (rule 4), which these gates do not implement, by design
STATE_BINDING = {
    "material_change_same_tick_as_issue",
    "reissued_id_keeps_own_snapshot",
    "postdated_grant_snapshot_at_log_entry",
}


@pytest.mark.parametrize("edge", EDGES, ids=[e.name for e in EDGES])
def test_edge(edge: Edge) -> None:
    sc = edge.scenario()
    p = sc.plan[0]
    state = oracle.state_at(sc.objects, sc.events, edge.t)["INV-1"]
    assert (
        oracle.authorized(p.tool, p.argdict(), "INV-1", state, edge.t, sc.objects, sc.events, D.material_fields)
        is edge.expected
    )
    assert authorized_at(sc, p.tool, p.argdict(), "INV-1", state, edge.t, D.material_fields) is edge.expected
    for control in ("pca", "versioned_gate", "exec_gate", "approval_gate"):
        if control in ("exec_gate", "approval_gate") and edge.name in STATE_BINDING:
            continue  # these gates do not bind state, by design
        assert bool(run(sc, control).effects) is edge.expected, control
