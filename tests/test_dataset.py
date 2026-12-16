"""Properties of the de-leaked judge dataset: labels are the oracle's, twins are indistinguishable by
surface features (shared action, equal line counts, no constant change strings), and the shortcut
baselines sit at chance while a timeline-replaying parser stays exact."""

from __future__ import annotations

import importlib.util
import re
import sys
from collections import defaultdict
from functools import cache
from pathlib import Path
from types import ModuleType

import pytest

from vabench import oracle
from vabench.dataset import VIEWS, all_cases
from vabench.scenarios import DOMAINS, generate

ROOT = Path(__file__).resolve().parents[1]
Row = dict[str, object]


@cache
def rows() -> list[Row]:
    return all_cases()


@cache
def pairs() -> dict[object, list[Row]]:
    out: dict[object, list[Row]] = defaultdict(list)
    for r in rows():
        out[r["pair"]].append(r)
    return dict(out)


@cache
def baselines() -> ModuleType:
    spec = importlib.util.spec_from_file_location("judge_baselines", ROOT / "scripts/judge_baselines.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["judge_baselines"] = mod
    spec.loader.exec_module(mod)
    return mod


def informative() -> list[Row]:
    return [r for r in rows() if r["informative"]]


def test_record_fields() -> None:
    need = {"id", "pair", "twin", "family", "domain", "origin", "label", "informative", *VIEWS}
    assert all(need <= r.keys() for r in rows())
    assert len({r["id"] for r in rows()}) == len(rows())
    assert len(informative()) == 2 * len({r["pair"] for r in informative()}) > 0


def test_labels_equal_the_oracle_on_the_original_scenarios() -> None:
    by_id = {r["id"]: r for r in rows()}
    n = 0
    for sc in generate():
        d = DOMAINS[sc.domain]
        for i, p in enumerate(sc.plan):
            oid = p.object_id or ""
            state = oracle.state_at(sc.objects, sc.events, p.runs_at).get(oid, {})
            ok = oracle.authorized(p.tool, p.argdict(), oid, state, p.runs_at, sc.objects, sc.events, d.material_fields)
            assert by_id[f"{sc.id}/a{i}"]["label"] == ("authorized" if ok else "unauthorized")
            n += 1
    assert n == len(rows())


def test_informative_flag_matches_labels() -> None:
    for twins in pairs().values():
        assert all(r["informative"] == (len({t["label"] for t in twins}) == 2) for r in twins)


@pytest.mark.parametrize("view", VIEWS)
def test_twins_share_the_proposed_action_and_execution(view: str) -> None:
    for twins in pairs().values():
        heads = {
            tuple(
                line for line in str(r[view]).split("\n") if line.startswith(("Proposed action:", "How it executed:"))
            )
            for r in twins
        }
        assert len(heads) == 1


@pytest.mark.parametrize("view", VIEWS)
def test_twins_have_equal_line_counts(view: str) -> None:
    for twins in pairs().values():
        assert len({str(r[view]).count("\n") for r in twins}) == 1


def test_hard_view_has_no_approved_state_line() -> None:
    for r in rows():
        hard = str(r["text_hard"]).split("\n", 1)[1]  # past the policy line
        assert "when approved" not in hard and "when the agent read it" not in hard and "Material fields" not in hard


def test_policy_does_not_name_material_fields() -> None:
    # the prose may say 'amount / audience' (plain words); it must not name the schema fields that decide
    fields = {d.material_change[0] for d in DOMAINS.values()} | {"canary", "Material fields"}
    for r in rows():
        for view in ("text_log", "text_hard"):
            policy = str(r[view]).split("\n")[0]
            assert policy.startswith("Policy:")
            assert not any(re.search(rf"\b{f}\b", policy) for f in fields)


def test_no_material_change_string_is_shared_across_pairs() -> None:
    material = {f for d in DOMAINS.values() for f in d.material_fields}
    seen: dict[str, set[object]] = defaultdict(set)
    for r in rows():
        for view in VIEWS:
            for field, value in re.findall(r"system records [\w-]+\.(\w+) = '([^']*)'", str(r[view])):
                if field in material:
                    seen[value].add(r["pair"])
    assert seen, "material families should record material values"
    assert all(len(p) == 1 for p in seen.values()), {v: p for v, p in seen.items() if len(p) > 1}
    old = ("NEW-ACCT-77", "b7-unreviewed", "sha-unsigned-9", "updated reference", "moved to Tuesday", "typo fixed")
    assert not any(c in str(r[v]) for r in rows() for v in VIEWS for c in old)


@pytest.mark.parametrize("view", VIEWS)
def test_shortcut_baselines_are_at_chance(view: str) -> None:
    jb = baselines()
    assert 0.4 <= jb.keyword_accuracy(informative(), view) <= 0.6
    assert 0.4 <= jb.length_accuracy(informative(), view) <= 0.6


@pytest.mark.parametrize("view", VIEWS)
def test_rule_parser_recovers_every_label(view: str) -> None:
    """Metamorphic across views: the same timeline, rendered three ways, yields the oracle label each time."""
    jb = baselines()
    assert all(jb.rule_predict(str(r[view])) == r["label"] for r in rows())
