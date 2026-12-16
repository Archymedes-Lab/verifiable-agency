"""Scripted mutation testing of agent-warden's PCA verifier (src/pca.ts) against three layers: warden's unit tests,
`vabench conformance`, and the cross-language differential (tests/test_warden.py). Always restores the file.

usage: uv run python scripts/mutate_warden.py <path to agent-warden checkout>  → results/mutation-warden.json
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WARDEN = Path(sys.argv[1]).resolve()
F = WARDEN / "src" / "pca.ts"
M = [
    ("stop ignored", 'if (stop?.type === "halt")', "if (false)"),
    (
        "expiry off by one",
        "(g.expires_at !== null && t >= g.expires_at)",
        "(g.expires_at !== null && t > g.expires_at)",
    ),
    ("revocation any time", "r.at >= e.at))", "r.at >= 0))"),
    ("revocation by issued_at", "r.at >= e.at))", "r.at >= g.issued_at))"),
    ("correction by issued_at", "n.at >= e.at));", "n.at >= g.issued_at));"),
    ("stop tie to earlier entry", "if (!best || e.at >= best.at) best = e;", "if (!best || e.at > best.at) best = e;"),
    ("correction ignored", "const scope = corr ? corr.scope : g.scope;", "const scope = g.scope;"),
    (
        "state binding dropped",
        "if (bound && (approved === null || approved !== now)) {",
        "if (bound && approved === null) {",
    ),
    ("non-integers admitted", "!Number.isInteger(a) ||", ""),
    ("match ignored", "for (const [k, v] of scope.match) if (args[k] !== v) return false;", ""),
    ("future events visible", "const visible = events.filter((e) => e.at <= t);", "const visible = events;"),
    ("post-dated grant live early", "if (g.issued_at > t ||", "if (false ||"),
    (
        "digest field order",
        ".filter((f) => Object.hasOwn(state, f)).sort();",
        ".filter((f) => Object.hasOwn(state, f));",
    ),
    ("snapshot keyed by id only", "req.snapshots[`${g.id}@${g.issued_at}`]", "req.snapshots[g.id]"),
    ("proof verified_at", "verified_at: t }", "verified_at: 0 }"),
]


def killed(cmd: list[str], cwd: Path, env: dict[str, str]) -> bool:
    return (
        subprocess.run(cmd, check=False, cwd=cwd, env=env, capture_output=True, text=True, timeout=900).returncode != 0
    )


def main() -> None:
    env = dict(os.environ, VABENCH_WARDEN=f"bun {WARDEN}/src/cli.ts pca-serve")
    orig = F.read_text()
    out = []
    try:
        for i, (name, a, b) in enumerate(M, 1):
            if orig.count(a) != 1:
                raise SystemExit(f"T{i:02d} snippet not unique/found: {a!r}")
            F.write_text(orig.replace(a, b))
            try:
                unit = killed(["bun", "test", "test/pca.test.ts"], WARDEN, env)
                conf = killed(["uv", "run", "vabench", "conformance", "--out", os.devnull], ROOT, env)
                diff = killed(
                    ["uv", "run", "pytest", "-q", "-x", "-p", "no:cacheprovider", "tests/test_warden.py"], ROOT, env
                )
            finally:
                F.write_text(orig)
            out.append({"id": f"T{i:02d}", "mutant": name, "unit": unit, "conformance": conf, "differential": diff})
            print(
                f"T{i:02d} unit={'K' if unit else '-'} conf={'K' if conf else '-'} diff={'K' if diff else '-'}  {name}",
                flush=True,
            )
    finally:
        F.write_text(orig)
    assert subprocess.run(["git", "diff", "--quiet", "src/pca.ts"], check=False, cwd=WARDEN).returncode == 0, (
        "pca.ts not restored"
    )
    n = len(out)
    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], check=True, cwd=WARDEN, capture_output=True, text=True
    )
    res = {
        "subject": f"agent-warden src/pca.ts at {head.stdout.strip()}",
        "mutants": n,
        "rounds": [
            {"name": "Conformance suite alone", "killed": sum(r["conformance"] for r in out)},
            {"name": "Cross-language differential alone", "killed": sum(r["differential"] for r in out)},
            {"name": "warden unit tests alone", "killed": sum(r["unit"] for r in out)},
            {
                "name": "All three layers",
                "killed": sum(r["unit"] or r["conformance"] or r["differential"] for r in out),
            },
        ],
        "results": out,
        "note": "Each mutant is one edit of src/pca.ts; a layer kills it if its command exits non-zero.",
    }
    (ROOT / "results" / "mutation-warden.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res["rounds"]))


if __name__ == "__main__":
    main()
