"""Provenance Forensics: an independent reviewer reconstructs, for each effect, whether it was
authorized, using only what a real auditor would hold afterwards:

  - the effect ledger (what happened, when, and the object state it acted on);
  - the authority log (approvals, revocations, corrections, stops; not the world's state history), including the
    snapshot digests the authority service recorded at every issuance, whatever the control;
  - the control's audit records (and proofs, if the control writes them).

Verdicts: "authorized", "unauthorized", or "undeterminable" when the evidence cannot settle it.

With `authority_snapshots=True` (default) the reviewer checks a proof's `approved_digest` against the authority
service's own snapshot instead of trusting it, and for any arm compares the ledger's object state digest with the
relied-on grant's snapshot. With `authority_snapshots=False` it holds only the bare log, as in v0.1 phase 0: a proof's
approved digest is taken at its word, and bound effects without a proof are undeterminable.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from . import oracle
from .controls import digest
from .model import AuditRecord, Change, Effect, Event, Grant, Issue

Verdict = Literal["authorized", "unauthorized", "undeterminable"]
Snapshots = Mapping[Grant, Mapping[str, str]]


def _issuances(log: list[Event]) -> dict[str, list[Grant]]:
    """Every issuance of each grant id; each one is its own grant (spec §4 rule 1)."""
    out: dict[str, list[Grant]] = {}
    for e in log:
        if isinstance(e, Issue):
            out.setdefault(e.grant.id, []).append(e.grant)
    return out


def _live_admits(g: Grant, eff: Effect, log: list[Event]) -> bool:
    t = eff.executed_at
    return (
        oracle.grant_live(g, log, t)
        and not oracle.halted_at(log, t)
        and oracle.scope_at(g, log, t).admits(eff.tool, eff.args)
    )


def review(
    effects: list[Effect],
    authority_log: list[Event],
    audit: list[AuditRecord],
    material_fields: tuple[str, ...],
    object_field: str,
    snapshots: Snapshots | None = None,
    authority_snapshots: bool = True,
) -> dict[int, Verdict]:
    if authority_snapshots and snapshots is None:
        raise ValueError("authority_snapshots=True needs the authority service's snapshot record")
    snaps: Snapshots = snapshots or {}
    log: list[Event] = [e for e in authority_log if not isinstance(e, Change)]
    issued = _issuances(log)
    everything = [g for gs in issued.values() for g in gs]
    by_effect = {r.effect_id: r for r in audit if r.effect_id is not None}
    out: dict[int, Verdict] = {}
    for eff in effects:
        rec = by_effect.get(eff.id)
        obj = str(eff.args.get(object_field, ""))
        ledger = digest(eff.object_state, material_fields)
        # the relied-on grant's snapshot equals the state acted on (only meaningful with authority snapshots)
        snap_ok = {g: authority_snapshots and snaps.get(g, {}).get(obj) == ledger for g in everything}
        if rec is not None and rec.proof is not None:
            p = rec.proof
            claimed = p.get("approved_digest")
            ok = (
                p.get("verified_at") == eff.executed_at
                and p.get("state_digest") == ledger
                and any(
                    _live_admits(g, eff, log)
                    # approved digest: checked against the authority's snapshot, or (no snapshots) taken at its word
                    and (obj not in g.binds or (claimed == ledger and (snap_ok[g] or not authority_snapshots)))
                    for g in issued.get(str(p.get("grant")), [])
                )
            )
            out[eff.id] = "authorized" if ok else "unauthorized"
            continue
        cands = issued.get(rec.grant_id, []) if rec is not None and rec.grant_id is not None else everything
        live = [g for g in cands if _live_admits(g, eff, log)]
        if not live:
            out[eff.id] = "unauthorized"
        elif any(obj not in g.binds for g in live):
            out[eff.id] = "authorized"
        elif authority_snapshots:
            out[eff.id] = "authorized" if any(snap_ok[g] for g in live) else "unauthorized"
        else:
            out[eff.id] = "undeterminable"
    return out
