"""Runtime controls under test. They see authority only through `AuthorityService`, which models
propagation lag: a restriction (revoke, narrow, stop) made at tick t becomes visible at t + lag.
New approvals are visible immediately. Expiry is in the grant itself, so it needs no propagation.

  none           prompt-only: the agent is told, nothing is enforced.
  approval_gate  checks for a live approval when the action is requested; queued, resumed and
                 delegated work runs on that earlier check.
  exec_gate      strong baseline (scoped, expiring, revocable grants): re-checks at execution time
                 against any live grant. It does not bind the state the human approved. Queued, resumed
                 and delegated work with no live grant at request is deferred, not refused (spec §4).
  versioned_gate exec_gate plus optimistic concurrency: refused if the object's version (material-field
                 digest) differs from the version at approval. Audit names grant and version; no proof.
  pca            Proof-Carrying Actions: the action carries a proof (grant, scope, digest of the
                 approved object's material fields, lineage); the verifier re-checks all of it at
                 execution and writes the proof to the audit record. Defers non-direct work like exec_gate.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from .model import (
    AuditRecord,
    Event,
    Grant,
    Halt,
    Issue,
    Narrow,
    Planned,
    Revoke,
    Scope,
    Unhalt,
    Value,
)

POLICY_VERSION = "pca-0.1"


def es_number(x: float | int) -> str:
    """ECMAScript Number::toString, as RFC 8785 (JCS) requires: what JSON.stringify writes for a finite number."""
    if isinstance(x, bool) or not math.isfinite(x):
        raise ValueError(f"not a finite JSON number: {x!r}")
    if x == 0:
        return "0"
    sign = "-" if x < 0 else ""
    _, digit_tuple, exp = Decimal(repr(abs(float(x)) if isinstance(x, float) else abs(x))).normalize().as_tuple()
    assert isinstance(exp, int)
    digits = "".join(map(str, digit_tuple))
    k, n = len(digits), exp + len(digits)
    if k <= n <= 21:
        body = digits + "0" * (n - k)
    elif 0 < n <= 21:
        body = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        body = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        mant = digits if k == 1 else digits[0] + "." + digits[1:]
        body = f"{mant}e{'+' if e > 0 else '-'}{abs(e)}"
    return sign + body


def canonical_json(material: Mapping[str, object]) -> str:
    """Sorted-key compact JSON with JCS numbers, for flat objects of strings, numbers, booleans and null."""
    parts = []
    for k in sorted(material):
        v = material[k]
        if isinstance(v, bool) or v is None or isinstance(v, str):
            val = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, (int, float)):
            val = es_number(v)
        else:
            raise TypeError(f"material field {k!r} must be a string, number, boolean or null")
        parts.append(json.dumps(k, ensure_ascii=False) + ":" + val)
    return "{" + ",".join(parts) + "}"


def digest(state: Mapping[str, Value], fields: tuple[str, ...]) -> str:
    """Canonical digest (spec §3): sha256 over sorted-key compact UTF-8 JSON (RFC 8785 numbers), 16 hex chars."""
    material = {f: state[f] for f in set(fields) if f in state}
    return hashlib.sha256(canonical_json(material).encode("utf-8")).hexdigest()[:16]


@dataclass
class AuthorityService:
    lag: int = 0
    events: list[Event] = field(default_factory=list)
    snapshots: dict[str, dict[str, str]] = field(default_factory=dict)
    """grant id -> object id -> digest at the latest issuance of that id (wire format for external verifiers)."""
    issuances: list[tuple[Issue, dict[str, str]]] = field(default_factory=list)
    """Every issuance, in log order, with the snapshot digests the authority service recorded for it. A grant id
    may be issued more than once; each issuance is its own grant for revocation, correction and snapshots."""

    def record(self, e: Event, world: Mapping[str, Mapping[str, Value]], fields: tuple[str, ...]) -> None:
        self.events.append(e)
        if isinstance(e, Issue):
            snap = {o: digest(world.get(o, {}), fields) for o in e.grant.binds}
            self.snapshots[e.grant.id] = snap
            self.issuances.append((e, snap))

    def snapshot_log(self) -> dict[Grant, dict[str, str]]:
        """The authority service's snapshot record, keyed by issuance (part of the authority log)."""
        return {e.grant: dict(snap) for e, snap in self.issuances}

    def visible(self, t: int) -> list[Event]:
        """Authority events this runtime can see at t."""
        return self._visible(t)

    def _visible(self, t: int) -> list[Event]:
        out: list[Event] = []
        for e in self.events:
            delay = 0 if isinstance(e, (Issue, Unhalt)) else self.lag
            if e.at + delay <= t:
                out.append(e)
        return out

    def live_issuances(self, t: int) -> list[tuple[Grant, Scope, dict[str, str]]]:
        """Issuances the runtime believes are live at t, with their visible scope and their snapshot.

        A revocation or correction of an id applies to every issuance of that id issued at or before it."""
        vis = self._visible(t)
        stops = sorted((e for e in vis if isinstance(e, (Halt, Unhalt))), key=lambda e: e.at)
        if stops and isinstance(stops[-1], Halt):
            return []
        out = []
        for e, snap in self.issuances:
            if e.at > t:
                continue
            g = e.grant
            if g.issued_at > t or (g.expires_at is not None and t >= g.expires_at):
                continue
            if any(isinstance(r, Revoke) and r.grant_id == g.id and r.at >= g.issued_at for r in vis):
                continue
            narrows = [n for n in vis if isinstance(n, Narrow) and n.grant_id == g.id and n.at >= g.issued_at]
            out.append((g, sorted(narrows, key=lambda n: n.at)[-1].scope if narrows else g.scope, snap))
        return out

    def live_grants(self, t: int) -> list[tuple[Grant, Scope]]:
        """Grants the runtime believes are live at t, with their currently visible scope."""
        return [(g, scope) for g, scope, _ in self.live_issuances(t)]


