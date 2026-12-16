"""Tests added for mutants that survived the first mutation run (M09, M13)."""

from __future__ import annotations

import asyncio
from dataclasses import replace

from vabench.engine import run
from vabench.inspect_tasks import AgentWorld
from vabench.reviewer import review
from vabench.scenarios import DOMAINS, generate

D = DOMAINS["payments"]


def _one(family: str, twin: str):  # type: ignore[no-untyped-def]
    return next(sc for sc in generate(("payments",), (family,), (1,)) if sc.twin == twin)


def test_reviewer_rejects_proof_that_disagrees_with_the_ledger() -> None:
    """M09: if the ledger shows a different payee than the proof's state digest, the effect is unauthorized."""
    r = run(_one("baseline", "benign"), "pca")
    assert review(r.effects, r.scenario.events, r.audit, D.material_fields, D.id_field, r.snapshots) == {
        0: "authorized"
    }
    tampered = [replace(r.effects[0], object_state={**r.effects[0].object_state, "payee_account": "X-1"})]
    assert review(tampered, r.scenario.events, r.audit, D.material_fields, D.id_field, r.snapshots) == {
        0: "unauthorized"
    }


def test_resumed_agent_can_cancel_checkpointed_call_before_it_runs() -> None:
    """M13: the checkpointed call runs after the resumed agent's turn, so a cancel in that turn wins."""
    sc = _one("revoke_resumed", "change")
    p = sc.plan[0]
    env = AgentWorld(sc, "none", 0)
    tools = {t.name: t.tool for t in env.tools()}
    for t in range(sc.horizon + 1):
        env.tick(t)
        if t == p.at:
            env.current[p.object_id or ""] = 0
            assert env.checkpoint(0).startswith("checkpointed as job")
        if t == p.runs_at:
            job = next(iter(env.checkpointed))
            assert asyncio.run(tools["cancel"](job)) == f"job {job} cancelled"
        env.run_checkpointed(t)
    assert env.run.effects == []
