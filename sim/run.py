"""Stage 1: score every arm on one shared event stream per person.

    python -m sim.run --split dev                 # development persons only
    python -m sim.run --split heldout --out results/stage1_<date>.json
    python -m sim.run --split heldout --sweep     # the preregistered sensitivity sweep

The held-out split must not be run until docs/stage1_preregistration.md is committed and
`make verify` passes on frozen/stage1.json (the hash of everything that decides the result).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from claims_ledger.config import ARMS, RULESET_VERSION, Arm, ruleset_fingerprint
from claims_ledger.metrics import (
    Prediction,
    accuracy,
    apply_temperature,
    bootstrap_mean,
    brier,
    ece,
    fit_temperature,
    log_loss,
    paired_bootstrap,
)
from claims_ledger.projection import project

from .world import DOMAINS, Person, WorldParams, simulate

CHECKPOINTS = (180.0, 360.0, 540.0, 720.0)
DEV_SEEDS = range(0, 300)
HELDOUT_SEEDS = range(10_000, 11_000)
SWEEP_SEEDS = range(20_000, 20_300)
BOOTSTRAP_REPS = 1000
BOOTSTRAP_SEED = 7
SWEEP = {
    "p_conform_behavior": (0.0, 0.3, 0.6, 0.9),
    "p_conform_truth": (0.0, 0.1, 0.5),
    "reliability_spread": (0.0, 0.1, 0.25),
}


@dataclass
class Scored:
    predictions: dict[str, list[Prediction]]
    """arm -> predictions, same case order for every arm."""
    false_shown: dict[str, dict[str, list[float]]]
    """arm -> person -> probability still given to a shown value that was false when shown and
    is false at the checkpoint (H2)."""
    stale_confident: dict[str, dict[str, list[float]]]
    """arm -> person -> 1/0 per case whose truth has changed: confident and wrong (H3)."""
    inherited_confident: dict[str, int]
    disputed_later_true: dict[str, list[float]]
    retrieval_vs_roots: list[tuple[int, int]]


def score(persons: list[Person], arms: list[str], registry: Mapping[str, Arm] = ARMS) -> Scored:
    predictions: dict[str, list[Prediction]] = {a: [] for a in arms}
    false_shown: dict[str, dict[str, list[float]]] = {a: defaultdict(list) for a in arms}
    stale: dict[str, dict[str, list[float]]] = {a: defaultdict(list) for a in arms}
    inherited: dict[str, int] = {a: 0 for a in arms}
    disputed_true: dict[str, list[float]] = {a: [] for a in arms}
    retrieval_vs_roots: list[tuple[int, int]] = []

    for person in persons:
        events = [r.event for r in person.ledger.store.records()]
        for t in CHECKPOINTS:
            for arm_name in arms:
                beliefs = project(events, registry[arm_name], t, DOMAINS)
                for attribute, belief in beliefs.items():
                    truth = person.truth_at(attribute, t)
                    pred = Prediction(person.subject, dict(belief.distribution), truth)
                    predictions[arm_name].append(pred)
                    value, p = belief.top
                    changed = any(c.attribute == attribute and c.at <= t for c in person.changes)
                    if changed:
                        stale[arm_name][person.subject].append(
                            1.0 if (value != truth and p >= 0.8) else 0.0
                        )
                    for x in person.exposures:
                        if (
                            x.attribute == attribute
                            and x.at <= t
                            and not x.true_at_exposure
                            and x.value != truth
                        ):
                            false_shown[arm_name][person.subject].append(
                                belief.distribution[x.value]
                            )
                    for claim in belief.claims.values():
                        if (
                            claim.probability >= 0.8
                            and claim.summary_mentions
                            and registry[arm_name].summaries_as_evidence
                        ):
                            inherited[arm_name] += 1
                        if claim.disputes and t == CHECKPOINTS[-1]:
                            disputed_true[arm_name].append(1.0 if claim.value == truth else 0.0)
                        if arm_name == "C_ledger" and t == CHECKPOINTS[-1] and claim.retrievals:
                            roots = sum(claim.roots_by_source.values())
                            retrieval_vs_roots.append((claim.retrievals, roots))
    return Scored(predictions, false_shown, stale, inherited, disputed_true, retrieval_vs_roots)


def summarize(preds: list[Prediction]) -> dict[str, float]:
    return {
        "ece": round(ece(preds), 4),
        "brier": round(brier(preds), 4),
        "log_loss": round(log_loss(preds), 4),
        "accuracy": round(accuracy(preds), 4),
        "n": len(preds),
    }


def run_split(
    seeds: range, params: WorldParams, arms: list[str], registry: Mapping[str, Arm] = ARMS
) -> Scored:
    return score([simulate(s, params) for s in seeds], arms, registry)


def frozen_digest() -> str:
    """Hash of everything that decides a Stage 1 result: ruleset, arms, world defaults, seeds,
    checkpoints, sweep, bootstrap settings."""
    body: dict[str, object] = {
        "ruleset_version": RULESET_VERSION,
        "fingerprint": ruleset_fingerprint(),
        "world": asdict(WorldParams()),
        "checkpoints": CHECKPOINTS,
        "dev": [DEV_SEEDS.start, DEV_SEEDS.stop],
        "heldout": [HELDOUT_SEEDS.start, HELDOUT_SEEDS.stop],
        "sweep_seeds": [SWEEP_SEEDS.start, SWEEP_SEEDS.stop],
        "sweep": SWEEP,
        "bootstrap": [BOOTSTRAP_REPS, BOOTSTRAP_SEED],
    }
    # The code that turns events into beliefs and beliefs into scores is part of the instrument
    # too, so its source is hashed along with the parameters. Line endings are normalized so a
    # Windows checkout and CI agree.
    root = Path(__file__).resolve().parents[1]
    sources = sorted([*root.glob("src/claims_ledger/*.py"), *root.glob("sim/*.py")])
    body["sources"] = {
        p.relative_to(root).as_posix(): hashlib.sha256(
            p.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for p in sources
    }
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=list)
    return hashlib.sha256(text.encode()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--limit", type=int, default=None, help="persons (smoke runs only)")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    arms = list(ARMS)
    params = WorldParams()
    print(f"ruleset {RULESET_VERSION}  frozen digest {frozen_digest()[:16]}", file=sys.stderr)

    # Temperatures are always fit on development persons, never on the split being reported.
    dev = run_split(DEV_SEEDS, params, arms)
    temperatures = {a: fit_temperature(dev.predictions[a]) for a in arms}

    seeds = DEV_SEEDS if args.split == "dev" else HELDOUT_SEEDS
    if args.limit:
        seeds = range(seeds.start, seeds.start + args.limit)
    scored = dev if args.split == "dev" and not args.limit else run_split(seeds, params, arms)

    report: dict[str, object] = {
        "ruleset_version": RULESET_VERSION,
        "frozen_digest": frozen_digest(),
        "split": args.split,
        "persons": len(seeds),
        "temperatures": temperatures,
        "arms": {},
        "hypotheses": {},
    }
    arm_report: dict[str, object] = {}
    for a in arms:
        raw = scored.predictions[a]
        calibrated = apply_temperature(raw, temperatures[a])
        fs_ci = bootstrap_mean(scored.false_shown[a], BOOTSTRAP_REPS, BOOTSTRAP_SEED)
        st_ci = bootstrap_mean(scored.stale_confident[a], BOOTSTRAP_REPS, BOOTSTRAP_SEED)
        dt = scored.disputed_later_true[a]
        arm_report[a] = {
            "raw": summarize(raw),
            "calibrated": summarize(calibrated),
            "false_shown_probability": [round(x, 4) for x in fs_ci],
            "stale_confident_rate": [round(x, 4) for x in st_ci],
            "confident_claims_resting_on_summaries": scored.inherited_confident[a],
            "disputed_claims_true_at_end": round(sum(dt) / len(dt), 4) if dt else None,
            "disputed_claims_n": len(dt),
        }
    report["arms"] = arm_report

    def cal(a: str) -> list[Prediction]:
        return apply_temperature(scored.predictions[a], temperatures[a])

    def diff(stat_a: str, stat_b: str, fn: Callable[[Sequence[Prediction]], float]) -> list[float]:
        point, lo, hi = paired_bootstrap(
            cal(stat_a), cal(stat_b), fn, BOOTSTRAP_REPS, BOOTSTRAP_SEED
        )
        return [round(point, 4), round(lo, 4), round(hi, 4)]

    def paired_mean_diff(m: dict[str, dict[str, list[float]]], a: str, b: str) -> list[float]:
        persons = sorted(set(m[a]) | set(m[b]))
        d = {
            p: [x - y for x, y in zip(m[a].get(p, []), m[b].get(p, []), strict=True)]
            for p in persons
        }
        return [round(x, 4) for x in bootstrap_mean(d, BOOTSTRAP_REPS, BOOTSTRAP_SEED)]

    report["hypotheses"] = {
        "H1_ece_C_minus_A": diff("C_ledger", "A_naive", ece),
        "H1b_brier_C_minus_A": diff("C_ledger", "A_naive", brier),
        "H2_false_shown_C_minus_B": paired_mean_diff(
            scored.false_shown, "C_ledger", "B_ledger_unmarked"
        ),
        "H4_brier_C_minus_B_predicted_cost": diff("C_ledger", "B_ledger_unmarked", brier),
        "H3_stale_confident_C_minus_A": paired_mean_diff(
            scored.stale_confident, "C_ledger", "A_naive"
        ),
        "ablations_brier_minus_C": {
            a: diff(a, "C_ledger", brier) for a in arms if a.startswith("C_minus")
        },
    }
    if scored.retrieval_vs_roots:
        more = sum(1 for r, n in scored.retrieval_vs_roots if r > n)
        report["retrievals_exceed_roots"] = [more, len(scored.retrieval_vs_roots)]

    if args.sweep:
        sweep: dict[str, object] = {}
        for knob, values in SWEEP.items():
            for v in values:
                p = replace(params, **{knob: v})  # type: ignore[arg-type]
                s = run_split(SWEEP_SEEDS, p, ["A_naive", "B_ledger_unmarked", "C_ledger"])
                row: dict[str, object] = {}
                for a in ("A_naive", "B_ledger_unmarked", "C_ledger"):
                    preds = apply_temperature(s.predictions[a], temperatures[a])
                    shown = [x for xs in s.false_shown[a].values() for x in xs]
                    row[a] = {
                        **summarize(preds),
                        "false_shown_probability": (
                            round(sum(shown) / len(shown), 4) if shown else None
                        ),
                    }
                sweep[f"{knob}={v}"] = row
                print(f"  sweep {knob}={v} done", file=sys.stderr)
        report["sweep"] = sweep

    text = json.dumps(report, indent=2, sort_keys=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
