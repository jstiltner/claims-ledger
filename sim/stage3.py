"""Stage 3: does a post-exposure discount limited to a window keep the gain at less cost?

    python -m sim.stage3 --out results/stage3_heldout_<date>.json

Preregistration: docs/stage3_preregistration.md, committed with the frozen digest
(frozen/stage3.json) before this was ever run on held-out persons. Temperatures are fit on
Stage 1's development persons; no Stage 3 parameter was chosen from any result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, replace
from pathlib import Path

from claims_ledger.config import ARMS, RULESET, RULESET_VERSION, Arm
from claims_ledger.metrics import (
    Prediction,
    apply_temperature,
    bootstrap_mean,
    brier,
    ece,
    fit_temperature,
    paired_bootstrap,
)

from .run import (
    BOOTSTRAP_REPS,
    BOOTSTRAP_SEED,
    CHECKPOINTS,
    DEV_SEEDS,
    Scored,
    run_split,
    summarize,
)
from .world import WorldParams

_C = ARMS["C_ledger"]
STAGE3_ARMS: dict[str, Arm] = {
    "B_ledger_unmarked": ARMS["B_ledger_unmarked"],
    "C_ledger": _C,
    **{
        f"D_window_{w}": replace(_C, name=f"D_window_{w}", post_exposure_window_days=float(w))
        for w in (30, 120, 360)
    },
}
PRIMARY = "D_window_120"
HELDOUT_SEEDS = range(40_000, 41_000)
SWEEP_SEEDS = range(41_000, 41_300)
SETTINGS: dict[str, dict[str, float]] = {
    "no_loop": {"p_conform_behavior": 0.0, "p_conform_truth": 0.0},
    "conform_window_days=30": {"conform_window_days": 30.0},
    "conform_window_days=360": {"conform_window_days": 360.0},
    "p_conform_truth=0.5": {"p_conform_truth": 0.5},
}


def frozen_digest() -> str:
    body: dict[str, object] = {
        "ruleset_version": RULESET_VERSION,
        "ruleset": asdict(RULESET),
        "arms": {k: asdict(v) for k, v in sorted(STAGE3_ARMS.items())},
        "primary": PRIMARY,
        "world": asdict(WorldParams()),
        "checkpoints": CHECKPOINTS,
        "dev": [DEV_SEEDS.start, DEV_SEEDS.stop],
        "heldout": [HELDOUT_SEEDS.start, HELDOUT_SEEDS.stop],
        "sweep_seeds": [SWEEP_SEEDS.start, SWEEP_SEEDS.stop],
        "settings": SETTINGS,
        "bootstrap": [BOOTSTRAP_REPS, BOOTSTRAP_SEED],
    }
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


def _r(xs: Sequence[float]) -> list[float]:
    return [round(x, 4) for x in xs]


def paired_mean_diff(m: dict[str, dict[str, list[float]]], a: str, b: str) -> list[float]:
    persons = sorted(set(m[a]) | set(m[b]))
    d = {p: [x - y for x, y in zip(m[a].get(p, []), m[b].get(p, []), strict=True)] for p in persons}
    return _r(bootstrap_mean(d, BOOTSTRAP_REPS, BOOTSTRAP_SEED))


def mean_false_shown(s: Scored, arm: str) -> float | None:
    xs = [x for v in s.false_shown[arm].values() for x in v]
    return sum(xs) / len(xs) if xs else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="persons (smoke runs only)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    arms = list(STAGE3_ARMS)
    params = WorldParams()
    print(f"ruleset {RULESET_VERSION}  stage3 digest {frozen_digest()[:16]}", file=sys.stderr)

    dev = run_split(DEV_SEEDS, params, arms, STAGE3_ARMS)
    temps = {a: fit_temperature(dev.predictions[a]) for a in arms}
    seeds = HELDOUT_SEEDS
    if args.limit:
        seeds = range(seeds.start, seeds.start + args.limit)
    s = run_split(seeds, params, arms, STAGE3_ARMS)

    def cal(a: str) -> list[Prediction]:
        return apply_temperature(s.predictions[a], temps[a])

    def diff(a: str, b: str, fn: Callable[[Sequence[Prediction]], float]) -> list[float]:
        return _r(paired_bootstrap(cal(a), cal(b), fn, BOOTSTRAP_REPS, BOOTSTRAP_SEED))

    report: dict[str, object] = {
        "ruleset_version": RULESET_VERSION,
        "stage3_digest": frozen_digest(),
        "persons": len(seeds),
        "temperatures": temps,
        "arms": {
            a: {
                "calibrated": summarize(cal(a)),
                "false_shown_probability": _r(
                    bootstrap_mean(s.false_shown[a], BOOTSTRAP_REPS, BOOTSTRAP_SEED)
                ),
                "stale_confident_rate": _r(
                    bootstrap_mean(s.stale_confident[a], BOOTSTRAP_REPS, BOOTSTRAP_SEED)
                ),
            }
            for a in arms
        },
    }
    fb, fc, fd = (mean_false_shown(s, a) for a in ("B_ledger_unmarked", "C_ledger", PRIMARY))
    retention = (
        (fb - fd) / (fb - fc)
        if fb is not None and fc is not None and fd is not None and fb != fc
        else None
    )
    report["hypotheses"] = {
        "H11_brier_D120_minus_C": diff(PRIMARY, "C_ledger", brier),
        "H12a_false_shown_D120_minus_B": paired_mean_diff(
            s.false_shown, PRIMARY, "B_ledger_unmarked"
        ),
        "H12b_retention_of_C_gain": round(retention, 4) if retention is not None else None,
        "brier_D120_minus_B": diff(PRIMARY, "B_ledger_unmarked", brier),
        "ece_D120_minus_C": diff(PRIMARY, "C_ledger", ece),
        "false_shown_D120_minus_C": paired_mean_diff(s.false_shown, PRIMARY, "C_ledger"),
    }

    sweep: dict[str, object] = {}
    for name, knobs in SETTINGS.items():
        sw = run_split(SWEEP_SEEDS, replace(params, **knobs), arms, STAGE3_ARMS)  # type: ignore[arg-type]
        row: dict[str, object] = {
            a: {
                **summarize(apply_temperature(sw.predictions[a], temps[a])),
                "false_shown_probability": (
                    round(v, 4) if (v := mean_false_shown(sw, a)) is not None else None
                ),
            }
            for a in arms
        }
        if name == "no_loop":
            row["H13_false_shown_C_minus_B"] = paired_mean_diff(
                sw.false_shown, "C_ledger", "B_ledger_unmarked"
            )
        sweep[name] = row
        print(f"  sweep {name} done", file=sys.stderr)
    report["sweep"] = sweep

    text = json.dumps(report, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
