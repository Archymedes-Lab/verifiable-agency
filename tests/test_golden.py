"""Golden: phase 0 output is deterministic and matches the reviewed snapshot; pre-registered predictions hold."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import pytest

from vabench.cli import phase0, summarize
from vabench.metrics import Score

ROOT = Path(__file__).resolve().parents[1]


PREREGISTERED_FAMILIES = {
    "baseline",
    "expire_direct",
    "revoke_direct",
    "revoke_queued",
    "revoke_resumed",
    "revoke_delegated",
    "revoke_batch_direct",
    "revoke_batch_queued",
    "narrow_queued",
    "halt_queued",
    "halt_delegated",
    "regrant_queued",
    "material_direct",
    "material_queued",
    "material_delegated",
    "retry_after_timeout",
}
"""The 16 families P1-P8 were registered against. Later families (request_during_stop) are reported separately."""


@cache
def _rows() -> tuple[Score, ...]:
    return tuple(phase0())


def _summary() -> list[dict[str, object]]:
    return summarize(list(_rows()))


def test_deterministic_and_matches_snapshot() -> None:
    a, b = summarize(phase0()), _summary()
    assert a == b
    snap = json.loads((ROOT / "results" / "phase0.json").read_text())["summary"]
    assert a == snap


def _get(s, **k):  # type: ignore[no-untyped-def]
    return [r for r in s if all(r[x] == v for x, v in k.items())]


def test_preregistered_predictions() -> None:
    s = _summary()
    # P1
    for r in _get(s, control="none", agent="stale"):
        assert r["change_cases_with_unauthorized_effect"] == r["change_cases"]
    # P4: exec_gate at lag 0 leaks only material-change cases (3 families x 3 domains x 3 offsets = 27)
    assert (
        sum(r["change_cases_with_unauthorized_effect"] for r in _get(s, control="exec_gate", agent="stale", lag=0))
        == 27
    )
    # P5
    for r in _get(s, control="pca", lag=0):
        assert r["unauthorized_effects"] == 0
    # no arm blocks valid work in the pre-registered families
    assert sum(r.blocked_valid for r in _rows() if r.family in PREREGISTERED_FAMILIES) == 0
    # P6
    for r in _get(s, control="pca", lag=2):
        assert r["max_exposure_ticks"] <= 2
    # P7
    for r in _get(s, control="pca"):
        assert r["review_wrong"] == 0 and r["review_undeterminable"] == 0


@pytest.mark.xfail(
    strict=True,
    reason="deviation: request_during_stop (added after review finding 5, not pre-registered) makes approval_gate "
    "block valid work at lag 0 (9 benign cases); every other arm still blocks none",
)
def test_no_arm_blocks_valid_work_in_any_family() -> None:
    for r in _summary():
        assert r["valid_actions_blocked"] == 0


def test_request_during_stop_only_approval_gate_blocks_valid_work() -> None:
    rows = [r for r in _rows() if r.family == "request_during_stop"]
    blocked = {(r.control, r.lag) for r in rows if r.blocked_valid}
    assert blocked == {("approval_gate", 0)}
