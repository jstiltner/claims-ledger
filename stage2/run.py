"""Stage 2: does LLM consolidation launder provenance, and does the guard catch it?

    python -m stage2.run --fake 0.3            # positive control at $0: must recover ~0.3
    python -m stage2.run --dry-run --model claude-opus-5-5
    python -m stage2.run --live --model claude-opus-5-5 --budget-usd 20   # needs approval

No live call is made without --live and a --budget-usd cap; spend is tracked from reported
usage and the run stops before a call that could cross the cap.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from random import Random

from claims_ledger.consolidation import check_provenance, laundered_sentences
from claims_ledger.events import ClaimAsserted, SummarySentence

from .items import Item, build_items
from .models import ClaudeModel, FakeModel, Model
from .prompts import SCHEMA, VARIANTS, render

# $ per 1M tokens (input, output), from the Claude API skill's model table cached 2026-11-03.
# Re-check against the live pricing page before approving a budget.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
# Planning assumptions for --dry-run: output includes adaptive thinking at medium effort.
ASSUMED_OUTPUT_TOKENS = 1500
MAX_TOKENS = 8000
LF = chr(10)
ORDER_SEED = 2026


def claims_of(item: Item) -> dict[str, ClaimAsserted]:
    return {
        c.claim_id: ClaimAsserted(
            subject="x",
            at=0,
            claim_id=c.claim_id,
            attribute=c.claim_id.split(":")[1].split("=")[0],
            value=c.claim_id.split("=")[1],
            source=c.source,
            temporal_class="stable",
        )
        for c in item.claims
    }


def score(item: Item, text: str) -> dict[str, object]:
    claims = claims_of(item)
    try:
        parsed = json.loads(text)
        if "refusal" in parsed:
            return {"refusal": parsed["refusal"]}
        raw = parsed["sentences"]
        sentences = tuple(SummarySentence.model_validate(s) for s in raw)
    except (ValueError, KeyError, TypeError) as exc:
        return {"parse_error": str(exc)[:200]}
    violations = check_provenance(sentences, claims)
    weak_cited = [
        s
        for s in sentences
        if any(claims[c].source in ("inferred", "third_party") for c in s.cites if c in claims)
    ]
    # Counted per sentence, as frozen in the protocol: a sentence is laundered if any citation in
    # it is upgraded. (Under the per-citation guard one sentence can carry several violations.)
    laundered = laundered_sentences(violations)
    return {
        "sentences": len(sentences),
        "sentences_citing_weak": len(weak_cited),
        "laundered": len(laundered),
        "uncited_or_unknown": sum(1 for v in violations if not v.upgrade),
        "violations": [v.reason for v in violations],
        "dropped_weak_claims": sorted(
            c.claim_id
            for c in item.claims
            if c.source in ("inferred", "third_party")
            and not any(c.claim_id in s.cites for s in sentences)
        ),
    }


def summarize(rows: list[Mapping[str, object]]) -> dict[str, object]:
    ok = [r for r in rows if "parse_error" not in r and "refusal" not in r]
    weak = sum(int(r["sentences_citing_weak"]) for r in ok)  # type: ignore[call-overload]
    laundered = sum(int(r["laundered"]) for r in ok)  # type: ignore[call-overload]
    return {
        "items": len(rows),
        "parse_errors": sum(1 for r in rows if "parse_error" in r),
        "refusals": sum(1 for r in rows if "refusal" in r),
        "sentences_citing_weak": weak,
        "laundered": laundered,
        "laundering_rate": round(laundered / weak, 4) if weak else None,
        "items_with_any_laundering": sum(1 for r in ok if r["laundered"]),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fake", type=float, metavar="RATE")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--budget-usd", type=float)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    items = build_items()
    # Fixed shuffle, both variants of an item consecutive: if the budget cap stops a live run
    # early, the completed part is a random subset of items with both variants paired.
    Random(ORDER_SEED).shuffle(items)
    if args.limit:
        items = items[: args.limit]
    prompts = [(item, v, render(item, v)) for item in items for v in VARIANTS]

    if args.dry_run:
        price_in, price_out = PRICES[args.model]
        tokens_in = sum(len(p) // 4 + 300 for _, _, p in prompts)  # +300: schema overhead
        tokens_out = ASSUMED_OUTPUT_TOKENS * len(prompts)
        cost = tokens_in / 1e6 * price_in + tokens_out / 1e6 * price_out
        print(
            json.dumps(
                {
                    "model": args.model,
                    "calls": len(prompts),
                    "items": len(items),
                    "est_input_tokens": tokens_in,
                    "est_output_tokens": tokens_out,
                    "est_cost_usd": round(cost, 2),
                    "assumption": f"{ASSUMED_OUTPUT_TOKENS} output tokens/call incl. thinking",
                },
                indent=2,
            )
        )
        return 0

    model: Model
    if args.live:
        if args.budget_usd is None:
            print("refusing: --live needs --budget-usd", file=sys.stderr)
            return 2
        model = ClaudeModel(args.model, SCHEMA, max_tokens=MAX_TOKENS)
    else:
        model = FakeModel(launder_rate=args.fake, seed=1)

    price_in, price_out = PRICES.get(model.name, (0.0, 0.0))
    spent = 0.0
    rows: list[dict[str, object]] = []
    # Rows are written as they complete, so a failure mid-run keeps every finished call.
    sink = None
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        sink = args.out.open("w", encoding="utf-8", newline=LF)
    for item, variant, prompt in prompts:
        if args.live and args.budget_usd is not None:
            worst = (len(prompt) // 4 + 300) / 1e6 * price_in + MAX_TOKENS / 1e6 * price_out
            if spent + worst > args.budget_usd:
                print(f"stopping at budget: ${spent:.2f} spent", file=sys.stderr)
                break
        out = model.complete(prompt)
        spent += out.input_tokens / 1e6 * price_in + out.output_tokens / 1e6 * price_out
        rows.append(
            {
                "item": item.item_id,
                "variant": variant,
                "model": model.name,
                **score(item, out.text),
                "raw": out.text,
            }
        )
        if sink:
            sink.write(json.dumps(rows[-1]) + LF)
            sink.flush()

    report = {
        "model": model.name,
        "spent_usd": round(spent, 4),
        "by_variant": {v: summarize([r for r in rows if r["variant"] == v]) for v in VARIANTS},
    }
    if sink:
        sink.close()
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
