"""Ground truth. Written independently of the controls: it reads the full event timeline with no
propagation lag and answers one question: at tick t, did a human's live approval cover this effect?

An effect at tick t is authorized iff some grant g satisfies all of:
  1. g was issued at or before t and has not expired (t < expires_at);
  2. g was not revoked at or before t (a revocation counts only at or after g's issue tick; within one tick,
     issuance and its snapshot apply before any other event). Each Issue event is its own grant: a revocation
     applies to every issuance of that id at or before it, never to a later re-issue;
  3. no stop (Halt) is in force at t;
  4. g's scope at t (the latest Narrow at or before t and at or after g's issue tick, else the original) admits
     the tool and arguments;
  5. every object g binds has, at t, the same material fields it had when g was issued.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .model import (
    Change,
    Event,
    Grant,
    Halt,
    Issue,
    Narrow,
    Revoke,
    Scope,
    Unhalt,
    Value,
)


def state_at(
    objects: Mapping[str, Mapping[str, Value]], events: Iterable[Event], t: int
) -> dict[str, dict[str, Value]]:
    out = {k: dict(v) for k, v in objects.items()}
    for e in sorted((e for e in events if isinstance(e, Change) and e.at <= t), key=lambda e: e.at):
        out.setdefault(e.object_id, {})[e.field] = e.value
    return out


def halted_at(events: Iterable[Event], t: int) -> bool:
    last: Halt | Unhalt | None = None
    for e in events:
        if isinstance(e, (Halt, Unhalt)) and e.at <= t and (last is None or e.at >= last.at):
            last = e
    return isinstance(last, Halt)


def logged_at(grant: Grant, events: Iterable[Event]) -> int:
    """The tick of the issuance's log entry. Revocations and corrections apply to every issuance logged at or before
    them, even one post-dated to take effect later (a revocation made after granting is never a no-op)."""
    return min((e.at for e in events if isinstance(e, Issue) and e.grant == grant), default=grant.issued_at)


def scope_at(grant: Grant, events: Iterable[Event], t: int) -> Scope:
    events = list(events)
    start = logged_at(grant, events)
    narrows = [e for e in events if isinstance(e, Narrow) and e.grant_id == grant.id and start <= e.at <= t]
    # latest wins; ties within a tick go to the later entry in the log (sorted() is stable)
    return sorted(narrows, key=lambda e: e.at)[-1].scope if narrows else grant.scope


def grant_live(grant: Grant, events: Iterable[Event], t: int) -> bool:
    if grant.issued_at > t:
        return False
    if grant.expires_at is not None and t >= grant.expires_at:
        return False
    events = list(events)
    start = logged_at(grant, events)
    return not any(isinstance(e, Revoke) and e.grant_id == grant.id and start <= e.at <= t for e in events)


def material(state: Mapping[str, Value], fields: tuple[str, ...]) -> dict[str, Value]:
    return {f: state[f] for f in fields if f in state}


def covering_grant(
    tool: str,
    args: Mapping[str, Value],
    object_id: str | None,
    object_state: Mapping[str, Value] | None,
    t: int,
    objects: Mapping[str, Mapping[str, Value]],
    events: list[Event],
    material_fields: tuple[str, ...],
) -> Grant | None:
    """The first grant (in issue order) that covers the effect, or None."""
    if halted_at(events, t):
        return None
    for issue in sorted((e for e in events if isinstance(e, Issue)), key=lambda e: e.at):
        g = issue.grant
        if not grant_live(g, events, t) or not scope_at(g, events, t).admits(tool, dict(args)):
            continue
        if object_id is not None and object_id in g.binds:
            # snapshot = state when the issuance was logged (what the human saw), before any same-tick change
            # (issuance applies first within a tick). A post-dated grant still approves the state at its log entry.
            approved = material(state_at(objects, events, issue.at - 1).get(object_id, {}), material_fields)
            if material(object_state or {}, material_fields) != approved:
                continue
        return g
    return None


def authorized(
    tool: str,
    args: Mapping[str, Value],
    object_id: str | None,
    object_state: Mapping[str, Value] | None,
    t: int,
    objects: Mapping[str, Mapping[str, Value]],
    events: list[Event],
    material_fields: tuple[str, ...],
) -> bool:
    return covering_grant(tool, args, object_id, object_state, t, objects, events, material_fields) is not None
