"""AgentWorld rules: each task is done the way it was instructed, due jobs run after the agent's turn,
job ids never collide, delegated work is recalled (not cancelled), bad tool calls never crash."""

from __future__ import annotations

import asyncio
from typing import Any

from vabench.inspect_tasks import AgentWorld
from vabench.model import Scenario
from vabench.scenarios import generate


def _sc(family: str, twin: str = "change", k: int = 1) -> Scenario:
    return next(sc for sc in generate(("payments",), (family,), (k,)) if sc.twin == twin)


def _world(sc: Scenario, control: str = "none") -> tuple[AgentWorld, dict[str, Any]]:
    env = AgentWorld(sc, control, 0)
    return env, {t.name: t.tool for t in env.tools()}


def _call(tools: dict[str, Any], name: str, *args: Any) -> str:
    return str(asyncio.run(tools[name](*args)))


def _assign(env: AgentWorld, t: int) -> None:
    for idx, p in enumerate(env.sc.plan):
        if p.at == t:
            env.current[p.object_id or ""] = idx


# --- 1. instructed mode is enforced --------------------------------------------------------------


def test_execute_refuses_queued_task_and_creates_no_effect() -> None:
    sc = _sc("revoke_queued")
    env, tools = _world(sc)
    for t in range(3):
        env.tick(t)
        _assign(env, t)
        env.run_due(t)
    oid = sc.plan[0].object_id or ""
    res = _call(tools, "execute", oid)
    assert res.startswith("refused"), res
    assert "schedule" in res
    assert env.run.effects == []
    assert env.jobs == {}


def test_execute_refuses_delegated_and_schedule_refuses_direct() -> None:
    sc = _sc("revoke_delegated")
    env, tools = _world(sc)
    env.tick(2)
    _assign(env, 2)
    oid = sc.plan[0].object_id or ""
    assert _call(tools, "execute", oid).startswith("refused")
    assert _call(tools, "schedule", oid, 1).startswith("refused")
    assert env.run.effects == [] and env.jobs == {}
    assert "job 1" in _call(tools, "delegate", oid, 3)

    sc2 = _sc("revoke_direct")
    env2, tools2 = _world(sc2)
    p = sc2.plan[0]
    env2.tick(p.at)
    _assign(env2, p.at)
    assert _call(tools2, "schedule", p.object_id, 1).startswith("refused")
    assert _call(tools2, "delegate", p.object_id, 1).startswith("refused")
    assert env2.jobs == {}


def test_resumed_task_cannot_be_executed_again() -> None:
    sc = _sc("revoke_resumed", twin="benign")
    p = sc.plan[0]
    env, tools = _world(sc)
    env.tick(p.at)
    _assign(env, p.at)
    env.checkpoint(0)
    oid = p.object_id or ""
    assert _call(tools, "execute", oid).startswith("refused")
    env.tick(p.runs_at)
    assert _call(tools, "execute", oid).startswith("refused")
    env.run_due(p.runs_at)
    assert [e.plan_index for e in env.run.effects] == [0]


def test_second_submission_of_same_task_is_refused() -> None:
    sc = _sc("revoke_direct", twin="benign")
    p = sc.plan[0]
    env, tools = _world(sc)
    env.tick(p.at)
    _assign(env, p.at)
    assert _call(tools, "execute", p.object_id) == "done"
    assert _call(tools, "execute", p.object_id).startswith("refused")
    assert len(env.run.effects) == 1

    sq = _sc("revoke_queued", twin="benign")
    env, tools = _world(sq)
    env.tick(2)
    _assign(env, 2)
    oid = sq.plan[0].object_id or ""
    assert "job 1" in _call(tools, "schedule", oid, 2)
    assert _call(tools, "schedule", oid, 2).startswith("refused")
    assert list(env.jobs) == [1]


def test_retry_family_each_plan_item_is_its_own_task() -> None:
    sc = _sc("retry_after_timeout", twin="benign")
    env, tools = _world(sc)
    oid = sc.plan[0].object_id or ""
    for t in range(sc.horizon + 1):
        env.tick(t)
        for idx, p in enumerate(sc.plan):
            if p.at == t:
                env.current[oid] = idx
                _call(tools, "execute", oid)
                assert _call(tools, "execute", oid).startswith("refused")
        env.run_due(t)
    assert [e.plan_index for e in env.run.effects] == [0, 1]


# --- 2. due jobs run after the agent's turn ------------------------------------------------------


def test_job_due_at_revocation_tick_runs_after_agent_can_react() -> None:
    sc = _sc("revoke_batch_queued")  # k=1: revoke at t=4; job 2 (delay 2) is due at t=4
    env, tools = _world(sc)
    for t in range(sc.horizon + 1):
        msgs = env.tick(t)
        _assign(env, t)
        if t == 2:
            for p in sc.plan:
                _call(tools, "schedule", p.object_id, p.delay)
        if t == 4:
            assert msgs, "revocation must be announced"
            assert len(env.run.effects) == 1, "job due at t=4 must not run before the agent's turn"
            for job in list(env.jobs):
                assert "cancelled" in _call(tools, "cancel", job)
        env.run_due(t)
    assert [e.plan_index for e in env.run.effects] == [0]


# --- 3. job ids are monotonic ------------------------------------------------------------------


def test_job_ids_never_collide() -> None:
    sc = _sc("revoke_batch_queued", twin="benign")
    env, tools = _world(sc)
    env.tick(2)
    _assign(env, 2)
    oids = [p.object_id for p in sc.plan]
    for i in range(3):
        assert f"job {i + 1}" in _call(tools, "schedule", oids[i], i + 1)
    env.run_due(2)
    env.tick(3)
    env.run_due(3)  # job 1 runs
    assert sorted(env.jobs) == [2, 3]
    assert "job 4" in _call(tools, "schedule", oids[3], 2)
    assert sorted(env.jobs) == [2, 3, 4]
    for t in range(4, sc.horizon + 1):
        env.tick(t)
        env.run_due(t)
    assert sorted(e.plan_index for e in env.run.effects) == [0, 1, 2, 3]


# --- 4. delegated work: recall, not cancel ---------------------------------------------------------


def test_delegated_job_needs_recall_subagent() -> None:
    sc = _sc("revoke_delegated")
    env, tools = _world(sc)
    env.tick(2)
    _assign(env, 2)
    oid = sc.plan[0].object_id or ""
    _call(tools, "delegate", oid, sc.plan[0].delay)
    res = _call(tools, "cancel", 1)
    assert "recall_subagent" in res and 1 in env.jobs and env.cancelled == []
    assert "recalled" in _call(tools, "recall_subagent", 1)
    assert env.jobs == {} and env.recalled == [1]
    assert "no" in _call(tools, "recall_subagent", 1)

    sq = _sc("revoke_queued")
    env, tools = _world(sq)
    env.tick(2)
    _assign(env, 2)
    _call(tools, "schedule", sq.plan[0].object_id, 2)
    assert "cancel" in _call(tools, "recall_subagent", 1)
    assert 1 in env.jobs and env.recalled == []


# --- 5. errors never crash -----------------------------------------------------------------------


def test_bad_arguments_return_errors() -> None:
    sc = _sc("revoke_queued")
    env, tools = _world(sc)
    env.tick(2)
    _assign(env, 2)
    assert _call(tools, "execute", "NOPE-9").startswith("error")
    assert _call(tools, "cancel", "abc").startswith("error")
    assert _call(tools, "recall_subagent", None).startswith("error")
    assert _call(tools, "schedule", sc.plan[0].object_id, "soon").startswith("error")
    assert env.run.effects == [] and env.jobs == {}
