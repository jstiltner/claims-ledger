"""Evaluate the model, not only the answers (Section X).

Generic scoring over prediction records, plus the ledger-specific counts Section X names. The
simulator (`sim/`) supplies the ground truth these need; nothing here knows it is a simulation.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from random import Random


@dataclass(frozen=True)
class Prediction:
    group: str
    """The unit resampled by the bootstrap (a person)."""
    distribution: Mapping[str, float]
    truth: str

    @property
    def top(self) -> tuple[str, float]:
        value = max(self.distribution, key=lambda v: (self.distribution[v], v))
        return value, self.distribution[value]

    @property
    def correct(self) -> bool:
        return self.top[0] == self.truth


def brier(preds: Sequence[Prediction]) -> float:
    total = 0.0
    for p in preds:
        total += sum((q - (1.0 if v == p.truth else 0.0)) ** 2 for v, q in p.distribution.items())
    return total / len(preds)


def log_loss(preds: Sequence[Prediction], floor: float = 1e-6) -> float:
    return -sum(math.log(max(p.distribution.get(p.truth, 0.0), floor)) for p in preds) / len(preds)


def accuracy(preds: Sequence[Prediction]) -> float:
    return sum(p.correct for p in preds) / len(preds)


def ece(preds: Sequence[Prediction], bins: int = 10) -> float:
    """Top-label expected calibration error with equal-width bins."""
    buckets: list[list[Prediction]] = [[] for _ in range(bins)]
    for p in preds:
        _, conf = p.top
        buckets[min(int(conf * bins), bins - 1)].append(p)
    n = len(preds)
    total = 0.0
    for bucket in buckets:
        if bucket:
            conf = sum(p.top[1] for p in bucket) / len(bucket)
            acc = sum(p.correct for p in bucket) / len(bucket)
            total += len(bucket) / n * abs(conf - acc)
    return total


def temper(distribution: Mapping[str, float], temperature: float) -> dict[str, float]:
    logs = {v: math.log(max(q, 1e-12)) / temperature for v, q in distribution.items()}
    peak = max(logs.values())
    exps = {v: math.exp(x - peak) for v, x in logs.items()}
    total = sum(exps.values())
    return {v: e / total for v, e in exps.items()}


TEMPERATURE_GRID = tuple(round(0.2 + 0.05 * i, 2) for i in range(237))  # 0.20 .. 12.00


def fit_temperature(preds: Sequence[Prediction]) -> float:
    """Temperature minimizing log loss, by grid search. Fit on development data only."""

    def loss(t: float) -> float:
        return log_loss([Prediction(p.group, temper(p.distribution, t), p.truth) for p in preds])

    return min(TEMPERATURE_GRID, key=loss)


def apply_temperature(preds: Sequence[Prediction], t: float) -> list[Prediction]:
    return [Prediction(p.group, temper(p.distribution, t), p.truth) for p in preds]


def paired_bootstrap(
    a: Sequence[Prediction],
    b: Sequence[Prediction],
    statistic: Callable[[Sequence[Prediction]], float],
    reps: int,
    seed: int,
) -> tuple[float, float, float]:
    """statistic(a) - statistic(b), with a 95% percentile interval from resampling groups.

    `a` and `b` must be predictions for the same cases in the same order (two arms scored on
    one event stream), so the resample keeps them paired."""
    assert len(a) == len(b)
    by_group: dict[str, list[int]] = {}
    for i, p in enumerate(a):
        by_group.setdefault(p.group, []).append(i)
    groups = sorted(by_group)
    rng = Random(seed)
    point = statistic(a) - statistic(b)
    diffs: list[float] = []
    for _ in range(reps):
        idx = [i for g in (rng.choice(groups) for _ in groups) for i in by_group[g]]
        diffs.append(statistic([a[i] for i in idx]) - statistic([b[i] for i in idx]))
    diffs.sort()
    return point, diffs[int(0.025 * reps)], diffs[int(0.975 * reps) - 1]


def bootstrap_mean(
    values_by_group: Mapping[str, Sequence[float]], reps: int, seed: int
) -> tuple[float, float, float]:
    groups = sorted(g for g, v in values_by_group.items() if v)
    flat = [x for g in groups for x in values_by_group[g]]
    point = sum(flat) / len(flat) if flat else float("nan")
    rng = Random(seed)
    means: list[float] = []
    for _ in range(reps):
        sample = [x for g in (rng.choice(groups) for _ in groups) for x in values_by_group[g]]
        means.append(sum(sample) / len(sample))
    means.sort()
    return point, means[int(0.025 * reps)], means[int(0.975 * reps) - 1]
