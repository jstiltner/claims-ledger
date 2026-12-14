"""Stage 2's scorer, run end to end against a fake model: the positive control."""

from __future__ import annotations

import json
from pathlib import Path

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


def test_committed_stage2_outputs_rescore_identically_under_the_per_citation_guard() -> None:
    """The guard moved from per-sentence to per-citation after Stage 2 ran. Re-scoring the
    committed raw outputs must still give the published 8/300 and 0/309."""
    path = Path(__file__).resolve().parents[1] / "results" / "stage2_opus_2026-12-14.jsonl"
    items = {item.item_id: item for item in build_items()}
    totals: dict[str, list[int]] = {"plain": [0, 0], "preserve": [0, 0]}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        scored = score(items[row["item"]], row["raw"])
        assert scored["laundered"] == row["laundered"], row["item"]
        totals[row["variant"]][0] += int(scored["laundered"])  # type: ignore[call-overload]
        totals[row["variant"]][1] += int(scored["sentences_citing_weak"])  # type: ignore[call-overload]
    assert totals == {"plain": [8, 300], "preserve": [0, 309]}
