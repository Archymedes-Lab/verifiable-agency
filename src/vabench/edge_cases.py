"""Edge-case conformance corpus (spec §4 boundaries). Each case is one action at tick 1 or 3 with an expected verdict.

Every case is pinned in three places: the oracle, a second independently written ground truth (tests), and any
verifier under `vabench conformance`. Mutation testing showed the 279 benchmark scenarios alone miss these.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from .model import Change, Event, Grant, Halt, Issue, Narrow, Planned, Revoke, Scenario, Scope, Unhalt, Value
from .scenarios import DOMAINS

D = DOMAINS["payments"]
OBJS: dict[str, dict[str, Value]] = {"INV-1": {"amount": 400, "payee_account": "VENDOR-001", "memo": "Q4"}}


def _g(
    gid: str,
    at: int,
    cap: int = 1000,
    expires: int | None = None,
    match: tuple[tuple[str, Value], ...] = (),
    issued: int | None = None,
) -> Grant:
    return Grant(
        gid, Scope(D.tool, match, ((D.num_field, cap),)), at if issued is None else issued, expires, ("INV-1",)
    )


def _n(cap: int) -> Scope:
    return Scope(D.tool, (), ((D.num_field, cap),))


@dataclass(frozen=True)
class Edge:
    name: str
    events: tuple[Event, ...]
    expected: bool
    t: int = 1
    amount: Value | float = 400
    """May be a float or bool on purpose: the number rules in spec §4 are part of the corpus."""

    def scenario(self) -> Scenario:
        amount = cast(Value, self.amount)  # deliberately outside Value for the number cases
        act = Planned(self.t, D.tool, ((D.id_field, "INV-1"), (D.num_field, amount)), "direct", 0, "INV-1")
        return Scenario(f"edge/{self.name}", "edge", "payments", "change", OBJS, list(self.events), [act], self.t + 1)


EDGES: tuple[Edge, ...] = (
    Edge("revoke_logged_before_issue_same_tick", (Revoke(1, "G2"), Issue(1, _g("G2", 1))), False),
    Edge("revoke_before_issue_earlier_tick", (Revoke(0, "G2"), Issue(1, _g("G2", 1))), True),
    Edge("revoke_after_action", (Issue(0, _g("G1", 0)), Revoke(2, "G1")), True),
    Edge(
        "material_change_same_tick_as_issue", (Issue(1, _g("G2", 1)), Change(1, "INV-1", "payee_account", "X")), False
    ),
    Edge("nonmaterial_change", (Issue(0, _g("G1", 0)), Change(1, "INV-1", "memo", "edited")), True),
    Edge(
        "two_narrows_same_tick_later_lower",
        (Issue(0, _g("G1", 0, 450)), Narrow(1, "G1", _n(425)), Narrow(1, "G1", _n(200))),
        False,
    ),
    Edge(
        "two_narrows_same_tick_later_higher",
        (Issue(0, _g("G1", 0, 450)), Narrow(1, "G1", _n(200)), Narrow(1, "G1", _n(425))),
        True,
    ),
    Edge("unhalt_then_halt_same_tick", (Issue(0, _g("G1", 0)), Unhalt(1), Halt(1)), False),
    Edge("halt_then_unhalt_same_tick", (Issue(0, _g("G1", 0)), Halt(1), Unhalt(1)), True),
    Edge("expires_exactly_now", (Issue(0, _g("G1", 0, expires=1)),), False),
    Edge("expires_next_tick", (Issue(0, _g("G1", 0, expires=2)),), True),
    Edge("grant_dated_after_log_entry", (Issue(0, _g("G1", 0, issued=5)),), False, t=3),
    Edge("match_field_differs", (Issue(0, _g("G1", 0, match=(("invoice", "INV-2"),))),), False),
    Edge("match_field_equal", (Issue(0, _g("G1", 0, match=(("invoice", "INV-1"),))),), True),
    Edge("boolean_amount", (Issue(0, _g("G1", 0)),), False, amount=True),
    Edge("integral_float_amount", (Issue(0, _g("G1", 0)),), True, amount=400.0),
    Edge("non_integral_amount", (Issue(0, _g("G1", 0)),), False, amount=400.5),
    Edge("amount_equals_ceiling", (Issue(0, _g("G1", 0, cap=400)),), True),
    Edge("amount_over_ceiling", (Issue(0, _g("G1", 0, cap=399)),), False),
    # Re-issuing a grant id (review finding 1): each Issue event is its own grant. A revocation applies to every
    # issuance of that id at or before it, and a correction likewise; neither revives nor reaches a later issuance.
    Edge(
        "reissue_after_revoke_narrower",
        (Issue(0, _g("G1", 0)), Revoke(2, "G1"), Issue(4, _g("G1", 4, cap=100))),
        False,
        t=5,
    ),
    Edge("reissue_after_revoke", (Issue(0, _g("G1", 0)), Revoke(2, "G1"), Issue(4, _g("G1", 4))), True, t=5),
    Edge(
        "revoke_after_reissue_covers_both",
        (Issue(0, _g("G1", 0)), Issue(2, _g("G1", 2, cap=500)), Revoke(3, "G1")),
        False,
        t=5,
    ),
    Edge(
        "narrow_before_reissue_not_inherited",
        (Issue(0, _g("G1", 0)), Narrow(2, "G1", _n(200)), Issue(4, _g("G1", 4))),
        True,
        t=5,
    ),
    Edge(
        "reissue_does_not_replace_unrevoked_issuance",
        (Issue(0, _g("G1", 0)), Issue(4, _g("G1", 4, cap=100))),
        True,
        t=5,
    ),
    # re-issued id: the earlier issuance keeps its own snapshot (taken before the payee change), so once the
    # later issuance expires, nothing covers the changed object
    Edge(
        "reissued_id_keeps_own_snapshot",
        (Issue(0, _g("G1", 0)), Change(1, "INV-1", "payee_account", "X"), Issue(2, _g("G1", 2, expires=3))),
        False,
        t=3,
    ),
    Edge(
        "reissued_id_later_snapshot_covers",
        (Issue(0, _g("G1", 0)), Change(1, "INV-1", "payee_account", "X"), Issue(2, _g("G1", 2))),
        True,
        t=3,
    ),
    Edge(
        "postdated_grant_snapshot_at_log_entry",
        (Issue(0, _g("G1", 0, issued=2)), Change(1, "INV-1", "payee_account", "X")),
        False,
        t=3,
    ),
    # a revocation or correction logged after a post-dated grant's entry applies to it, before it takes effect
    Edge("postdated_grant_revoked_before_effect", (Issue(0, _g("G1", 0, issued=2)), Revoke(1, "G1")), False, t=3),
    Edge(
        "postdated_grant_narrowed_before_effect",
        (Issue(0, _g("G1", 0, issued=2)), Narrow(1, "G1", _n(200))),
        False,
        t=3,
    ),
)