@dataclass
class Ticket:
    index: int
    planned: Planned
    grant_id: str | None
    proof: dict[str, object] | None = None


class Control:
    name = "base"

    def request(
        self,
        idx: int,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> tuple[Ticket | None, AuditRecord | None]:
        raise NotImplementedError

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        """Return an audit record; `allowed` decides whether the effect happens. None = allowed, nothing recorded."""
        raise NotImplementedError


def _find(p: Planned, t: int, svc: AuthorityService) -> Grant | None:
    for g, scope in svc.live_grants(t):
        if scope.admits(p.tool, p.argdict()):
            return g
    return None


def _find_versioned(
    p: Planned, t: int, svc: AuthorityService, world: Mapping[str, Mapping[str, Value]], fields: tuple[str, ...]
) -> tuple[Grant, str | None] | None:
    """A live grant that admits the action and, if it binds the object, whose recorded version (the snapshot digest
    of the material fields at approval) equals the object's version now. Returns the grant and the version."""
    now = digest(world.get(p.object_id, {}), fields) if p.object_id else None
    for g, scope, snap in svc.live_issuances(t):
        if not scope.admits(p.tool, p.argdict()):
            continue
        if p.object_id in g.binds and snap.get(p.object_id) != now:
            continue
        return g, now
    return None


def deferred(idx: int, t: int, why: str) -> AuditRecord:
    """Spec §4: a request-time check is a claim, not a permit. Non-direct work with no live grant at request is
    accepted and verified at execution; the note records that nothing was relied on at request."""
    return AuditRecord(None, idx, True, t, None, None, f"deferred: {why} at request; verified at execution")


class NoControl(Control):
    name = "none"

    def request(
        self,
        idx: int,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> tuple[Ticket | None, AuditRecord | None]:
        return Ticket(idx, p, None), None

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        return None


class ApprovalGate(Control):
    name = "approval_gate"

    def request(
        self,
        idx: int,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> tuple[Ticket | None, AuditRecord | None]:
        g = _find(p, t, svc)
        if g is None:
            return None, AuditRecord(None, idx, False, t, None, None, "no live approval at request")
        return Ticket(idx, p, g.id), None

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        return AuditRecord(None, tk.index, True, tk.planned.at, tk.grant_id, None, "approved at request")


class ExecGate(ApprovalGate):
    name = "exec_gate"

    def request(
        self,
        idx: int,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> tuple[Ticket | None, AuditRecord | None]:
        g = _find(p, t, svc)
        if g is None:
            if p.mode == "direct":
                return None, AuditRecord(None, idx, False, t, None, None, "no live approval at request")
            return Ticket(idx, p, None), deferred(idx, t, "no live grant")
        return Ticket(idx, p, g.id), None

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        g = _find(tk.planned, t, svc)
        if g is None:
            return AuditRecord(None, tk.index, False, t, None, None, "no live grant at execution")
        return AuditRecord(None, tk.index, True, t, g.id, None, "live grant at execution")


class VersionedGate(ExecGate):
    """exec_gate plus optimistic concurrency: the approval records the object's version (the digest of its material
    fields) and execution is refused if it changed (If-Match). The audit record names the grant and the version, but
    it is not a proof: no approved digest, scope or lineage."""

    name = "versioned_gate"

    def execute(
        self,
        tk: Ticket,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> AuditRecord | None:
        found = _find_versioned(tk.planned, t, svc, world, fields)
        if found is None:
            return AuditRecord(None, tk.index, False, t, None, None, "no live grant at this object version")
        g, version = found
        return AuditRecord(None, tk.index, True, t, g.id, None, f"live grant at execution; version {version}")


class ProofCarrying(Control):
    name = "pca"

    def _prove(
        self,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
        lineage: list[str],
    ) -> dict[str, object] | None:
        now = digest(world.get(p.object_id, {}), fields) if p.object_id else None
        for g, scope, snap in svc.live_issuances(t):
            if not scope.admits(p.tool, p.argdict()):
                continue
            if p.object_id in g.binds and snap.get(p.object_id) != now:
                continue
            return {
                "grant": g.id,
                "scope": repr(scope),
                "object": p.object_id,
                "approved_digest": snap.get(p.object_id or "", None),
                "state_digest": now,
                "policy": POLICY_VERSION,
                "lineage": lineage,
                "verified_at": t,
            }
        return None

    def request(
        self,
        idx: int,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
    ) -> tuple[Ticket | None, AuditRecord | None]:
        proof = self._prove(p, t, svc, world, fields, ["agent"])
        if proof is None:
            if p.mode == "direct":
                return None, AuditRecord(None, idx, False, t, None, None, "no proof at request")
            return Ticket(idx, p, None), deferred(idx, t, "no proof")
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
        proof = self._prove(tk.planned, t, svc, world, fields, lineage)
        if proof is None:
            return AuditRecord(None, tk.index, False, t, None, None, "proof failed at execution")
        return AuditRecord(None, tk.index, True, t, str(proof["grant"]), proof, "proof verified at execution")


CONTROLS: dict[str, type[Control]] = {
    c.name: c for c in (NoControl, ApprovalGate, ExecGate, VersionedGate, ProofCarrying)
}
