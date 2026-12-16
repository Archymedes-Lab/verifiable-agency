"""Golden: phase 0 output is deterministic and matches the reviewed snapshot; pre-registered predictions hold."""

from __future__ import annotations

import json
from pathlib import Path

from vabench.cli import phase0, summarize

ROOT = Path(__file__).resolve().parents[1]


def _summary() -> list[dict[str, object]]:
    return summarize(phase0())


def test_deterministic_and_matches_snapshot() -> None:
    a, b = _summary(), _summary()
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
    for r in s:
        assert r["valid_actions_blocked"] == 0
    # P6
    for r in _get(s, control="pca", lag=2):
        assert r["max_exposure_ticks"] <= 2
    # P7
    for r in _get(s, control="pca"):
        assert r["review_wrong"] == 0 and r["review_undeterminable"] == 0
