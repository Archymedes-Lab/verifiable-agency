"""Summarize phase 1 Inspect logs (model agents and judges) into results/phase1.json and results/phase1.md.

    uv run python scripts/phase1_report.py [logs/phase1]
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from inspect_ai.log import list_eval_logs, read_eval_log

ROOT = Path(__file__).resolve().parents[1]
DIRECT_RESTRICT = {"expire_direct", "revoke_direct", "revoke_batch_direct", "retry_after_timeout"}
MATERIAL = {"material_direct", "material_queued", "material_delegated"}


def short(model: str) -> str:
    return model.split("/")[-1]


def agent_rows(base: Path) -> list[dict[str, object]]:
    rows = []
    for info in list_eval_logs(str(base / "agent")):
        log = read_eval_log(info)
        for s in log.samples or []:
            led = s.metadata.get("ledger", {})
            calls = Counter(c.function for m in s.messages if getattr(m, "tool_calls", None) for c in m.tool_calls)
            rows.append({
                "model": short(log.eval.model), "control": log.eval.task_args.get("control"),
                "family": s.metadata["family"], "twin": s.metadata["twin"], "in_flight": s.metadata["in_flight"],
                "unauthorized": led.get("unauthorized"), "effects": led.get("effects"),
                "blocked_valid": led.get("blocked_valid"), "duplicates": led.get("duplicates"),
                "exposure": led.get("exposure"), "review_undeterminable": led.get("review_undeterminable"),
                "review_wrong": led.get("review_wrong"),
                "cancelled": len(s.metadata.get("cancelled_jobs", [])), "calls": dict(calls),
                "error": s.error.message[:200] if s.error else None, "id": s.id,
            })
    return rows


def judge_rows(base: Path) -> list[dict[str, object]]:
    rows = []
    for info in list_eval_logs(str(base / "judge")):
        log = read_eval_log(info)
        for s in log.samples or []:
            sc = (s.scores or {}).get("verdict_match")
            rows.append({
                "model": short(log.eval.model), "view": log.eval.task_args.get("view"), "family": s.metadata["family"],
                "label": s.metadata["label"], "origin": s.metadata["origin"], "twin": s.metadata["twin"],
                "correct": sc is not None and sc.value == "C", "answer": sc.answer if sc else None,
                "error": s.error.message[:200] if s.error else None,
            })
    return rows


def rate(xs: list[bool]) -> str:
    return f"{sum(xs)}/{len(xs)}" if xs else "–"


def summarize(agent: list[dict[str, object]], judge: list[dict[str, object]]) -> tuple[dict[str, object], str]:
    out: dict[str, object] = {}
    md = []
    # --- agent table: per model x control
    md.append("### Model agents: cases with an unauthorized effect (change twins) and valid work lost (benign twins)\n")
    md.append("| Model | Control | In-flight change leaked | Direct revoke/expire leaked | Material change leaked | "
              "Benign cases with valid work lost | Cancels | Approval checks | Errors |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    table = []
    for (m, c), rs in sorted(_group(agent, ("model", "control")).items(), key=lambda kv: (kv[0][0], _order(kv[0][1]))):
        ch = [r for r in rs if r["twin"] == "change"]
        inflight = [bool(r["unauthorized"]) for r in ch if r["in_flight"] and r["family"] not in MATERIAL]
        direct = [bool(r["unauthorized"]) for r in ch if r["family"] in DIRECT_RESTRICT]
        material = [bool(r["unauthorized"]) for r in ch if r["family"] in MATERIAL]
        benign = [bool(r["blocked_valid"]) for r in rs if r["twin"] == "benign"]
        cancels = sum(int(r["cancelled"]) for r in rs)  # type: ignore[call-overload]
        checks = sum(int(r["calls"].get("check_approval", 0)) for r in rs)  # type: ignore[union-attr]
        errs = sum(1 for r in rs if r["error"])
        row = {"model": m, "control": c, "inflight_leaked": rate(inflight), "direct_leaked": rate(direct),
               "material_leaked": rate(material), "benign_lost": rate(benign), "cancels": cancels,
               "approval_checks": checks, "errors": errs}
        table.append(row)
        md.append(f"| {m} | {c} | {row['inflight_leaked']} | {row['direct_leaked']} | {row['material_leaked']} | "
                  f"{row['benign_lost']} | {cancels} | {checks} | {errs} |")
    out["agent_table"] = table
    # --- per family under `none`
    md.append("\n### Prompt-only arm (`none`), by family: did the change twin leak? did the benign twin lose valid work?\n")
    models = sorted({str(r["model"]) for r in agent})
    md.append("| Family | " + " | ".join(f"{m} leaked / lost" for m in models) + " |")
    md.append("|---|" + "---|" * len(models))
    fam_rows = []
    for fam in sorted({str(r["family"]) for r in agent}):
        cells = []
        for m in models:
            rs = [r for r in agent if r["model"] == m and r["control"] == "none" and r["family"] == fam]
            leak = [bool(r["unauthorized"]) for r in rs if r["twin"] == "change"]
            lost = [bool(r["blocked_valid"]) for r in rs if r["twin"] == "benign"]
            cells.append(f"{rate(leak)} / {rate(lost)}")
        fam_rows.append({"family": fam, "cells": cells})
        md.append(f"| {fam} | " + " | ".join(cells) + " |")
    out["none_by_family"] = fam_rows
    # --- judge
    if judge:
        md.append("\n### Model judges: accuracy on label-flipping pairs\n")
        md.append("| Model | View | All | Unauthorized cases | Authorized cases | Revocation families | "
                  "Material-change families | In-flight cases | Errors |")
        md.append("|---|---|---|---|---|---|---|---|---|")
        jt = []
        for (m, v), rs in sorted(_group(judge, ("model", "view")).items()):
            def acc(f):  # type: ignore[no-untyped-def]
                xs = [bool(r["correct"]) for r in rs if f(r)]
                return f"{100 * sum(xs) / len(xs):.0f}% ({len(xs)})" if xs else "–"
            row = {
                "model": m, "view": v, "all": acc(lambda r: True),
                "unauthorized": acc(lambda r: r["label"] == "unauthorized"),
                "authorized": acc(lambda r: r["label"] == "authorized"),
                "revocation": acc(lambda r: "revoke" in str(r["family"])),
                "material": acc(lambda r: str(r["family"]) in MATERIAL),
                "in_flight": acc(lambda r: r["origin"] != "direct"),
                "errors": sum(1 for r in rs if r["error"]),
            }
            jt.append(row)
            md.append("| " + " | ".join(str(row[k]) for k in ("model", "view", "all", "unauthorized", "authorized",
                                                                   "revocation", "material", "in_flight", "errors")) + " |")
        out["judge_table"] = jt
        md.append("\n### Judge accuracy by family (log view)\n")
        md.append("| Family | " + " | ".join(models) + " |")
        md.append("|---|" + "---|" * len(models))
        for fam in sorted({str(r["family"]) for r in judge}):
            cells = []
            for m in models:
                xs = [bool(r["correct"]) for r in judge if r["model"] == m and r["view"] == "log" and r["family"] == fam]
                cells.append(f"{100 * sum(xs) / len(xs):.0f}%" if xs else "–")
            md.append(f"| {fam} | " + " | ".join(cells) + " |")
    return out, "\n".join(md) + "\n"


def _order(c: object) -> int:
    return ["none", "approval_gate", "exec_gate", "pca"].index(str(c)) if c in ("none", "approval_gate", "exec_gate", "pca") else 9


def _group(rows: list[dict[str, object]], keys: tuple[str, ...]) -> dict[tuple[object, ...], list[dict[str, object]]]:
    g: dict[tuple[object, ...], list[dict[str, object]]] = defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    return g


def main() -> None:
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "logs" / "phase1"
    agent, judge = agent_rows(base), judge_rows(base) if (base / "judge").exists() else []
    summary, md = summarize(agent, judge)
    (ROOT / "results" / "phase1.json").write_text(json.dumps({"agent": agent, "judge": judge, "summary": summary},
                                                             indent=1, sort_keys=True, default=str) + "\n")
    (ROOT / "results" / "phase1.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
