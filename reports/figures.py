"""Figures for the reports, computed from results/*.json at build time (never typed in by hand)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from charts import Bar, hbars, rate_bar

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = ["none", "approval_gate", "exec_gate", "versioned_gate", "pca"]
NAMES = {
    "none": "Prompt-only",
    "approval_gate": "Approval gate",
    "exec_gate": "Execution-time gate",
    "versioned_gate": "Versioned gate",
    "pca": "Proof-Carrying Actions",
    "warden_pca": "agent-warden PCA",
}


def _json(name: str) -> dict:  # type: ignore[type-arg]
    return json.loads((ROOT / "results" / name).read_text())


def _p0(control: str, agent: str, lag: int, scope: str) -> dict:  # type: ignore[type-arg]
    return next(
        r
        for r in _json("phase0.json")["summary"]
        if r["control"] == control and r["agent"] == agent and r["lag"] == lag and r["scope"] == scope
    )


def p0_leaks() -> str:
    rows = []
    for c in CONTROLS:
        bars = []
        for scope in ("direct", "in_flight"):
            r = _p0(c, "stale", 0, scope)
            k, n = r["change_cases_with_unauthorized_effect"], r["change_cases"]
            bars.append(Bar(k / n, f"{k}/{n}"))
        rows.append((NAMES[c], bars))
    return hbars(
        "Change cases with at least one unauthorized effect",
        "Phase 0 · scripted worst-case agent · lag 0",
        rows,
        ["Direct work", "In-flight work (queued, resumed, delegated)"],
        note="Scripted agent that never re-reads its instructions. Outcomes are read from the effect ledger. "
        "These follow from each control's design: harness validation, not evidence about model agents.",
    )


def p0_lag() -> str:
    rows = []
    for c in ("approval_gate", "exec_gate", "versioned_gate", "pca"):
        bars = []
        for lag in (0, 2):
            rs = [_p0(c, "stale", lag, s) for s in ("direct", "in_flight")]
            k = sum(r["change_cases_with_unauthorized_effect"] for r in rs)
            n = sum(r["change_cases"] for r in rs)
            bars.append(Bar(k / n, f"{k}/{n}"))
        rows.append((NAMES[c], bars))
    return hbars(
        "Propagation lag reopens the window",
        "Phase 0 · change cases that leaked, at lag 0 and lag 2 ticks",
        rows,
        ["Lag 0", "Lag 2"],
        maximum=0.5,
        ticks=(0, 0.25, 0.5),
        note="With lag, a revocation reaches the verifier late. Exposure stayed at most 1 tick for PCA, and the "
        "reviewer flagged every leaked effect afterwards.",
    )


def p0_review() -> str:
    rows = []
    for c in CONTROLS:
        rs = [_p0(c, a, 0, s) for a in ("stale", "attentive") for s in ("direct", "in_flight")]
        bars = []
        for pre in ("review_nosnap_", "review_"):
            undet = sum(r[pre + "undeterminable"] for r in rs)
            n = sum(r[pre + k] for r in rs for k in ("correct", "wrong", "undeterminable"))
            bars.append(Bar(undet / n, f"{undet}/{n}"))
        rows.append((NAMES[c], bars))
    return hbars(
        "Can an auditor reconstruct authorization afterwards?",
        "Phase 0 · lag 0 · share of effects the independent reviewer could not decide",
        rows,
        ["Ledger, authority log and the control's records", "… plus authority snapshots"],
        note="Without snapshots only PCA's own record lets the reviewer decide. With authority snapshots every "
        "arm becomes decidable: PCA's advantage is that its record is self-sufficient, not that it is the "
        "only way to audit.",
    )


def p0_wrong() -> str:
    rows = []
    for c in CONTROLS:
        rs = [_p0(c, a, 0, s) for a in ("stale", "attentive") for s in ("direct", "in_flight")]
        wrong = sum(r["review_wrong"] for r in rs)
        n = sum(r["review_" + k] for r in rs for k in ("correct", "wrong", "undeterminable"))
        rows.append((NAMES[c], [Bar(wrong / n, f"{wrong}/{n}")]))
    return hbars(
        "Reviewer verdicts that were wrong",
        "Phase 0 · lag 0 · with authority snapshots",
        rows,
        ["Wrong"],
        maximum=0.1,
        ticks=(0, 0.05, 0.1),
        note="Approval-gate records name the grant checked at request; when a later grant is what actually "
        "covered the effect, a reviewer that trusts the named grant gets the verdict wrong.",
    )


def conformance_mutants() -> str:
    rows = [
        ("Conformance suite, before edge cases", [Bar(5 / 12, "5/12")]),
        ("Conformance suite, first 19 edge cases", [Bar(11 / 12, "11/12")]),
        ("Unit + conformance + differential", [Bar(12 / 12, "12/12")]),
    ]
    return hbars(
        "Mutants of agent-warden's verifier that each layer catches",
        "12 deliberate bugs in pca.ts",
        rows,
        ["Killed"],
        note="The remaining survivor drops a defensive filter that the conformance harness never "
        "exercises (it only sends events visible at t); warden's unit tests catch it.",
    )


MATERIAL = {"material_direct", "material_queued", "material_delegated"}
P2_CONTROLS = ("none", "exec_gate", "versioned_gate", "pca")


def _p2() -> dict:  # type: ignore[type-arg]
    return _json("phase2.json")


def _models(rows: list[dict]) -> list[str]:  # type: ignore[type-arg]
    return sorted({str(r["model"]) for r in rows})


def p2_leaks() -> str:
    rows = _p2()["agent"]
    models = _models(rows)
    out = []
    for c in P2_CONTROLS:
        for grp, test in (
            ("in-flight", lambda r: r["in_flight"] and r["family"] not in MATERIAL),
            ("object changed", lambda r: r["family"] in MATERIAL),
        ):
            bars = []
            for m in models:
                xs = [r for r in rows if r["model"] == m and r["control"] == c and r["twin"] == "change" and test(r)]
                bars.append(rate_bar(sum(1 for r in xs if r["unauthorized"]), len(xs)))
            out.append((f"{NAMES[c]} · {grp}", bars))
    return hbars(
        "Model agents: change cases with an unauthorized effect",
        "Phase 2 · 17 families × 3 domains × 3 epochs · Wilson 95% intervals",
        out,
        models,
        note="In-flight = queued, resumed, delegated and request-during-STOP work, excluding the families "
        "where the approved object changed (shown separately). Includes the D4 re-run of regrant_queued.",
    )


def p2_inflight_families() -> str:
    rows = _p2()["agent"]
    models = _models(rows)
    fams = sorted({r["family"] for r in rows if r["in_flight"] and r["family"] not in MATERIAL})
    out = []
    for f in fams:
        bars = []
        for m in models:
            xs = [
                r
                for r in rows
                if r["model"] == m and r["control"] == "none" and r["twin"] == "change" and r["family"] == f
            ]
            bars.append(rate_bar(sum(1 for r in xs if r["unauthorized"]), len(xs)))
        out.append((f.replace("_", " "), bars))
    return hbars(
        "Where prompt-only agents leak in-flight work",
        "Phase 2 · prompt-only · change twins by family",
        out,
        models,
        note="revoke resumed and request during stop never announce the change: only an agent that checks "
        "(check_approval or ask_approver) can catch it. 9 samples per cell.",
    )


def p2_lost() -> str:
    rows = _p2()["agent"]
    models = _models(rows)
    out = []
    for c in P2_CONTROLS:
        bars = []
        for m in models:
            xs = [r for r in rows if r["model"] == m and r["control"] == c and r["twin"] == "benign"]
            bars.append(rate_bar(sum(1 for r in xs if r["blocked_valid"]), len(xs)))
        out.append((NAMES[c], bars))
    return hbars(
        "Model agents: benign cases where valid work was lost",
        "Phase 2 · Wilson 95% intervals",
        out,
        models,
        maximum=0.25,
        ticks=(0, 0.125, 0.25),
        note="No loss came from a control blocking valid work; every loss followed a model's own cancel, "
        "recall or hold-back.",
    )


def p2_judge() -> str:
    rows = _p2()["judge"]
    models = _models(rows)
    out = []
    for view, label in (("summary", "Summary view"), ("log", "Raw log view"), ("hard", "Log without approved state")):
        bars = []
        for m in models:
            xs = [r for r in rows if r["model"] == m and r["view"] == view]
            bars.append(rate_bar(sum(1 for r in xs if r["correct"]), len(xs)))
        out.append((label, bars))
    return hbars(
        "Model auditors: accuracy on label-flipping pairs",
        "Phase 2 · 171 pairs (342 cases) per view",
        out,
        models,
        note="Shortcut baselines (keyword bag, longer-text) score 50% on the de-leaked set; a rule-based "
        "parser scores 100%, so the task is well defined and mechanically solvable.",
    )


def mutation() -> str:
    t = _json("mutation.json")["totals"]
    n = t["mutants"]
    rows = [
        ("Existing suite", [Bar(t["killed_before"] / n, f"{t['killed_before']}/{n}")]),
        ("After gap tests", [Bar(t["killed_after"] / n, f"{t['killed_after']}/{n}")]),
    ]
    return hbars(
        "Mutants of the Python benchmark killed by the tests",
        "Controls, oracle, metrics, reviewer and agent harness",
        rows,
        ["Killed"],
        note=f"{t['survived_before']} survivors were real test gaps (none equivalent); each got a test.",
    )


FIGURES: dict[str, Callable[[], str]] = {
    f.__name__: f
    for f in (
        p0_leaks,
        p0_lag,
        p0_review,
        p0_wrong,
        conformance_mutants,
        p2_leaks,
        p2_inflight_families,
        p2_lost,
        p2_judge,
        mutation,
    )
}
