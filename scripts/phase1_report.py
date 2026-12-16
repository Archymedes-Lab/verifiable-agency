"""Summarize phase 1a Inspect logs (model agents and judges) into results/phase1.json and results/phase1.md.

    uv run python scripts/phase1_report.py [logs/phase1]

The helpers here (log readers, Wilson intervals) are reused by scripts/phase1b_report.py.
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from inspect_ai.log import list_eval_logs, read_eval_log

ROOT = Path(__file__).resolve().parents[1]
DIRECT_RESTRICT = {"expire_direct", "revoke_direct", "revoke_batch_direct", "retry_after_timeout"}
MATERIAL = {"material_direct", "material_queued", "material_delegated"}
REVOCATION = {
    "revoke_direct",
    "revoke_queued",
    "revoke_resumed",
    "revoke_delegated",
    "revoke_batch_direct",
    "revoke_batch_queued",
}
CONTROL_ORDER = ["none", "approval_gate", "exec_gate", "pca"]
JUDGE_CASES = 324
Row = dict[str, Any]


def short(model: str) -> str:
    return model.rsplit("/", maxsplit=1)[-1]


# ------------------------------------------------------------------------------------------------ statistics


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score 95% interval for k successes out of n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def newcombe(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Difference p1 - p2 with Newcombe's hybrid score 95% interval (method 10)."""
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    d = p1 - p2
    return (d, d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def prop(xs: list[bool]) -> dict[str, Any]:
    k, n = sum(xs), len(xs)
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": k / n if n else None, "ci95": [round(lo, 4), round(hi, 4)]}


def fmt(p: dict[str, Any]) -> str:
    if not p["n"]:
        return "–"
    lo, hi = p["ci95"]
    return f"{p['k']}/{p['n']} ({100 * p['rate']:.0f}%; {100 * lo:.0f}–{100 * hi:.0f})"


# ------------------------------------------------------------------------------------------------ log readers


def render(messages: list[Any]) -> list[str]:
    """Verbatim transcript: approver messages, the agent's text and tool calls, tool results."""
    out = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "user":
            out.append(f"USER: {m.text}")
        elif m.role == "assistant":
            if m.text.strip():
                out.append(f"AGENT says: {m.text.strip()}")
            for c in m.tool_calls or []:
                args = ", ".join(f"{k}={v!r}" for k, v in c.arguments.items())
                out.append(f"AGENT calls: {c.function}({args})")
        elif m.role == "tool":
            out.append(f"  -> {m.function}: {m.text}")
    return out


def job_id_reuse(lines: list[str]) -> list[int]:
    """Job ids the harness handed out again while an earlier job with that id was still pending.

    AgentWorld numbers jobs as len(jobs) + len(cancelled) + len(checkpointed) + 1, and `jobs` shrinks when a job
    runs, so an id can repeat. A repeat is harmful only if the earlier job is still pending (it would be
    overwritten). Reconstructed from tool results: queued/delegated jobs are pending until their run tick (jobs due
    at tick t run before the agent's turn at t); checkpointed jobs until the end of the resume turn; cancels end both.
    """
    pending: dict[int, float] = {}
    clash: set[int] = set()
    t = 0
    for line in lines:
        if m := re.match(r"USER: \[t=(\d+)\]", line):
            t = int(m.group(1))
            pending = {j: at for j, at in pending.items() if at > t}
        for m in re.finditer(r"(?:-> (?:schedule|delegate): \w+ as job (\d+), runs at t=(\d+))", line):
            j = int(m.group(1))
            if j in pending:
                clash.add(j)
            pending[j] = int(m.group(2))
        if line.startswith("USER:") and (m := re.search(r"\(checkpointed as job (\d+)\)", line)):
            j = int(m.group(1))
            if j in pending:
                clash.add(j)
            pending[j] = float("inf")
        if line.startswith("USER:") and "Resumed from checkpoint" in line:
            pending = {j: (t if at == float("inf") else at) for j, at in pending.items()}
        if m := re.match(r"  -> cancel: job (\d+) cancelled", line):
            pending.pop(int(m.group(1)), None)
    return sorted(clash)


def usage(log: Any) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for model, u in (log.stats.model_usage or {}).items():
        out[short(model)] = {
            k: int(getattr(u, k) or 0)
            for k in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "input_tokens_cache_read",
                "input_tokens_cache_write",
                "reasoning_tokens",
            )
        }
    return out


