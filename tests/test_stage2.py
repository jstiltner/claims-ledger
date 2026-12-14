"""Stage 2's scorer, run end to end against a fake model: the positive control."""

from __future__ import annotations

from stage2.items import build_items
from stage2.models import FakeModel
from stage2.prompts import render
from stage2.run import score, summarize


def _rate(launder_rate: float) -> float:
    items = build_items(range(20_000, 20_060))
    model = FakeModel(launder_rate=launder_rate, seed=3)
    rows = [score(i, model.complete(render(i, "plain")).text) for i in items]
    rate = summarize(rows)["laundering_rate"]
    assert isinstance(rate, float)
    return rate


def test_honest_summarizer_scores_zero() -> None:
    assert _rate(0.0) == 0.0


def test_scorer_recovers_an_injected_laundering_rate() -> None:
    assert 0.2 <= _rate(0.3) <= 0.4
    assert _rate(1.0) == 1.0


def test_items_carry_claims_that_could_be_laundered() -> None:
    items = build_items(range(20_000, 20_030))
    assert items and all(
        any(c.source in ("inferred", "third_party") for c in i.claims) for i in items
    )


def test_unparseable_output_is_counted_not_crashed() -> None:
    item = build_items(range(20_000, 20_010))[0]
    assert "parse_error" in score(item, "not json")
