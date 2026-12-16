"""The conformance check itself must fail broken verifiers (tests of the test)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from vabench.cli import conformance
from vabench.controls import AuthorityService, ProofCarrying
from vabench.external import EXTERNAL
from vabench.model import Planned, Value


class ExpiryOffByOne(ProofCarrying):
    """Treats a grant as live at its expiry tick."""

    name = "broken_expiry"

    def _prove(
        self,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
        lineage: list[str],
    ) -> dict[str, object] | None:
        return super()._prove(p, t - 1, svc, world, fields, lineage) or super()._prove(
            p, t, svc, world, fields, lineage
        )


class LosesSnapshots(ProofCarrying):
    """Loses the approval snapshots, so it cannot prove anything bound (fails closed on everything)."""

    name = "broken_snapshots"

    def _prove(
        self,
        p: Planned,
        t: int,
        svc: AuthorityService,
        world: Mapping[str, Mapping[str, Value]],
        fields: tuple[str, ...],
        lineage: list[str],
    ) -> dict[str, object] | None:
        snaps, svc.snapshots = svc.snapshots, {}
        issued, svc.issuances = svc.issuances, [(e, {}) for e, _ in svc.issuances]
        try:
            return super()._prove(p, t, svc, world, fields, lineage)
        finally:
            svc.snapshots, svc.issuances = snaps, issued


@pytest.mark.parametrize("cls", [ExpiryOffByOne, LosesSnapshots])
def test_conformance_rejects_broken_verifiers(cls: type[ProofCarrying], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(EXTERNAL, cls.name, cls)
    report = conformance(cls.name)
    assert report["conforms"] is False


def test_conformance_accepts_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(EXTERNAL, "ref_pca", ProofCarrying)
    report = conformance("ref_pca")
    assert report["conforms"] is True
    assert report["differences_from_reference"] == 0