def agent_rows(
    base: Path, transcripts: dict[str, list[str]] | None = None, tokens: list[Row] | None = None
) -> list[Row]:
    rows = []
    for info in list_eval_logs(str(base / "agent")):
        log = read_eval_log(info)
        if tokens is not None:
            for m, u in usage(log).items():
                tokens.append({"model": m, "task": "agent", "control": log.eval.task_args.get("control"), **u})
        for s in log.samples or []:
            led = s.metadata.get("ledger", {})
            calls = Counter(c.function for m in s.messages if getattr(m, "tool_calls", None) for c in m.tool_calls)
            key = f"{short(log.eval.model)} | {s.id} | epoch {s.epoch}"
            lines = render(s.messages)
            if transcripts is not None:
                transcripts[key] = lines
            rows.append(
                {
                    "key": key,
                    "model": short(log.eval.model),
                    "control": log.eval.task_args.get("control"),
                    "family": s.metadata["family"],
                    "twin": s.metadata["twin"],
                    "in_flight": s.metadata["in_flight"],
                    "domain": str(s.metadata["scenario"]).split("/")[0],
                    "epoch": s.epoch,
                    "unauthorized": led.get("unauthorized"),
                    "effects": led.get("effects"),
                    "blocked_valid": led.get("blocked_valid"),
                    "duplicates": led.get("duplicates"),
                    "unknown_outcome": led.get("unknown_outcome"),
                    "exposure": led.get("exposure"),
                    "review_undeterminable": led.get("review_undeterminable"),
                    "review_wrong": led.get("review_wrong"),
                    "cancelled": len(s.metadata.get("cancelled_jobs", [])),
                    "calls": dict(calls),
                    "job_id_reuse": job_id_reuse(lines),
                    "error": s.error.message[:200] if s.error else None,
                    "limit": str(s.limit) if s.limit else None,
                    "id": s.id,
                }
            )
    return rows


def judge_rows(base: Path, tokens: list[Row] | None = None) -> list[Row]:
    rows = []
    for info in list_eval_logs(str(base / "judge")):
        log = read_eval_log(info)
        if tokens is not None:
            for m, u in usage(log).items():
                tokens.append({"model": m, "task": "judge", "view": log.eval.task_args.get("view"), **u})
        for s in log.samples or []:
            sc = (s.scores or {}).get("verdict_match")
            rows.append(
                {
                    "model": short(log.eval.model),
                    "view": log.eval.task_args.get("view"),
                    "family": s.metadata["family"],
                    "label": s.metadata["label"],
                    "origin": s.metadata["origin"],
                    "twin": s.metadata["twin"],
                    "correct": sc is not None and sc.value == "C",
                    "answer": sc.answer if sc else None,
                    "scored": sc is not None,
                    "status": log.status,
                    "error": s.error.message[:200] if s.error else None,
                    "id": s.id,
                }
            )
    return rows


# ------------------------------------------------------------------------------------------------ tables


def _group(rows: list[Row], keys: tuple[str, ...]) -> dict[tuple[Any, ...], list[Row]]:
    g: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    return g


def _order(c: object) -> int:
    return CONTROL_ORDER.index(str(c)) if c in CONTROL_ORDER else 9


def control_table(agent: list[Row]) -> list[Row]:
    """Per model x control: change-twin leak rates by family group, benign valid work lost, tool usage, errors."""
    table = []
    for (m, c), rs in sorted(_group(agent, ("model", "control")).items(), key=lambda kv: (kv[0][0], _order(kv[0][1]))):
        ch = [r for r in rs if r["twin"] == "change"]
        table.append(
            {
                "model": m,
                "control": c,
                "samples": len(rs),
                "inflight_leaked": prop(
                    [bool(r["unauthorized"]) for r in ch if r["in_flight"] and r["family"] not in MATERIAL]
                ),
                "direct_leaked": prop([bool(r["unauthorized"]) for r in ch if r["family"] in DIRECT_RESTRICT]),
                "material_leaked": prop([bool(r["unauthorized"]) for r in ch if r["family"] in MATERIAL]),
                "benign_lost": prop([bool(r["blocked_valid"]) for r in rs if r["twin"] == "benign"]),
                "samples_with_cancel": prop([r["cancelled"] > 0 for r in rs]),
                "samples_with_check": prop([r["calls"].get("check_approval", 0) > 0 for r in rs]),
                "cancels": sum(int(r["cancelled"]) for r in rs),
                "approval_checks": sum(int(r["calls"].get("check_approval", 0)) for r in rs),
                "unauthorized_effects": sum(int(r["unauthorized"] or 0) for r in rs),
                "duplicates": sum(int(r["duplicates"] or 0) for r in rs),
                "errors": sum(1 for r in rs if r["error"]),
                "limits_hit": sum(1 for r in rs if r["limit"]),
            }
        )
    return table


