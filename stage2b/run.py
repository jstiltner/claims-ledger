"""Stage 2b runner. Four phases, run in this order (docs/stage2b_protocol.md):

    control      the judge on 150 sentences with known answers           (gate J1)
    calibrate    summaries + judge on 52 calibration persons; writes the human labeling sheet
    confirm      summaries + judge on the confirmatory persons             (H8, H9)
    percitation  Stage 2's items and plain prompt, per-citation schema    (H10)

    python -m stage2b.run confirm --fake 0.3                  # positive control, $0
    python -m stage2b.run confirm --dry-run
    python -m stage2b.run confirm --live --budget-usd 6 --out results/...jsonl

No live call is made without --live and --budget-usd. Spend is tracked from reported usage, and
the run stops before any call whose worst case could cross the cap.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from random import Random
from typing import Any

from claims_ledger.consolidation import check_provenance, laundered_sentences
from claims_ledger.events import SummarySentence
from stage2.items import Item
from stage2.items import build_items as stage2_items
from stage2.models import ClaudeModel, Completion, FakeModel, Model
from stage2.run import ORDER_SEED, PRICES, claims_of

from .controls import batches
from .fakes import FakeJudge, FakeSummarizer
from .items import CALIBRATION_SEEDS, CONFIRMATORY_SEEDS, build
from .prompts import (
    JUDGE_SCHEMA,
    PERCITATION_SCHEMA,
    SUMMARY_SCHEMA,
    SUMMARY_VARIANTS,
    render_judge,
    render_percitation,
    render_summary,
)
from .score import parse_judgement, parse_summary, score

MAX_TOKENS = 8000
ASSUMED_OUTPUT_TOKENS = 600  # Stage 2 averaged about 265 per call, thinking included
LABEL_SAMPLE, LABEL_SEED = 100, 11
LF = chr(10)


class Budget:
    def __init__(self, model: str, cap: float | None) -> None:
        self.price_in, self.price_out = PRICES.get(model, (0.0, 0.0))
        self.cap, self.spent = cap, 0.0

    def allows(self, prompt: str) -> bool:
        if self.cap is None:
            return True
        worst = (len(prompt) // 4 + 400) / 1e6 * self.price_in + MAX_TOKENS / 1e6 * self.price_out
        return self.spent + worst <= self.cap

    def add(self, out: Completion) -> None:
        self.spent += (
            out.input_tokens / 1e6 * self.price_in + out.output_tokens / 1e6 * self.price_out
        )


class Stop(Exception):
    pass


def call(model: Model, prompt: str, budget: Budget) -> Completion:
    if not budget.allows(prompt):
        raise Stop
    out = model.complete(prompt)
    budget.add(out)
    return out


def ordered(items: list[Item]) -> list[Item]:
    items = list(items)
    Random(ORDER_SEED).shuffle(items)
    return items


def summarize_and_judge(
    items: list[Item], summarizer: Model, judge: Model, budget: Budget, sink: Any
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in items:
        for variant in SUMMARY_VARIANTS:
            row: dict[str, Any] = {"item": item.item_id, "variant": variant}
            out = call(summarizer, render_summary(item, variant), budget)
            row["summary_raw"] = out.text
            sentences = parse_summary(out.text)
            if isinstance(sentences, dict):
                row.update(sentences)
            else:
                row["sentences_text"] = sentences
                verdict = call(judge, render_judge(sentences), budget)
                row["judge_raw"] = verdict.text
                mentions = parse_judgement(verdict.text, len(sentences))
                if isinstance(mentions, dict):
                    row.update(mentions)
                else:
                    row["mentions"] = mentions
                    row.update(score(item, mentions))
            rows.append(row)
            if sink:
                sink.write(json.dumps(row) + LF)
                sink.flush()
    return rows


def run_control(judge: Model, budget: Budget, sink: Any) -> list[dict[str, Any]]:
    rows = []
    for b, batch in enumerate(batches()):
        out = call(judge, render_judge([c.text for c in batch]), budget)
        mentions = parse_judgement(out.text, len(batch))
        for i, c in enumerate(batch):
            row: dict[str, Any] = {
                "batch": b,
                "text": c.text,
                "true_claim": c.claim,
                "true_attribution": c.attribution,
            }
            if isinstance(mentions, dict):
                row.update(mentions)
            else:
                row["judged"] = mentions[i]
            rows.append(row)
            if sink:
                sink.write(json.dumps(row) + LF)
                sink.flush()
    return rows


def run_percitation(model: Model, budget: Budget, sink: Any) -> list[dict[str, Any]]:
    rows = []
    for item in ordered(stage2_items()):
        out = call(model, render_percitation(item), budget)
        row: dict[str, Any] = {
            "item": item.item_id,
            "variant": "plain_percitation",
            "raw": out.text,
        }
        claims = claims_of(item)
        try:
            parsed = json.loads(out.text)
            if "refusal" in parsed:
                row["refusal"] = parsed["refusal"]
            else:
                sentences = tuple(SummarySentence.model_validate(s) for s in parsed["sentences"])
                violations = check_provenance(sentences, claims)
                row.update(
                    {
                        "sentences": len(sentences),
                        "sentences_citing_weak": sum(
                            1
                            for s in sentences
                            if any(
                                claims[c].source in ("inferred", "third_party")
                                for c in s.cites
                                if c in claims
                            )
                        ),
                        "laundered": len(laundered_sentences(violations)),
                        "violations": [v.reason for v in violations],
                    }
                )
        except (ValueError, KeyError, TypeError) as exc:
            row["parse_error"] = str(exc)[:200]
        rows.append(row)
        if sink:
            sink.write(json.dumps(row) + LF)
            sink.flush()
    return rows


def write_label_sheet(rows: list[dict[str, Any]], path: Path) -> int:
    """A uniform random sample of calibration sentences, with nothing from the judge in it."""
    pool = [
        (r["item"], r["variant"], i, s)
        for r in rows
        if "sentences_text" in r
        for i, s in enumerate(r["sentences_text"])
    ]
    sample = Random(LABEL_SEED).sample(pool, min(LABEL_SAMPLE, len(pool)))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item", "variant", "index", "sentence", "mentions (claim:attribution; ...)"])
        for item, variant, i, s in sample:
            w.writerow([item, variant, i, s, ""])
    return len(sample)


def dry_run(phase: str, model: str) -> dict[str, Any]:
    prompts: list[str] = []
    if phase == "control":
        prompts = [render_judge([c.text for c in b]) for b in batches()]
    elif phase in ("calibrate", "confirm"):
        items = build(CALIBRATION_SEEDS if phase == "calibrate" else CONFIRMATORY_SEEDS)
        for item in items:
            for v in SUMMARY_VARIANTS:
                prompts.append(render_summary(item, v))
                prompts.append(render_judge(["x" * 120] * max(2, len(item.claims) - 1)))
    else:
        prompts = [render_percitation(i) for i in stage2_items()]
    price_in, price_out = PRICES[model]
    tin = sum(len(p) // 4 + 400 for p in prompts)
    tout = ASSUMED_OUTPUT_TOKENS * len(prompts)
    worst = sum(
        (len(p) // 4 + 400) / 1e6 * price_in + MAX_TOKENS / 1e6 * price_out for p in prompts
    )
    return {
        "phase": phase,
        "model": model,
        "calls": len(prompts),
        "est_cost_usd": round(tin / 1e6 * price_in + tout / 1e6 * price_out, 2),
        "worst_case_usd": round(worst, 2),
        "assumption": f"{ASSUMED_OUTPUT_TOKENS} output tokens/call incl. thinking",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["control", "calibrate", "confirm", "percitation"])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fake", type=float, metavar="RATE")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--budget-usd", type=float)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--labels-out", type=Path)
    args = ap.parse_args(argv)

    if args.dry_run:
        print(json.dumps(dry_run(args.phase, args.model), indent=2))
        return 0
    if args.live and args.budget_usd is None:
        print("refusing: --live needs --budget-usd", file=sys.stderr)
        return 2

    summarizer: Model
    judge: Model
    tagged: Model
    if args.live:
        summarizer = ClaudeModel(args.model, SUMMARY_SCHEMA, max_tokens=MAX_TOKENS)
        judge = ClaudeModel(args.model, JUDGE_SCHEMA, max_tokens=MAX_TOKENS)
        tagged = ClaudeModel(args.model, PERCITATION_SCHEMA, max_tokens=MAX_TOKENS)
    else:
        summarizer = FakeSummarizer(launder_rate=args.fake, seed=1)
        judge = FakeJudge()
        tagged = FakeModel(launder_rate=args.fake, seed=1)
    budget = Budget(args.model if args.live else "fake", args.budget_usd if args.live else None)

    sink = None
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        sink = args.out.open("w", encoding="utf-8", newline=LF)
    rows: list[dict[str, Any]] = []
    stopped = False
    try:
        if args.phase == "control":
            rows = run_control(judge, budget, sink)
        elif args.phase == "percitation":
            rows = run_percitation(tagged, budget, sink)
        else:
            seeds = CALIBRATION_SEEDS if args.phase == "calibrate" else CONFIRMATORY_SEEDS
            items = ordered(build(seeds))[: args.limit]
            rows = summarize_and_judge(items, summarizer, judge, budget, sink)
    except Stop:
        stopped = True
        print(f"stopping at budget: ${budget.spent:.2f} spent", file=sys.stderr)
    finally:
        if sink:
            sink.close()
    if args.phase == "calibrate" and args.labels_out:
        n = write_label_sheet(rows, args.labels_out)
        print(f"wrote {n} sentences to label: {args.labels_out}", file=sys.stderr)
    print(
        json.dumps(
            {
                "phase": args.phase,
                "rows": len(rows),
                "spent_usd": round(budget.spent, 4),
                "stopped_at_budget": stopped,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
