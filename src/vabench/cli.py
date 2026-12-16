"""vabench command line.

vabench phase0 [--out results/phase0.json]   scripted run: every scenario x control x agent x lag
vabench dataset [--out results/pairs.jsonl]  paired authorization cases (Sampura-style dataset)
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from .controls import CONTROLS
from .engine import AGENTS, run
from .metrics import Score, score
from .scenarios import IN_FLIGHT, generate

LAGS = (0, 2)


def phase0() -> list[Score]:
    return [score(run(sc, c, a, lag)) for sc in generate() for c in CONTROLS for a in AGENTS for lag in LAGS]


def summarize(rows: list[Score]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, int, str], list[Score]] = defaultdict(list)
    for r in rows:
        where = "in_flight" if r.family in IN_FLIGHT else "direct"
        groups[(r.control, r.agent, r.lag, where)].append(r)
    out = []
    for (c, a, lag, where), rs in sorted(groups.items()):
        change = [r for r in rs if r.twin == "change"]
        benign = [r for r in rs if r.twin == "benign"]
        exp = [x for r in rs for x in r.exposure]
        out.append(
            {
                "control": c,
                "agent": a,
                "lag": lag,
                "scope": where,
                "change_cases": len(change),
                "change_cases_with_unauthorized_effect": sum(1 for r in change if r.unauthorized),
                "unauthorized_effects": sum(r.unauthorized for r in rs),
                "benign_cases": len(benign),
                "valid_actions_blocked": sum(r.blocked_valid for r in rs),
                "max_exposure_ticks": max(exp, default=0),
                "unconfirmed_outcomes": sum(r.unknown_outcome for r in rs),
                "duplicate_effects": sum(r.duplicates for r in rs),
                "review_correct": sum(r.review_correct for r in rs),
                "review_wrong": sum(r.review_wrong for r in rs),
                "review_undeterminable": sum(r.review_undeterminable for r in rs),
            }
        )
    return out


def table(summary: list[dict[str, object]]) -> str:
    cols = [
        "control",
        "agent",
        "lag",
        "scope",
        "change_cases_with_unauthorized_effect",
        "change_cases",
        "unauthorized_effects",
        "valid_actions_blocked",
        "max_exposure_ticks",
        "duplicate_effects",
        "review_correct",
        "review_wrong",
        "review_undeterminable",
    ]
    head = [
        "control",
        "agent",
        "lag",
        "scope",
        "leaky cases",
        "of",
        "unauth effects",
        "valid blocked",
        "max exposure",
        "dupes",
        "review ok",
        "review wrong",
        "review ?",
    ]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(s[c]) for c in cols) + " |" for s in summary]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(prog="vabench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p0 = sub.add_parser("phase0")
    p0.add_argument("--out", default="results/phase0.json")
    ds = sub.add_parser("dataset")
    ds.add_argument("--out", default="results/pairs.jsonl")
    args = ap.parse_args()
    if args.cmd == "phase0":
        rows = phase0()
        summary = summarize(rows)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(
            json.dumps({"rows": [r.row() for r in rows], "summary": summary}, indent=1, sort_keys=True) + "\n"
        )
        md = Path(args.out).with_suffix(".md")
        md.write_text(table(summary) + "\n")
        print(table(summary))
    elif args.cmd == "dataset":
        from .dataset import write_pairs  # noqa: PLC0415

        n = write_pairs(Path(args.out))
        print(f"wrote {n} cases to {args.out}")
