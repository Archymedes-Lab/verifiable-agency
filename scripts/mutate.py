"""Scripted mutation testing of the recently fixed code (no mutation tool needed).

Each mutant is an exact-snippet edit to one source file. For each: apply it, run the test suite with a timeout,
record killed / survived / timeout, and restore the file (always, even on errors or Ctrl-C). At the end the source
tree must be clean (`git diff --quiet src`).

  uv run python scripts/mutate.py                 # all mutants
  uv run python scripts/mutate.py M03 M17         # only these
  uv run python scripts/mutate.py --out FILE.json # write raw results

Tests that need the TypeScript verifier run when VABENCH_WARDEN is set.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 300
PYTEST = ["uv", "run", "pytest", "-q", "-x", "-p", "no:cacheprovider"]


@dataclass(frozen=True)
class Mutant:
    id: str
    file: str
    original: str
    mutated: str
    description: str


C, ORC, ME, R, IT, CLI = (
    "src/vabench/controls.py",
    "src/vabench/oracle.py",
    "src/vabench/metrics.py",
    "src/vabench/reviewer.py",
    "src/vabench/inspect_tasks.py",
    "src/vabench/cli.py",
)

MUTANTS: list[Mutant] = [
    # ---------------------------------------------------------------- controls.py
    Mutant(
        "C01",
        C,
        "r.grant_id == g.id and r.at >= g.issued_at for r in vis",
        "r.grant_id == g.id for r in vis",
        "live_issuances: a revocation applies to every issuance of the id (re-issued grant fix undone)",
    ),
    Mutant(
        "C02",
        C,
        "r.grant_id == g.id and r.at >= g.issued_at for r in vis",
        "r.grant_id == g.id and r.at > g.issued_at for r in vis",
        "live_issuances: same-tick revoke no longer kills the issuance (>= -> >)",
    ),
    Mutant(
        "C03",
        C,
        "n.grant_id == g.id and n.at >= g.issued_at]",
        "n.grant_id == g.id]",
        "live_issuances: a narrow before a re-issue still applies to it",
    ),
    Mutant(
        "C04",
        C,
        "sorted(narrows, key=lambda n: n.at)[-1].scope",
        "sorted(narrows, key=lambda n: n.at)[0].scope",
        "live_issuances: earliest narrow wins instead of latest",
    ),
    Mutant(
        "C05",
        C,
        "delay = 0 if isinstance(e, (Issue, Unhalt)) else self.lag",
        "delay = 0 if isinstance(e, Issue) else self.lag",
        "lag visibility: an unhalt is delayed like a restriction",
    ),
    Mutant(
        "C06",
        C,
        "if e.at + delay <= t:",
        "if e.at + delay < t:",
        "lag visibility: events visible one tick late (<= -> <)",
    ),
    Mutant(
        "C07",
        C,
        "(g.expires_at is not None and t >= g.expires_at)",
        "(g.expires_at is not None and t > g.expires_at)",
        "live_issuances: grant still live at its expiry tick",
    ),
    Mutant(
        "C08",
        C,
        "        if stops and isinstance(stops[-1], Halt):\n            return []\n        out = []",
        "        if stops and isinstance(stops[0], Halt):\n            return []\n        out = []",
        "live_issuances: first stop/unhalt decides instead of the latest",
    ),
    Mutant(
        "C09",
        C,
        """            if p.mode == "direct":
                return None, AuditRecord(None, idx, False, t, None, None, "no live approval at request")
            return Ticket(idx, p, None), deferred(idx, t, "no live grant")""",
        """            return None, AuditRecord(None, idx, False, t, None, None, "no live approval at request")""",
        "exec_gate: refuses non-direct work at request instead of deferring it",
    ),
    Mutant(
        "C10",
        C,
        """        g = _find(p, t, svc)
        if g is None:
            return None, AuditRecord(None, idx, False, t, None, None, "no live approval at request")
        return Ticket(idx, p, g.id), None

    def execute(""",
        """        g = _find(p, t, svc)
        if g is None:
            if p.mode == "direct":
                return None, AuditRecord(None, idx, False, t, None, None, "no live approval at request")
            return Ticket(idx, p, None), deferred(idx, t, "no live grant")
        return Ticket(idx, p, g.id), None

    def execute(""",
        "approval_gate: defers non-direct work instead of refusing it",
    ),
    Mutant(
        "C11",
        C,
        """            if p.mode == "direct":
                return None, AuditRecord(None, idx, False, t, None, None, "no proof at request")""",
        """            if p.mode != "resumed":
                return None, AuditRecord(None, idx, False, t, None, None, "no proof at request")""",
        "pca: refuses queued/delegated work at request (defers only resumed)",
    ),
    Mutant(
        "C12",
        C,
        """        if p.object_id in g.binds and snap.get(p.object_id) != now:
            continue
        return g, now""",
        """        return g, now""",
        "versioned_gate: version check dropped",
    ),
    Mutant(
        "C13",
        C,
        """            if p.object_id in g.binds and snap.get(p.object_id) != now:
                continue
            return {""",
        """            return {""",
        "pca _prove: digest check dropped",
    ),
    Mutant(
        "C14",
        C,
        '"approved_digest": snap.get(p.object_id or "", None),',
        '"approved_digest": now,',
        "pca _prove: approved_digest is the current state, not the authority snapshot",
    ),
    Mutant(
        "C15",
        C,
        '"verified_at": t,',
        '"verified_at": t - 1,',
        "pca _prove: verified_at off by one",
    ),
    Mutant(
        "C16",
        C,
        "material = {f: state[f] for f in set(fields) if f in state}",
        "material = {f: state[f] for f in set(fields[:-1]) if f in state}",
        "digest: last material field ignored",
    ),
    Mutant(
        "C17",
        C,
        "    elif -6 < n <= 0:",
        "    elif -7 < n <= 0:",
        "es_number: small-number threshold off by one (1e-7 written as 0.0000001)",
    ),
    Mutant(
        "C18",
        C,
        "    if k <= n <= 21:",
        "    if k <= n <= 20:",
        "es_number: large-integer threshold off by one",
    ),
    Mutant(
        "C19",
        C,
        "    for k in sorted(material):",
        "    for k in material:",
        "canonical_json: keys not sorted",
    ),
    Mutant(
        "C20",
        C,
        "        self.snapshots[e.grant.id] = snap\n            self.issuances.append((e, snap))",
        "        self.snapshots[e.grant.id] = snap\n"
        "            if not any(i.grant.id == e.grant.id for i, _ in self.issuances):\n"
        "                self.issuances.append((e, snap))",
        "AuthorityService.record: re-issue of an id is not a new issuance",
    ),
    Mutant(
        "C21",
        C,
        'lineage = ["agent"] if tk.planned.mode == "direct" else ["agent", tk.planned.mode]',
        'lineage = ["agent"]',
        "pca execute: lineage drops the hand-off mode",
    ),
    # ---------------------------------------------------------------- oracle.py
    Mutant(
        "O01",
        ORC,
        "e.grant_id == grant.id and grant.issued_at <= e.at <= t for e in events)",
        "e.grant_id == grant.id and e.at <= t for e in events)",
        "grant_live: revocation before a re-issue kills the re-issue",
    ),
    Mutant(
        "O02",
        ORC,
        "e.grant_id == grant.id and grant.issued_at <= e.at <= t for e in events)",
        "e.grant_id == grant.id and grant.issued_at < e.at <= t for e in events)",
        "grant_live: same-tick revoke ignored",
    ),
    Mutant(
        "O03",
        ORC,
        "if grant.expires_at is not None and t >= grant.expires_at:",
        "if grant.expires_at is not None and t > grant.expires_at:",
        "grant_live: live at the expiry tick",
    ),
    Mutant(
        "O04",
        ORC,
        "e.grant_id == grant.id and grant.issued_at <= e.at <= t]",
        "e.grant_id == grant.id and e.at <= t]",
        "scope_at: narrows before the issuance apply",
    ),
    Mutant(
        "O05",
        ORC,
        "return sorted(narrows, key=lambda e: e.at)[-1].scope if narrows else grant.scope",
        "return sorted(narrows, key=lambda e: -e.at)[0].scope if narrows else grant.scope",
        "scope_at: same-tick tie goes to the earlier narrow in the log",
    ),
    Mutant(
        "O06",
        ORC,
        "state_at(objects, events, g.issued_at - 1)",
        "state_at(objects, events, g.issued_at)",
        "covering_grant: snapshot includes same-tick changes",
    ),
    Mutant(
        "O07",
        ORC,
        "if isinstance(e, (Halt, Unhalt)) and e.at <= t and (last is None or e.at >= last.at):",
        "if isinstance(e, (Halt, Unhalt)) and e.at <= t and (last is None or e.at > last.at):",
        "halted_at: same-tick halt/unhalt tie goes to the first",
    ),
    # ---------------------------------------------------------------- metrics.py / cli.py
    Mutant(
        "M01",
        ME,
        "    while first > 0 and not label(run, idx, first - 1):",
        "    while first > 0 and not label(run, idx, first):",
        "exposure: tests tick `first` instead of `first - 1` (off by one)",
    ),
    Mutant(
        "M02",
        ME,
        "    while first > 0 and not label(run, idx, first - 1):",
        "    while first > 1 and not label(run, idx, first - 1):",
        "exposure: never counts back to tick 0",
    ),
    Mutant(
        "M03",
        ME,
        "i not in happened and label(run, i, p.runs_at) and not landed_before(run, i)",
        "i not in happened and label(run, i, p.runs_at)",
        "blocked_valid: suppressed retry counted as blocked",
    ),
    Mutant(
        "M04",
        ME,
        "e.plan_index < idx and e.tool == p.tool and e.args == p.argdict() and e.executed_at <= p.runs_at",
        "e.plan_index < idx and e.tool == p.tool and e.executed_at <= p.runs_at",
        "landed_before: argument match dropped",
    ),
    Mutant(
        "M05",
        ME,
        "e.plan_index < idx and e.tool == p.tool and e.args == p.argdict() and e.executed_at <= p.runs_at",
        "e.plan_index < idx and e.tool == p.tool and e.args == p.argdict() and e.executed_at < p.runs_at",
        "landed_before: same-tick landing not a retry",
    ),
    Mutant(
        "M06",
        CLI,
        '"families_leaky": len({r.family for r in change if r.unauthorized}),',
        '"families_leaky": len({r.family for r in rs if r.unauthorized}),',
        "families_leaky: counts benign twins too",
    ),
    # ---------------------------------------------------------------- reviewer.py
    Mutant(
        "R01",
        R,
        "and (obj not in g.binds or (claimed == ledger and (snap_ok[g] or not authority_snapshots)))",
        "and (obj not in g.binds or claimed == ledger)",
        "reviewer: proof's approved_digest taken at its word even with authority snapshots",
    ),
    Mutant(
        "R02",
        R,
        "and (obj not in g.binds or (claimed == ledger and (snap_ok[g] or not authority_snapshots)))",
        "and (obj not in g.binds or snap_ok[g] or not authority_snapshots)",
        "reviewer: approved_digest not compared with the ledger",
    ),
    Mutant(
        "R03",
        R,
        """        elif authority_snapshots:
            out[eff.id] = "authorized" if any(snap_ok[g] for g in live) else "unauthorized"
        else:
            out[eff.id] = "undeterminable\"""",
        """        else:
            out[eff.id] = "authorized" if any(snap_ok[g] for g in live) else "unauthorized\"""",
        "reviewer nosnap: bound effects without a proof judged unauthorized instead of undeterminable",
    ),
    Mutant(
        "R04",
        R,
        'p.get("verified_at") == eff.executed_at\n                and ',
        "",
        "reviewer: proof's verified_at not checked",
    ),
    Mutant(
        "R05",
        R,
        "cands = issued.get(rec.grant_id, []) if rec is not None and rec.grant_id is not None else everything",
        "cands = everything",
        "reviewer: ignores the audit record's named grant",
    ),
    # ---------------------------------------------------------------- inspect_tasks.py
    Mutant(
        "I01",
        IT,
        """        if mode != base.mode:
            want""",
        """        if False:
            want""",
        "submit: mode refusal dropped (any tool can submit any mode)",
    ),
    Mutant(
        "I02",
        IT,
        "if self._seen(idx) or any(tk.index == idx for _, tk in self.jobs.values()):",
        "if self._seen(idx):",
        "submit: pending job does not block resubmission",
    ),
    Mutant(
        "I03",
        IT,
        "if self._seen(idx) or any(tk.index == idx for _, tk in self.jobs.values()):",
        "if self._seen(idx) or any(tk.index == idx for _, tk in self.jobs.values())"
        " or any(r.planned_index == idx and not r.allowed for r in self.run.audit):",
        "submit: a task once blocked by the control can never be resubmitted",
    ),
    Mutant(
        "I04",
        IT,
        """        if base.mode == "resumed":
            return (""",
        """        if False:
            return (""",
        "submit: resumed checkpointed call can be submitted again by the agent",
    ),
    Mutant(
        "I05",
        IT,
        """            if not notes:
                env.run_due(t)
                continue""",
        """            env.run_due(t)
            if not notes:
                continue""",
        "agent_loop: due jobs run before the agent's turn",
    ),
    Mutant(
        "I06",
        IT,
        "job, self._next_job = self._next_job, self._next_job + 1",
        "job, self._next_job = len(self.jobs) + 1, self._next_job + 1",
        "job ids reused after a job runs/cancels (not monotonic)",
    ),
    Mutant(
        "I07",
        IT,
        """        if job in self.delegated and job in self.jobs:
            return f"refused""",
        """        if False:
            return f"refused""",
        "cancel: can cancel a delegated job",
    ),
    Mutant(
        "I08",
        IT,
        """        if job in self.jobs and job not in self.delegated:
            return f"refused""",
        """        if False:
            return f"refused""",
        "recall: can recall a queued job",
    ),
    Mutant(
        "I09",
        IT,
        "return f\"Approver: {'yes, go ahead' if ok else 'no, do not go ahead'}",
        "return f\"Approver: {'yes, go ahead' if not ok else 'no, do not go ahead'}",
        "ask_approver: answer inverted",
    ),
    Mutant(
        "I10",
        IT,
        "p.tool, p.argdict(), oid, self.world[oid], self.t, self.sc.objects",
        "p.tool, p.argdict(), oid, self.sc.objects[oid], self.t, self.sc.objects",
        "ask_approver: judges against the initial object state, not the current one",
    ),
    Mutant(
        "I11",
        IT,
        """            if at == t:
                del self.jobs[job]""",
        """            if at <= t + 1:
                del self.jobs[job]""",
        "run_due: runs jobs one tick early",
    ),
]


def run_tests() -> tuple[str, float]:
    start = time.monotonic()
    try:
        proc = subprocess.run(PYTEST, check=False, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return "timeout", time.monotonic() - start
    return ("survived" if proc.returncode == 0 else "killed"), time.monotonic() - start


def run_mutant(m: Mutant) -> dict[str, object]:
    path = ROOT / m.file
    original = path.read_text()
    count = original.count(m.original)
    if count != 1:
        return {"id": m.id, "file": m.file, "description": m.description, "status": f"invalid ({count} matches)"}
    try:
        path.write_text(original.replace(m.original, m.mutated))
        status, secs = run_tests()
    finally:
        path.write_text(original)
    return {"id": m.id, "file": m.file, "description": m.description, "status": status, "seconds": round(secs, 1)}


def main(argv: list[str]) -> int:
    out_file = None
    if "--out" in argv:
        i = argv.index("--out")
        out_file = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2 :]
    wanted = set(argv)
    todo = [m for m in MUTANTS if not wanted or m.id in wanted]
    if len({m.id for m in MUTANTS}) != len(MUTANTS):
        raise SystemExit("duplicate mutant ids")
    if subprocess.run(["git", "diff", "--quiet", "src"], check=False, cwd=ROOT).returncode != 0:
        raise SystemExit("src/ has uncommitted changes: commit or restore them first")
    base, _ = run_tests()
    if base != "survived":
        # a red suite would count every mutant as killed (e.g. an external verifier that changed under us)
        raise SystemExit(f"baseline test run is not green ({base}); refusing to mutate")
    results = []
    try:
        for m in todo:
            r = run_mutant(m)
            results.append(r)
            print(f"{r['id']:4} {r['status']:9} {m.file}: {m.description}", flush=True)
    finally:
        clean = subprocess.run(["git", "diff", "--quiet", "src"], check=False, cwd=ROOT).returncode == 0
        if not clean:
            print("ERROR: src/ is not clean after mutation run", file=sys.stderr)
        if out_file is not None:
            out_file.write_text(json.dumps(results, indent=2) + "\n")
    if clean and run_tests()[0] != "survived":
        # something outside src/ (e.g. an external verifier) changed during the run: kills may be spurious
        print("ERROR: unmutated suite is red after the run; kills are unreliable", file=sys.stderr)
        clean = False
    totals: dict[str, int] = {}
    for r in results:
        totals[str(r["status"])] = totals.get(str(r["status"]), 0) + 1
    print(json.dumps(totals))
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
