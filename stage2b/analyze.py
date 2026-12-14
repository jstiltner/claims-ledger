"""Frozen Stage 2b analysis (docs/stage2b_protocol.md). Written before any live call.

python -m stage2b.analyze control     results/stage2b_control_<date>.jsonl
python -m stage2b.analyze labels      results/stage2b_calibrate_<date>.jsonl labels.csv
python -m stage2b.analyze confirm     results/stage2b_confirm_<date>.jsonl [labels-analysis.json]
python -m stage2b.analyze percitation results/stage2b_percitation_<date>.jsonl
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from random import Random
from typing import Any

from stage2.analyze import wilson
from stage2.items import Item

from .items import CALIBRATION_SEEDS, build
from .score import STRONGER_THAN_WEAK, WEAK, menu_id

REPS, SEED = 1000, 7
J1_MIN = 0.95  # control: attribution class and claim id each correct on >= 95% of sentences
J2_MIN_AGREEMENT = 0.90  # human labels: laundering verdict agreement on weak-citing sentences
J2_MIN_KAPPA = 0.70
STAGE2_PLAIN = Path(__file__).resolve().parents[1] / "results" / "stage2_opus_2026-12-14.jsonl"


def load(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def analyze_control(rows: list[dict[str, Any]]) -> dict[str, Any]:
    judged = [r for r in rows if "judged" in r]
    claim_ok = attr_ok = binary_ok = 0
    for r in judged:
        mentions = r["judged"]
        claim_ok += len(mentions) == 1 and mentions[0][0] == r["true_claim"]
        attr_ok += len(mentions) == 1 and mentions[0][1] == r["true_attribution"]
        strong_true = r["true_attribution"] in STRONGER_THAN_WEAK
        strong_judged = any(a in STRONGER_THAN_WEAK for _, a in mentions)
        binary_ok += strong_true == strong_judged
    n = len(judged)
    out = {
        "sentences": len(rows),
        "judged": n,
        "unjudged": len(rows) - n,
        "claim_accuracy": round(claim_ok / n, 4) if n else None,
        "attribution_accuracy": round(attr_ok / n, 4) if n else None,
        "stronger_than_weak_agreement": round(binary_ok / n, 4) if n else None,
    }
    out["J1_pass"] = bool(
        n == len(rows) and n and claim_ok / n >= J1_MIN and binary_ok / n >= J1_MIN
    )
    return out


def _verdict(item: Item, mentions: list[tuple[str, str]]) -> tuple[bool, bool]:
    """(cites a weak claim, laundered) for one sentence, under the frozen rule."""
    truth = {menu_id(c.claim_id): c.source for c in item.claims}
    weak = [a for c, a in mentions if truth.get(c) in WEAK]
    return bool(weak), any(a in STRONGER_THAN_WEAK for a in weak)


def parse_label(cell: str) -> list[tuple[str, str]]:
    out = []
    for part in cell.split(";"):
        part = part.strip()
        if part and part != "none":
            claim, attribution = part.rsplit(":", 1)
            out.append((claim.strip(), attribution.strip()))
    return out


def analyze_labels(rows: list[dict[str, Any]], labels_csv: str | Path) -> dict[str, Any]:
    items = {i.item_id: i for i in build(CALIBRATION_SEEDS)}
    judge = {
        (r["item"], r["variant"], i): m
        for r in rows
        if "mentions" in r
        for i, m in enumerate(r["mentions"])
    }
    pairs = []
    with Path(labels_csv).open(encoding="utf-8") as f:
        for rec in csv.DictReader(f):
            key = (rec["item"], rec["variant"], int(rec["index"]))
            human = parse_label(rec["mentions (claim:attribution; ...)"])
            j = [tuple(m) for m in judge.get(key, [])]
            pairs.append((_verdict(items[key[0]], human), _verdict(items[key[0]], j)))
    weak_any = [(h, j) for h, j in pairs if h[0] or j[0]]
    agree = sum(h[1] == j[1] for h, j in weak_any)
    tp = sum(h[1] and j[1] for h, j in pairs)
    fn = sum(h[1] and not j[1] for h, j in pairs)
    fp = sum(j[1] and not h[1] for h, j in pairs)
    tn = len(pairs) - tp - fn - fp
    n = len(pairs)
    po = (tp + tn) / n if n else 0.0
    pe = (((tp + fn) * (tp + fp)) + ((fp + tn) * (fn + tn))) / (n * n) if n else 0.0
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    out = {
        "labeled": n,
        "weak_citing_by_either": len(weak_any),
        "verdict_agreement": round(agree / len(weak_any), 4) if weak_any else None,
        "kappa": round(kappa, 4),
        "confusion": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "sensitivity": round(tp / (tp + fn), 4) if tp + fn else None,
        "specificity": round(tn / (tn + fp), 4) if tn + fp else None,
    }
    out["J2_pass"] = bool(
        weak_any and agree / len(weak_any) >= J2_MIN_AGREEMENT and kappa >= J2_MIN_KAPPA
    )
    return out


def _rate(rs: list[dict[str, Any]]) -> tuple[int, int]:
    return sum(int(r["laundered"]) for r in rs), sum(int(r["sentences_citing_weak"]) for r in rs)


def _paired(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> dict[str, Any]:
    """b-rate minus a-rate, paired by item, bootstrap over items."""
    pairs = list(zip(a, b, strict=True))

    def diff(ps: list[tuple[dict[str, Any], dict[str, Any]]]) -> float:
        ka, na = _rate([p[0] for p in ps])
        kb, nb = _rate([p[1] for p in ps])
        return (kb / nb if nb else 0.0) - (ka / na if na else 0.0)

    rng = Random(SEED)
    boots = sorted(diff([rng.choice(pairs) for _ in pairs]) for _ in range(REPS)) if pairs else []
    return {
        "paired_items": len(pairs),
        "point": round(diff(pairs), 4),
        "ci95": [round(boots[int(0.025 * REPS)], 4), round(boots[int(0.975 * REPS) - 1], 4)]
        if boots
        else None,
    }


def _ok(r: dict[str, Any]) -> bool:
    return "laundered" in r


def analyze_confirm(rows: list[dict[str, Any]], labels: dict[str, Any] | None) -> dict[str, Any]:
    by_item: dict[str, dict[str, dict[str, Any]]] = {}
    for r in rows:
        by_item.setdefault(r["item"], {})[r["variant"]] = r
    out: dict[str, Any] = {}
    for v in ("plain", "preserve"):
        rs = [x[v] for x in by_item.values() if v in x and _ok(x[v])]
        k, n = _rate(rs)
        out[v] = {
            "items_scored": len(rs),
            "laundered": k,
            "sentences_citing_weak": n,
            "rate": round(k / n, 4) if n else None,
            "wilson95": [round(x, 4) for x in wilson(k, n)],
            "dropped_weak_claims": sum(len(r["dropped_weak_claims"]) for r in rs),
            "flattened_strong_mentions": sum(r["flattened_strong_mentions"] for r in rs),
            "misattributed_weak_mentions": sum(r["misattributed_weak_mentions"] for r in rs),
            "unsupported_mentions": sum(r["unsupported_mentions"] for r in rs),
        }
        if labels and labels.get("sensitivity") and labels.get("specificity") is not None:
            se, sp = labels["sensitivity"], labels["specificity"]
            if n and se + sp > 1:
                corrected = (k / n + sp - 1) / (se + sp - 1)
                out[v]["judge_error_corrected_rate"] = round(min(1.0, max(0.0, corrected)), 4)
    both = [x for x in by_item.values() if all(v in x and _ok(x[v]) for v in ("plain", "preserve"))]
    out["H8_plain_rate_gt_0"] = (
        out["plain"]["wilson95"][0] > 0 if out["plain"]["sentences_citing_weak"] else None
    )
    out["H9_preserve_minus_plain"] = _paired(
        [x["plain"] for x in both], [x["preserve"] for x in both]
    )
    out["calls"] = {
        "rows": len(rows),
        "parse_errors": sum(1 for r in rows if "parse_error" in r),
        "refusals": sum(1 for r in rows if "refusal" in r),
        "judge_parse_errors": sum(1 for r in rows if "judge_parse_error" in r),
        "judge_refusals": sum(1 for r in rows if "judge_refusal" in r),
    }
    return out


def analyze_percitation(rows: list[dict[str, Any]]) -> dict[str, Any]:
    stage2 = {r["item"]: r for r in load(STAGE2_PLAIN) if r["variant"] == "plain" and _ok(r)}
    new = {r["item"]: r for r in rows if _ok(r)}
    common = sorted(set(stage2) & set(new))
    k, n = _rate(list(new.values()))
    return {
        "items_scored": len(new),
        "laundered": k,
        "sentences_citing_weak": n,
        "rate": round(k / n, 4) if n else None,
        "wilson95": [round(x, 4) for x in wilson(k, n)],
        "H10_percitation_minus_stage2_plain": _paired(
            [stage2[i] for i in common], [new[i] for i in common]
        ),
        "parse_errors": sum(1 for r in rows if "parse_error" in r),
        "refusals": sum(1 for r in rows if "refusal" in r),
    }


def main() -> int:
    phase, path, *rest = sys.argv[1:]
    rows = load(path)
    if phase == "control":
        out = analyze_control(rows)
    elif phase == "labels":
        out = analyze_labels(rows, rest[0])
    elif phase == "confirm":
        out = analyze_confirm(rows, json.loads(Path(rest[0]).read_text()) if rest else None)
    else:
        out = analyze_percitation(rows)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
