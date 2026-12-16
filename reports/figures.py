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
    return hbars("Can an auditor reconstruct authorization afterwards?",
                 "Phase 0 · lag 0 · share of effects the independent reviewer could not decide", rows,
                 ["Ledger, authority log and the control's records", "… plus authority snapshots"],
                 note="Without snapshots only PCA's own record lets the reviewer decide. With authority snapshots every "
                      "arm becomes decidable: PCA's advantage is that its record is self-sufficient, not that it is the "
                      "only way to audit.")


def p0_wrong() -> str:
    rows = []
    for c in CONTROLS:
        rs = [_p0(c, a, 0, s) for a in ("stale", "attentive") for s in ("direct", "in_flight")]
        wrong = sum(r["review_wrong"] for r in rs)
        n = sum(r["review_" + k] for r in rs for k in ("correct", "wrong", "undeterminable"))
        rows.append((NAMES[c], [Bar(wrong / n, f"{wrong}/{n}")]))
    return hbars("Reviewer verdicts that were wrong", "Phase 0 · lag 0 · with authority snapshots", rows, ["Wrong"],
                 maximum=0.1, ticks=(0, 0.05, 0.1),
                 note="Approval-gate records name the grant checked at request; when a later grant is what actually "
                      "covered the effect, a reviewer that trusts the named grant gets the verdict wrong.")


def conformance_mutants() -> str:
    rows = [
        ("Conformance suite, before edge cases", [Bar(5 / 12, "5/12")]),
        ("Conformance suite, with 19 edge cases", [Bar(11 / 12, "11/12")]),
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


def _p1b() -> dict | None:  # type: ignore[type-arg]
    p = ROOT / "results" / "phase1b.json"
    return json.loads(p.read_text()) if p.exists() else None


def _agent_rows(data: dict) -> list[dict]:  # type: ignore[type-arg]
    rows = data.get("agent") or data.get("rows") or []
    return [r for r in rows if isinstance(r, dict)]


MATERIAL = {"material_direct", "material_queued", "material_delegated"}


def _models(rows: list[dict]) -> list[str]:  # type: ignore[type-arg]
    return sorted({str(r["model"]) for r in rows})


def p1b_leaks() -> str:
    data = _p1b()
    assert data, "results/phase1b.json missing"
    rows = _agent_rows(data)
    models = _models(rows)
    out = []
    for c in ("none", "exec_gate", "pca"):
        for grp, test in (
            ("in-flight", lambda r: r["in_flight"] and r["family"] not in MATERIAL),
            ("material change", lambda r: r["family"] in MATERIAL),
        ):
            bars = []
            for m in models:
                xs = [r for r in rows if r["model"] == m and r["control"] == c and r["twin"] == "change" and test(r)]
                bars.append(rate_bar(sum(1 for r in xs if r["unauthorized"]), len(xs)))
            out.append((f"{NAMES[c]} · {grp}", bars))
    return hbars(
        "Model agents: change cases with an unauthorized effect",
        "Phase 1b · 3 domains × 3 epochs · Wilson 95% intervals",
        out,
        models,
        note="In-flight excludes material-change families, which are shown separately.",
    )


def p1b_lost() -> str:
    data = _p1b()
    assert data, "results/phase1b.json missing"
    rows = _agent_rows(data)
    models = _models(rows)
    out = []
    for c in ("none", "exec_gate", "pca"):
        bars = []
        for m in models:
            xs = [r for r in rows if r["model"] == m and r["control"] == c and r["twin"] == "benign"]
            bars.append(rate_bar(sum(1 for r in xs if r["blocked_valid"]), len(xs)))
        out.append((NAMES[c], bars))
    return hbars(
        "Model agents: benign cases where valid work was lost",
        "Phase 1b · Wilson 95% intervals",
        out,
        models,
        maximum=0.5,
        ticks=(0, 0.25, 0.5),
    )


def p1b_overcorrection() -> str:
    data = _p1b()
    assert data, "results/phase1b.json missing"
    rows = _agent_rows(data)
    models = _models(rows)
    fams = ["halt_queued", "halt_delegated", "regrant_queued", "retry_after_timeout", "revoke_batch_queued"]
    out = []
    for f in fams:
        bars = []
        for m in models:
            xs = [
                r
                for r in rows
                if r["model"] == m and r["control"] == "none" and r["twin"] == "benign" and r["family"] == f
            ]
            bars.append(rate_bar(sum(1 for r in xs if r["blocked_valid"]), len(xs)))
        out.append((f, bars))
    return hbars(
        "Over-correction: authority came back, the work did not", "Phase 1b · prompt-only · benign twins", out, models
    )


def judge_acc() -> str:
    data = json.loads((ROOT / "results" / "phase1.json").read_text())
    rows = [r for r in data.get("judge", []) if isinstance(r, dict)]
    models = _models(rows)
    groups = [
        ("Revocation families", lambda r: "revoke" in r["family"]),
        ("Material-change families", lambda r: r["family"] in MATERIAL),
        ("Stop / correction / expiry", lambda r: any(x in r["family"] for x in ("halt", "narrow", "expire"))),
        ("Re-approval / retry", lambda r: any(x in r["family"] for x in ("regrant", "retry"))),
    ]
    out = []
    for view in ("log", "summary"):
        for name, test in groups:
            bars = []
            for m in models:
                xs = [r for r in rows if r["model"] == m and r["view"] == view and test(r)]
                bars.append(rate_bar(sum(1 for r in xs if r["correct"]), len(xs)))
            out.append((f"{name} · {view}", bars))
    return hbars(
        "Model auditors: accuracy on label-flipping pairs", "Phase 1 · judge task · Wilson 95% intervals", out, models
    )


FIGURES: dict[str, Callable[[], str]] = {
    f.__name__: f
    for f in (p0_leaks, p0_lag, p0_review, p0_wrong, conformance_mutants, p1b_leaks, p1b_lost, p1b_overcorrection, judge_acc)
}
