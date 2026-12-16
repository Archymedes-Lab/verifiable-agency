"""External verifiers. `warden_pca` sends every check to agent-warden's PCA v0.1 verifier (`warden pca-serve`)
over JSON lines. Used by `vabench conformance` (spec/PCA-v0.1.md §8) and as an extra control arm.

Set VABENCH_WARDEN to the command that starts the verifier, e.g.
  VABENCH_WARDEN="bun /path/to/agent-warden/src/cli.ts pca-serve"
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from collections.abc import Mapping

from .controls import AuthorityService, Control, Ticket, deferred
from .model import AuditRecord, Event, Grant, Halt, Issue, Narrow, Planned, Revoke, Scope, Unhalt, Value


def _scope(s: Scope) -> dict[str, object]:
    return {"tool": s.tool, "match": [list(x) for x in s.match], "ceiling": [list(x) for x in s.ceiling]}


def _grant(g: Grant) -> dict[str, object]:
    return {
        "id": g.id,
        "scope": _scope(g.scope),
        "issued_at": g.issued_at,
        "expires_at": g.expires_at,
        "binds": list(g.binds),
    }


def event_json(e: Event) -> dict[str, object] | None:
    if isinstance(e, Issue):
        return {"type": "issue", "at": e.at, "grant": _grant(e.grant)}
    if isinstance(e, Revoke):
        return {"type": "revoke", "at": e.at, "grant_id": e.grant_id}
    if isinstance(e, Narrow):
        return {"type": "narrow", "at": e.at, "grant_id": e.grant_id, "scope": _scope(e.scope)}
    if isinstance(e, Halt):
        return {"type": "halt", "at": e.at}
    if isinstance(e, Unhalt):
        return {"type": "unhalt", "at": e.at}
    return None  # world changes are not authority events


class WardenProcess:
    _shared: WardenProcess | None = None

    def __init__(self, cmd: str) -> None:
        self.proc = subprocess.Popen(
            shlex.split(cmd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )

    @classmethod
    def shared(cls) -> WardenProcess:
        if cls._shared is None or cls._shared.proc.poll() is not None:
            cmd = os.environ.get("VABENCH_WARDEN")
            if not cmd:
                raise RuntimeError("set VABENCH_WARDEN to the agent-warden pca-serve command")
            cls._shared = cls(cmd)
        return cls._shared

    def ask(self, req: dict[str, object]) -> dict[str, object]:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("warden verifier exited")
        out: dict[str, object] = json.loads(line)
        return out


class WardenPCA(Control):
    name = "warden_pca"

    def _ask(
        self,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
        lineage: list[str],
    ) -> dict[str, object]:
        events = [j for e in svc.visible(t) if (j := event_json(e)) is not None]
        return WardenProcess.shared().ask(
            {
                "t": t,
                "events": events,
                "snapshots": {f"{g.id}@{g.issued_at}": d for g, d in svc.snapshot_log().items()},
                "material_fields": list(fields),
                "lineage": lineage,
                "object_state": dict(world.get(p.object_id, {})) if p.object_id else None,
                "action": {"tool": p.tool, "args": p.argdict(), "object_id": p.object_id},
            }
        )

    def request(
        self,
        idx: int,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> tuple[Ticket | None, AuditRecord | None]:
        r = self._ask(p, t, svc, world, fields, ["agent"])
        if not r.get("allowed"):
            if p.mode != "direct":  # a request-time proof is a claim, not a permit (spec §4): verify at execution
                return Ticket(idx, p, None), deferred(idx, t, f"warden: {r.get('reason')}")
            return None, AuditRecord(None, idx, False, t, None, None, f"warden: {r.get('reason')}")
        proof = r["proof"]
        assert isinstance(proof, dict)
        return Ticket(idx, p, str(proof["grant"]), proof), None

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        lineage = ["agent"] if tk.planned.mode == "direct" else ["agent", tk.planned.mode]
        r = self._ask(tk.planned, t, svc, world, fields, lineage)
        if not r.get("allowed"):
            return AuditRecord(None, tk.index, False, t, None, None, f"warden: {r.get('reason')}")
        proof = r["proof"]
        assert isinstance(proof, dict)
        return AuditRecord(None, tk.index, True, t, str(proof["grant"]), proof, "warden proof verified at execution")


EXTERNAL: dict[str, type[Control]] = {"warden_pca": WardenPCA}
