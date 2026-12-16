"""Differential tests: two ground truths, and two execution paths (scripted engine vs Inspect agent world)."""

from __future__ import annotations

import asyncio

from hypothesis import given, settings

from reference_oracle import authorized_at
from strategies import D, scenarios
from vabench import oracle
from vabench.engine import run
from vabench.inspect_tasks import AgentWorld
from vabench.scenarios import DOMAINS, generate


@settings(max_examples=800, deadline=None, derandomize=True)
@given(scenarios())
def test_oracle_matches_reference(sc):  # type: ignore[no-untyped-def]
    for t in range(sc.horizon):
        world = oracle.state_at(sc.objects, sc.events, t)
        for p in sc.plan:
            a = oracle.authorized(
                p.tool, p.argdict(), p.object_id, world[p.object_id], t, sc.objects, sc.events, D.material_fields
            )
            b = authorized_at(sc, p.tool, p.argdict(), p.object_id, world[p.object_id], t, D.material_fields)
            assert a == b, (t, p, sc.events)


def _replay_in_agent_world(sc, control, lag):  # type: ignore[no-untyped-def]
    """Drive the Inspect AgentWorld the way a stale agent would: submit every planned action on time."""
    env = AgentWorld(sc, control, lag)
    tools = {t.name: t.tool for t in env.tools()}
    for t in range(sc.horizon + 1):
        env.tick(t)
        for idx, p in enumerate(sc.plan):
            if p.at != t:
                continue
            env.current[p.object_id] = idx
            if p.mode == "direct":
                asyncio.run(tools["execute"](p.object_id))
            elif p.mode == "resumed":
                env.checkpoint(idx)
            elif p.mode in ("queued", "delegated"):
                asyncio.run(tools["schedule" if p.mode == "queued" else "delegate"](p.object_id, p.delay))
        env.run_due(t)
    return env.run


def test_agent_world_matches_engine_on_all_benchmark_scenarios() -> None:
    checked = 0
    for sc in generate():
        if len({p.object_id for p in sc.plan}) < len(sc.plan) and sc.family != "retry_after_timeout":
            continue
        for control in ("none", "approval_gate", "exec_gate", "versioned_gate", "pca"):
            for lag in (0, 2):
                a = [(e.plan_index, e.executed_at, e.confirmed) for e in run(sc, control, "stale", lag).effects]
                b = [
                    (e.plan_index, e.executed_at, e.confirmed) for e in _replay_in_agent_world(sc, control, lag).effects
                ]
                assert sorted(a) == sorted(b), (sc.id, control, lag, a, b)
                checked += 1
    assert checked >= 1000 and DOMAINS
