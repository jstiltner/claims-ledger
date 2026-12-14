from __future__ import annotations

from claims_ledger.metrics import Prediction, ece, fit_temperature, paired_bootstrap, temper


def test_perfectly_calibrated_predictions_have_zero_ece() -> None:
    preds = [Prediction("g", {"a": 0.75, "b": 0.25}, "a" if i % 4 else "b") for i in range(400)]
    assert ece(preds) < 1e-9


def test_temperature_recovers_overconfidence() -> None:
    preds = [
        Prediction(str(i), temper({"a": 0.75, "b": 0.25}, 0.5), "a" if i % 4 else "b")
        for i in range(400)
    ]
    assert 1.8 <= fit_temperature(preds) <= 2.2


def test_paired_bootstrap_of_identical_arms_is_zero() -> None:
    preds = [Prediction(str(i % 10), {"a": 0.6, "b": 0.4}, "a") for i in range(50)]
    assert paired_bootstrap(preds, preds, ece, reps=50, seed=1) == (0.0, 0.0, 0.0)