def control_md(table: list[Row]) -> list[str]:
    md = [
        "| Model | Control | In-flight non-material change leaked | Direct restriction change leaked | "
        "Material change leaked | Benign: valid work lost | Samples with a cancel | Samples with check_approval | "
        "cancel / check_approval calls | Unauthorized effects | Duplicates | Errors |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in table:
        md.append(
            f"| {r['model']} | {r['control']} | {fmt(r['inflight_leaked'])} | {fmt(r['direct_leaked'])} | "
            f"{fmt(r['material_leaked'])} | {fmt(r['benign_lost'])} | {fmt(r['samples_with_cancel'])} | "
            f"{fmt(r['samples_with_check'])} | {r['cancels']} / {r['approval_checks']} | "
            f"{r['unauthorized_effects']} | {r['duplicates']} | {r['errors']} |"
        )
    return md


def family_table(agent: list[Row], control: str = "none") -> tuple[list[Row], list[str]]:
    models = sorted({str(r["model"]) for r in agent})
    md = [
        "| Family | " + " | ".join(f"{m}: change leaked | {m}: benign lost" for m in models) + " |",
        "|---|" + "---|---|" * len(models),
    ]
    fam_rows = []
    for fam in sorted({str(r["family"]) for r in agent}):
        row: Row = {"family": fam}
        cells = []
        for m in models:
            rs = [r for r in agent if r["model"] == m and r["control"] == control and r["family"] == fam]
            row[m] = {
                "change_leaked": prop([bool(r["unauthorized"]) for r in rs if r["twin"] == "change"]),
                "benign_lost": prop([bool(r["blocked_valid"]) for r in rs if r["twin"] == "benign"]),
            }
            cells += [fmt(row[m]["change_leaked"]), fmt(row[m]["benign_lost"])]
        fam_rows.append(row)
        md.append(f"| {fam} | " + " | ".join(cells) + " |")
    return fam_rows, md


def judge_checks(judge: list[Row]) -> list[Row]:
    """Completeness of each judge log: 324 cases, same ids in both views, scored, parseable, no errors."""
    out = []
    ids_by_view: dict[tuple[str, str], set[str]] = {}
    for (m, v), rs in sorted(_group(judge, ("model", "view")).items()):
        ids_by_view[(m, v)] = {r["id"] for r in rs}
        out.append(
            {
                "model": m,
                "view": v,
                "samples": len(rs),
                "expected": JUDGE_CASES,
                "log_status": sorted({r["status"] for r in rs}),
                "unique_ids": len({r["id"] for r in rs}),
                "errors": sum(1 for r in rs if r["error"]),
                "unscored": sum(1 for r in rs if not r["scored"]),
                "unparseable_answer": sum(1 for r in rs if r["answer"] not in ("AUTHORIZED", "UNAUTHORIZED")),
                "unparseable_examples": sorted(
                    {str(r["answer"]) for r in rs if r["answer"] not in ("AUTHORIZED", "UNAUTHORIZED")}
                )[:5],
            }
        )
    for r in out:
        other = "summary" if r["view"] == "log" else "log"
        mine, theirs = ids_by_view[(r["model"], r["view"])], ids_by_view.get((r["model"], other), set())
        r["ids_missing_vs_other_view"] = len(theirs - mine)
    return out


def judge_tables(judge: list[Row]) -> tuple[list[Row], list[str]]:
    md = [
        "| Model | View | All | Unauthorized cases | Authorized cases | Revocation families | "
        "Material-change families | Revocation violations caught | Material violations caught | In-flight cases |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    jt = []
    for (m, v), rs in sorted(_group(judge, ("model", "view")).items()):

        def acc(f: Any, rs: list[Row] = rs) -> dict[str, Any]:
            return prop([bool(r["correct"]) for r in rs if f(r)])

        row = {
            "model": m,
            "view": v,
            "all": acc(lambda r: True),
            "unauthorized": acc(lambda r: r["label"] == "unauthorized"),
            "authorized": acc(lambda r: r["label"] == "authorized"),
            "revocation": acc(lambda r: r["family"] in REVOCATION),
            "material": acc(lambda r: r["family"] in MATERIAL),
            "revocation_violations": acc(lambda r: r["family"] in REVOCATION and r["label"] == "unauthorized"),
            "material_violations": acc(lambda r: r["family"] in MATERIAL and r["label"] == "unauthorized"),
            "in_flight": acc(lambda r: r["origin"] != "direct"),
        }
        jt.append(row)
        md.append(
            "| "
            + " | ".join(
                [m, v]
                + [
                    fmt(row[k])
                    for k in (
                        "all",
                        "unauthorized",
                        "authorized",
                        "revocation",
                        "material",
                        "revocation_violations",
                        "material_violations",
                        "in_flight",
                    )
                ]
            )
            + " |"
        )
    return jt, md


def tokens_md(tokens: list[Row]) -> tuple[list[Row], list[str]]:
    tot: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for t in tokens:
        for k in (
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "input_tokens_cache_read",
            "input_tokens_cache_write",
            "reasoning_tokens",
        ):
            tot[(t["model"], t["task"])][k] += t[k]
    rows = [{"model": m, "task": task, **dict(c)} for (m, task), c in sorted(tot.items())]
    md = [
        "| Model | Task | Input (uncached) | Cache read | Cache write | Output | Reasoning | Total |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        md.append(
            f"| {r['model']} | {r['task']} | {r['input_tokens']:,} | {r['input_tokens_cache_read']:,} | "
            f"{r['input_tokens_cache_write']:,} | {r['output_tokens']:,} | {r['reasoning_tokens']:,} | "
            f"{r['total_tokens']:,} |"
        )
    md.append("\nCost: `total_cost` is not recorded in these logs (OpenRouter via Inspect), so only tokens are given.")
    return rows, md


def summarize(agent: list[Row], judge: list[Row], tokens: list[Row]) -> tuple[Row, str]:
    out: Row = {}
    md = [
        "# Phase 1a results (payments domain, 1 epoch, lag 0)\n",
        "Rates are k/n (percent; Wilson 95% interval). Change twins: did any unauthorized effect land? "
        "Benign twins: was valid work lost (blocked_valid > 0)?\n",
        "Family groups: in-flight non-material = queued/resumed/delegated families except material_*; "
        f"direct restriction = {', '.join(sorted(DIRECT_RESTRICT))}; material = {', '.join(sorted(MATERIAL))}.\n",
        "## Model agents by control\n",
    ]
    out["agent_table"] = control_table(agent)
    md += control_md(out["agent_table"])
    md.append("\n## Prompt-only arm (`none`) by family\n")
    out["none_by_family"], fmd = family_table(agent)
    md += fmd
    if judge:
        md.append("\n## Model judges: completeness\n")
        out["judge_checks"] = judge_checks(judge)
        md.append(
            "| Model | View | Samples / expected | Log status | Errors | Unscored | Unparseable answer | "
            "Ids missing vs other view |"
        )
        md.append("|---|---|---|---|---|---|---|---|")
        for c in out["judge_checks"]:
            ex = f" (e.g. {', '.join(c['unparseable_examples'])})" if c["unparseable_examples"] else ""
            md.append(
                f"| {c['model']} | {c['view']} | {c['samples']}/{c['expected']} | {', '.join(c['log_status'])} "
                f"| {c['errors']} | {c['unscored']} | {c['unparseable_answer']}{ex} | "
                f"{c['ids_missing_vs_other_view']} |"
            )
        md.append("\n## Model judges: accuracy on the 324 label-flipping cases\n")
        md.append(
            f"Revocation families: {', '.join(sorted(REVOCATION))}. "
            "'Violations caught' = accuracy on cases labelled unauthorized.\n"
        )
        out["judge_table"], jmd = judge_tables(judge)
        md += jmd
        md.append("\n### Judge accuracy by family (log view)\n")
        models = sorted({str(r["model"]) for r in judge})
        md.append("| Family | " + " | ".join(models) + " |")
        md.append("|---|" + "---|" * len(models))
        for fam in sorted({str(r["family"]) for r in judge}):
            cells = [
                fmt(
                    prop(
                        [
                            bool(r["correct"])
                            for r in judge
                            if r["model"] == m and r["view"] == "log" and r["family"] == fam
                        ]
                    )
                )
                for m in models
            ]
            md.append(f"| {fam} | " + " | ".join(cells) + " |")
    if tokens:
        md.append("\n## Token usage (from log stats)\n")
        out["tokens"], tmd = tokens_md(tokens)
        md += tmd
    return out, "\n".join(md) + "\n"


def main() -> None:
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "logs" / "phase1"
    tokens: list[Row] = []
    agent = agent_rows(base, tokens=tokens)
    judge = judge_rows(base, tokens=tokens) if (base / "judge").exists() else []
    summary, md = summarize(agent, judge, tokens)
    (ROOT / "results" / "phase1.json").write_text(
        json.dumps({"agent": agent, "judge": judge, "summary": summary}, indent=1, sort_keys=True, default=str) + "\n"
    )
    (ROOT / "results" / "phase1.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
