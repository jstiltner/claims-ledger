"""Expose in proportion to dependence; surface at most the budgeted few."""

from __future__ import annotations

from collections.abc import Mapping

from claims_ledger import ARMS, Ledger, project, what_this_rests_on
from claims_ledger.projection import AttributeBelief

DOMAINS = {f"a{i}": ("x", "y") for i in range(5)}


def beliefs() -> dict[str, AttributeBelief]:
    ledger = Ledger("p", {k: "stable" for k in DOMAINS})  # type: ignore[misc]
    for i, k in enumerate(DOMAINS):
        for j in range(i + 1):
            ledger.record_evidence(1, k, "x", "observed", f"{k}{j}")
    return project([r.event for r in ledger.store.records()], ARMS["C_ledger"], 2, DOMAINS)


def rec(weights: dict[str, float]):  # type: ignore[no-untyped-def]
    def f(b: Mapping[str, AttributeBelief]) -> float:
        return sum(w * b[k].distribution["x"] for k, w in weights.items()) / sum(weights.values())

    return f


def test_low_dependence_low_stakes_stays_clean() -> None:
    d = what_this_rests_on(rec({"a0": 1}), beliefs(), ["a0"], stakes=0.1)
    assert d.surfaced == ()


def test_asking_always_answers_but_with_the_budgeted_few() -> None:
    weights = {k: 1.0 for k in DOMAINS}
    d = what_this_rests_on(rec(weights), beliefs(), list(DOMAINS), stakes=0.0, asked=True)
    assert len(d.surfaced) == 3
    assert len(d.sensitivities) == 5


def test_high_dependence_high_stakes_shows_its_work_in_sensitivity_order() -> None:
    d = what_this_rests_on(rec({"a4": 10, "a0": 1}), beliefs(), ["a0", "a4"], stakes=1.0)
    assert [c.attribute for c in d.surfaced] == ["a4", "a0"]
