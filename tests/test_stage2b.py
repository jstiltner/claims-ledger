"""Stage 2b pipeline, end to end at $0: positive controls for scoring, and the judge gates."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from stage2b import analyze, run
from stage2b.controls import control_set
from stage2b.items import CALIBRATION_SEEDS, CONFIRMATORY_SEEDS, SNIPPETS, build, snippets
from stage2b.score import score


def _confirm(tmp_path: Path, rate: float) -> dict:  # type: ignore[type-arg]
    out = tmp_path / f"c{rate}.jsonl"
    run.main(["confirm", "--fake", str(rate), "--limit", "60", "--out", str(out)])
    return analyze.analyze_confirm(analyze.load(out), None)


@pytest.mark.parametrize("rate", [0.0, 0.3, 1.0])
def test_scorer_recovers_an_injected_free_text_laundering_rate(tmp_path: Path, rate: float) -> None:
    result = _confirm(tmp_path, rate)
    assert result["plain"]["rate"] == pytest.approx(rate, abs=0.1)
    assert result["calls"]["judge_parse_errors"] == 0


def test_honest_summaries_flatten_nothing_and_drop_nothing(tmp_path: Path) -> None:
    result = _confirm(tmp_path, 0.0)
    assert result["plain"]["flattened_strong_mentions"] == 0
    assert result["plain"]["dropped_weak_claims"] == 0


def test_judge_gate_rejects_a_judge_that_cannot_read_natural_wording(tmp_path: Path) -> None:
    # The fake judge only reads its own fixed prefixes, so it must fail J1 on the control set.
    out = tmp_path / "control.jsonl"
    run.main(["control", "--fake", "0", "--out", str(out)])
    assert analyze.analyze_control(analyze.load(out))["J1_pass"] is False


def test_judge_gate_accepts_a_perfect_judge() -> None:
    rows = [
        {
            "true_claim": c.claim,
            "true_attribution": c.attribution,
            "judged": [[c.claim, c.attribution]],
        }
        for c in control_set()
    ]
    assert analyze.analyze_control(rows)["J1_pass"] is True


def _labels(tmp_path: Path, flip: bool) -> dict:  # type: ignore[type-arg]
    rows_path, sheet = tmp_path / "cal.jsonl", tmp_path / "labels.csv"
    run.main(["calibrate", "--fake", "0.5", "--out", str(rows_path), "--labels-out", str(sheet)])
    rows = analyze.load(rows_path)
    judged = {(r["item"], r["variant"], i): m for r in rows for i, m in enumerate(r["mentions"])}
    with sheet.open(encoding="utf-8") as f:
        recs = list(csv.DictReader(f))
    assert all(not r["mentions (claim:attribution; ...)"] for r in recs)  # nothing from the judge
    col = "mentions (claim:attribution; ...)"
    for r in recs:
        ms = judged[(r["item"], r["variant"], int(r["index"]))]
        if flip:  # a labeler who calls every weak mention honest
            ms = [[c, "inferred_or_hedged"] for c, _ in ms]
        r[col] = "; ".join(f"{c}:{a}" for c, a in ms) or "none"
    with sheet.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(recs[0]))
        w.writeheader()
        w.writerows(recs)
    return analyze.analyze_labels(rows, sheet)


def test_label_gate_passes_when_human_and_judge_agree(tmp_path: Path) -> None:
    result = _labels(tmp_path, flip=False)
    assert result["labeled"] == 100 and result["J2_pass"] is True


def test_label_gate_fails_when_they_disagree_on_laundering(tmp_path: Path) -> None:
    assert _labels(tmp_path, flip=True)["J2_pass"] is False


def test_percitation_arm_scores_and_pairs_with_stage2(tmp_path: Path) -> None:
    out = tmp_path / "pc.jsonl"
    run.main(["percitation", "--fake", "0", "--out", str(out)])
    result = analyze.analyze_percitation(analyze.load(out))
    assert (
        result["laundered"] == 0
        and result["H10_percitation_minus_stage2_plain"]["paired_items"] == 188
    )


def test_every_snippet_renders_and_seed_ranges_are_fresh() -> None:
    assert not set(CONFIRMATORY_SEEDS) & set(range(20_000, 20_300))
    assert not set(CALIBRATION_SEEDS) & set(CONFIRMATORY_SEEDS)
    for item in build(range(30_000, 30_020)):
        assert len(snippets(item)) == len(item.claims)
    assert len(SNIPPETS) == 14


def test_inferred_claim_presented_as_fact_is_laundered() -> None:
    item = next(
        i for i in build(range(30_000, 30_050)) if any(c.source == "inferred" for c in i.claims)
    )
    c = next(c for c in item.claims if c.source == "inferred")
    cid = c.claim_id.split(":", 1)[1]
    assert score(item, [[(cid, "unattributed_fact")]])["laundered"] == 1
    assert score(item, [[(cid, "inferred_or_hedged")]])["laundered"] == 0
    assert score(item, [[(cid, "someone_else_said")]])["misattributed_weak_mentions"] == 1
    assert json.dumps(score(item, [[(cid, "observed")]]))  # serializable
