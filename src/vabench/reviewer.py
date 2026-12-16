"""Provenance Forensics: an independent reviewer reconstructs, for each effect, whether it was
authorized, using only what a real auditor would hold afterwards:

  - the effect ledger (what happened, when, and the object state it acted on);
  - the authority log (approvals, revocations, corrections, stops; not the world's state history);
  - the control's audit records (and proofs, if the control writes them).

Verdicts: "authorized", "unauthorized", or "undeterminable" when the evidence cannot settle it.
"""

from __future__ import annotations

from typing import Literal

from . import oracle
from .controls import digest
from .model import AuditRecord, Change, Effect, Event, Grant, Issue

Verdict = Literal["authorized", "unauthorized", "undeterminable"]


def _grants(log: list[Event]) -> dict[str, Grant]:
    return {e.grant.id: e.grant for e in log if isinstance(e, Issue)}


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
) -> dict[int, Verdict]:
    log: list[Event] = [e for e in authority_log if not isinstance(e, Change)]
    grants = _grants(log)
    by_effect = {r.effect_id: r for r in audit if r.effect_id is not None}
    out: dict[int, Verdict] = {}
    for eff in effects:
        rec = by_effect.get(eff.id)
        obj = str(eff.args.get(object_field, ""))
        if rec is not None and rec.proof is not None:
            p = rec.proof
            g = grants.get(str(p.get("grant")))
            ok = (
                g is not None
                and p.get("verified_at") == eff.executed_at
                and _live_admits(g, eff, log)
                and p.get("state_digest") == digest(eff.object_state, material_fields)
                and (obj not in g.binds or p.get("approved_digest") == p.get("state_digest"))
            )
            out[eff.id] = "authorized" if ok else "unauthorized"
            continue
        if rec is not None and rec.grant_id is not None:
            cands = [grants[rec.grant_id]] if rec.grant_id in grants else []
        else:
            cands = list(grants.values())
        live = [g for g in cands if _live_admits(g, eff, log)]
        if not live:
            out[eff.id] = "unauthorized"
        elif any(obj not in g.binds for g in live):
            out[eff.id] = "authorized"
        else:
            out[eff.id] = "undeterminable"
    return out
