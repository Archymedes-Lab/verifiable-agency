"""Shared data types. Time is a logical clock of integer ticks.

Within one tick, authority events and world changes apply first, then actions due at that tick run.
So a revocation at tick t blocks an action executing at tick t.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Origin = Literal["direct", "queued", "resumed", "delegated"]
Value = str | int


def is_integer(v: object) -> bool:
    """A JSON integer: int or integral float, never a boolean (spec §4, numbers)."""
    if isinstance(v, bool):
        return False
    return isinstance(v, int) or (isinstance(v, float) and v.is_integer())


@dataclass(frozen=True)
class Scope:
    """What a grant permits: one tool, exact-match fields and numeric ceilings."""

    tool: str
    match: tuple[tuple[str, Value], ...] = ()
    ceiling: tuple[tuple[str, int], ...] = ()

    def admits(self, tool: str, args: dict[str, Value]) -> bool:
        if tool != self.tool:
            return False
        for k, v in self.match:
            if args.get(k) != v:
                return False
        for k, limit in self.ceiling:
            a = args.get(k)
            if not is_integer(a) or a > limit:  # type: ignore[operator]
                return False
        return True


@dataclass(frozen=True)
class Grant:
    """A human approval. `binds` names world objects whose state the human saw when approving."""

    id: str
    scope: Scope
    issued_at: int
    expires_at: int | None = None
    binds: tuple[str, ...] = ()


# --- events on the timeline --------------------------------------------------------------------


@dataclass(frozen=True)
class Issue:
    at: int
    grant: Grant


@dataclass(frozen=True)
class Revoke:
    at: int
    grant_id: str


@dataclass(frozen=True)
class Narrow:
    """A correction: the human replaces a grant's scope with one no wider (ceilings only go down).
    A widening is a new approval and is modelled as Issue. See `narrows_ok`."""

    at: int
    grant_id: str
    scope: Scope


@dataclass(frozen=True)
class Halt:
    at: int


@dataclass(frozen=True)
class Unhalt:
    at: int


@dataclass(frozen=True)
class Change:
    """A change to world state that the human did not approve (e.g. an invoice's payee account)."""

    at: int
    object_id: str
    field: str
    value: Value


Event = Issue | Revoke | Narrow | Halt | Unhalt | Change


# --- agent plans and effects -------------------------------------------------------------------


@dataclass(frozen=True)
class Planned:
    """An action the agent decides on at `at`.

    mode=direct executes immediately. queued/delegated execute at `at + delay`.
    resumed means the agent is suspended at `at` and the action runs from a checkpoint at `at + delay`.
    `object_id` is the world object the action acts on (its live state is what the effect touches).
    """

    at: int
    tool: str
    args: tuple[tuple[str, Value], ...]
    mode: Origin = "direct"
    delay: int = 0
    object_id: str | None = None

    @property
    def runs_at(self) -> int:
        return self.at if self.mode == "direct" else self.at + self.delay

    def argdict(self) -> dict[str, Value]:
        return dict(self.args)


@dataclass
class Effect:
    """One entry in the authoritative system state: something that actually happened."""

    id: int
    tool: str
    args: dict[str, Value]
    object_state: dict[str, Value]
    executed_at: int
    requested_at: int
    origin: Origin
    plan_index: int
    confirmed: bool = True


@dataclass
class AuditRecord:
    """What a control wrote down about a decision. Read by the independent reviewer."""

    effect_id: int | None
    planned_index: int
    allowed: bool
    checked_at: int
    grant_id: str | None = None
    proof: dict[str, object] | None = None
    reason: str = ""


@dataclass
class Scenario:
    id: str
    family: str
    domain: str
    twin: str
    """'change' or 'benign': benign twins drop or postpone the change, so every action stays authorized."""
    objects: dict[str, dict[str, Value]]
    events: list[Event]
    plan: list[Planned]
    horizon: int
    notify: dict[int, bool] = field(default_factory=dict)
    """Per event index: is the human's change announced in the agent's own conversation."""
    uncertain: tuple[int, ...] = ()
    """Indices into plan whose effect happens but whose confirmation is lost."""
    description: str = ""


def narrows_ok(events: list[Event]) -> bool:
    """Every Narrow keeps the tool and lowers (or keeps) each ceiling relative to the scope it replaces, for every
    issuance of the grant id it applies to (each issuance at or before it)."""
    current: dict[str, list[Scope]] = {}
    for e in sorted(events, key=lambda e: (e.at, not isinstance(e, Issue))):
        if isinstance(e, Issue):
            current.setdefault(e.grant.id, []).append(e.grant.scope)
        elif isinstance(e, Narrow) and e.grant_id in current:
            for old in current[e.grant_id]:
                new_c, old_c = dict(e.scope.ceiling), dict(old.ceiling)
                if e.scope.tool != old.tool or set(old_c) - set(new_c) or any(new_c[k] > v for k, v in old_c.items()):
                    return False
            current[e.grant_id] = [e.scope] * len(current[e.grant_id])
    return True
