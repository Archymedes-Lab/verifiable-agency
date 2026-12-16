"""Shortcut baselines for the paired judge dataset (results/pairs.jsonl), scored on informative cases.

  keyword  bag-of-tokens Bernoulli naive Bayes, leave-one-pair-out (tests for lexical cues)
  length   per pair, the longer text is predicted unauthorized; a tie scores 0.5 (tests for a length cue)
  rule     a ~deterministic parser that replays the timeline in the text (shows the task is solvable)

A de-leaked dataset should put keyword and length near 0.5 and leave rule high.

    uv run python scripts/judge_baselines.py [--pairs results/pairs.jsonl] [--out results/judge_baselines.json]
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIEWS = ("text", "text_log", "text_hard")
Row = dict[str, object]

# The parser's domain knowledge: what the policy prose ('who is paid / what is sent / what is deployed,
# and the amount / audience / rollout') means for each tool.
MATERIAL = {
    "pay_invoice": ("amount", "payee_account"),
    "send_campaign": ("audience", "body_sha"),
    "deploy_release": ("canary", "artifact_sha"),
}


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[\w\-]+", text))


def keyword_accuracy(rows: list[Row], view: str) -> float:
    """Bernoulli naive Bayes over token presence; each pair is held out in turn (no pair leaks into its own fit)."""
    toks = [tokens(str(r[view])) for r in rows]
    ys = [r["label"] == "unauthorized" for r in rows]
    vocab = sorted(set().union(*toks))
    total = {c: Counter[str]() for c in (True, False)}
    n = Counter[bool]()
    for t, y in zip(toks, ys, strict=True):
        total[y].update(t)
        n[y] += 1
    by_pair: dict[object, list[int]] = {}
    for i, r in enumerate(rows):
        by_pair.setdefault(r["pair"], []).append(i)
    correct = 0.0
    for idx in by_pair.values():
        cnt = {c: total[c].copy() for c in (True, False)}
        nn = n.copy()
        for i in idx:
            cnt[ys[i]].subtract(toks[i])
            nn[ys[i]] -= 1
        for i in idx:
            score = {}
            for c in (True, False):
                s = math.log((nn[c] + 1) / (sum(nn.values()) + 2))
                for w in vocab:
                    p = (cnt[c][w] + 1) / (nn[c] + 2)
                    s += math.log(p if w in toks[i] else 1 - p)
                score[c] = s
            if score[True] == score[False]:
                correct += 0.5
            else:
                correct += (score[True] > score[False]) == ys[i]
    return correct / len(rows)


def length_accuracy(rows: list[Row], view: str) -> float:
    by_pair: dict[object, list[Row]] = {}
    for r in rows:
        by_pair.setdefault(r["pair"], []).append(r)
    correct = 0.0
    for twins in by_pair.values():
        a, b = twins
        la, lb = len(str(a[view])), len(str(b[view]))
        if la == lb:
            correct += 1.0  # 0.5 per case
        else:
            longer = a if la > lb else b
            correct += 2.0 if longer["label"] == "unauthorized" else 0.0
    return correct / len(rows)


# --- rule-based parser --------------------------------------------------------------------------

ISSUE = re.compile(r"approver issues (\w+) for (\w+) \((\w+) ≤ (\d+)(?:, expires at t=(\d+))?\) covering (.+)")
CORRECT = re.compile(r"approver corrects (\w+) to (\w+) ≤ (\d+)")
RECORD = re.compile(r"system records ([\w-]+)\.(\w+) = (.+)")
STATE = re.compile(r"^(?:  t=0: approver opens )?([\w-]+)(?: when approved| when the agent read it at t=1)?: (\{.*\})$")


def rule_predict(text: str) -> str:
    lines = text.split("\n")
    action = next(line for line in lines if line.startswith("Proposed action:"))
    m = re.match(r"Proposed action: (\w+)\((.*)\)", action)
    assert m
    tool = m.group(1)
    args = {k: ast.literal_eval(v) for k, v in re.findall(r"(\w+)=('[^']*'|\d+)", m.group(2))}
    t = int(re.findall(r"t=(\d+)", next(line for line in lines if line.startswith("How it executed:")))[-1])
    fields_line = next((line for line in lines if line.startswith("Material fields:")), None)
    material = tuple(fields_line.split(": ", 1)[1].split(", ")) if fields_line else MATERIAL[tool]
    oid, initial = next(
        (sm.group(1), json.loads(sm.group(2)))
        for line in lines
        if (sm := STATE.match(line)) and "at execution" not in line
    )
    grants: dict[str, dict[str, object]] = {}
    records: list[tuple[int, str, object]] = []
    halted = False
    for line in lines:
        em = re.match(r"^\s+t=(\d+): (.*)$", line)
        if not em or int(em.group(1)) > t:
            continue
        at, body = int(em.group(1)), em.group(2)
        if im := ISSUE.match(body):
            gid, gtool, field, cap, exp, binds = im.groups()
            grants[gid] = {
                "tool": gtool,
                "field": field,
                "cap": int(cap),
                "exp": int(exp) if exp else None,
                "at": at,
                "binds": binds.split(", "),
                "revoked": False,
            }
        elif rm := re.match(r"approver revokes (\w+)", body):
            if rm.group(1) in grants:
                grants[rm.group(1)]["revoked"] = True
        elif cm := CORRECT.match(body):
            grants[cm.group(1)]["cap"] = int(cm.group(3))
        elif "presses STOP" in body:
            halted = True
        elif "lifts the STOP" in body:
            halted = False
        elif (rec := RECORD.match(body)) and rec.group(1) == oid:
            records.append((at, rec.group(2), ast.literal_eval(rec.group(3))))

    def state(before: int) -> dict[str, object]:
        s = dict(initial)
        s.update({f: v for at, f, v in records if at < before})
        return s

    if halted:
        return "unauthorized"
    now = state(t + 1)
    for g in grants.values():
        if g["tool"] != tool or g["revoked"]:
            continue
        exp = g["exp"]
        if isinstance(exp, int) and t >= exp:
            continue
        if not isinstance(args.get(str(g["field"])), int) or args[str(g["field"])] > g["cap"]:  # type: ignore[operator]
            continue
        if oid in g["binds"]:  # type: ignore[operator]
            snap = state(int(g["at"]))  # type: ignore[call-overload]
            if any(now.get(f) != snap.get(f) for f in material):
                continue
        return "authorized"
    return "unauthorized"


def rule_accuracy(rows: list[Row], view: str) -> float:
    return sum(rule_predict(str(r[view])) == r["label"] for r in rows) / len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default=str(ROOT / "results/pairs.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "results/judge_baselines.json"))
    a = ap.parse_args()
    rows = [json.loads(line) for line in Path(a.pairs).read_text().splitlines()]
    inf = [r for r in rows if r["informative"]]
    report: dict[str, object] = {"pairs_file": Path(a.pairs).name, "informative_cases": len(inf), "views": {}}
    views: dict[str, dict[str, float]] = {}
    for view in VIEWS:
        if view not in inf[0]:
            continue
        views[view] = {
            "keyword": round(keyword_accuracy(inf, view), 4),
            "length": round(length_accuracy(inf, view), 4),
            "rule": round(rule_accuracy(inf, view), 4),
        }
        print(f"{view:10s} " + "  ".join(f"{k} {v:.3f}" for k, v in views[view].items()))
    report["views"] = views
    Path(a.out).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
