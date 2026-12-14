"""Every number the projection uses, in one place, versioned.

Changing any value here without bumping RULESET_VERSION fails `tests/test_ruleset_digest.py`,
the same guard the interactive mirror uses for its thresholds (`src/version.ts`,
`ruleset.digest.json` in jstiltner/interactive-mirror). A result is only comparable to another
result computed under the same ruleset.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Literal

from .events import SourceType, TemporalClass

# .1: Stage 1 (tag stage1-v1). .2: adds Arm.post_exposure_window_days for Stage 3; every
# existing arm keeps the default, so Stage 1's arms behave identically.
RULESET_VERSION = "2026-12-14.2"


@dataclass(frozen=True)
class TemporalModel:
    """How belief in a claim of one temporal class ages after its last support.

    survival(age) is the probability the supported value still holds `age` days after the last
    evidence for it. Belief relaxes toward the prior as survival falls.
    """

    half_life_days: float | None
    """None means the value does not decay with age (a native language)."""
    stale_on_signal: bool = False
    """A StaleSignal for the attribute drops survival to zero (a move, a new job)."""
    absence_informative: bool = False
    """Evidence for this kind of claim is expected to keep arriving, so a long gap is itself
    evidence. Recorded and reported; it shortens nothing beyond the half-life."""
    stale_threshold: float = 0.5
    """Below this survival the claim is reported as stale-unknown rather than current."""


@dataclass(frozen=True)
class Arm:
    """One memory design. Every arm uses the same estimator; they differ only in which memory
    disciplines from Section X they apply. That is what makes a difference between arms
    attributable to a discipline rather than to the estimator."""

    name: str
    count_roots: bool
    """Count independent episodes, not items (Section X: 'count independent observations')."""
    post_exposure_weight: float
    """Weight of post-exposure supporting evidence. 1.0 treats it as independent confirmation;
    the full ledger discounts it. Contradicting post-exposure evidence is always full weight:
    conformity can only manufacture agreement."""
    temporal: bool
    summaries_as_evidence: bool
    """Re-ingest consolidated summaries as observed evidence (the archive citing itself)."""
    retrievals_as_evidence: bool
    dispute_mode: Literal["append", "overwrite"]
    """append: a dispute is a stated contradicting root, and stays in the history.
    overwrite: a dispute erases the claim's support (a mutable profile field being edited)."""
    post_exposure_window_days: float | None = None
    """If set, the discount applies only to support arriving within this many days of the
    claim's most recent exposure; later support is full weight again. None (every Stage 1 arm)
    discounts all post-exposure support for good. Added for Stage 3, 2026-12-14."""


ARMS: dict[str, Arm] = {
    "A_naive": Arm(
        name="A_naive",
        count_roots=False,
        post_exposure_weight=1.0,
        temporal=False,
        summaries_as_evidence=True,
        retrievals_as_evidence=True,
        dispute_mode="overwrite",
    ),
    "B_ledger_unmarked": Arm(
        name="B_ledger_unmarked",
        count_roots=True,
        post_exposure_weight=1.0,
        temporal=True,
        summaries_as_evidence=False,
        retrievals_as_evidence=False,
        dispute_mode="append",
    ),
    "C_ledger": Arm(
        name="C_ledger",
        count_roots=True,
        post_exposure_weight=0.25,
        temporal=True,
        summaries_as_evidence=False,
        retrievals_as_evidence=False,
        dispute_mode="append",
    ),
}
_C = ARMS["C_ledger"]
ARMS["C_minus_roots"] = replace(_C, name="C_minus_roots", count_roots=False)
ARMS["C_minus_temporal"] = replace(_C, name="C_minus_temporal", temporal=False)
ARMS["C_minus_provenance"] = replace(
    _C, name="C_minus_provenance", summaries_as_evidence=True, retrievals_as_evidence=True
)
ARMS["C_minus_disputes"] = replace(_C, name="C_minus_disputes", dispute_mode="overwrite")


@dataclass(frozen=True)
class Ruleset:
    log_likelihood_ratio: dict[SourceType, float] = field(
        default_factory=lambda: {
            # Nominal reliabilities. Deliberately NOT the simulator's generating values: the
            # simulator draws each person's source reliabilities around these, so every arm
            # works with a misspecified model, as a real system would.
            "stated": 1.6,
            "observed": 1.2,
            "third_party": 0.6,
            "inferred": 0.5,
        }
    )
    summary_llr: float = 1.2
    """A re-ingested summary item is weighted as observed evidence (that is the laundering)."""
    retrieval_llr: float = 0.15
    dispute_llr: float = 1.6
    """A dispute counts as stated contradicting evidence: the person may be wrong about
    themselves, so it moves confidence without settling anything."""
    temporal: dict[TemporalClass, TemporalModel] = field(
        default_factory=lambda: {
            "stable": TemporalModel(half_life_days=None),
            "event_staled": TemporalModel(half_life_days=None, stale_on_signal=True),
            "hazard": TemporalModel(half_life_days=365.0),
            "drifting": TemporalModel(half_life_days=180.0, absence_informative=True),
        }
    )
    confident_threshold: float = 0.8
    max_surfaced_claims: int = 3
    exposure_threshold: float = 0.15
    """Surface the representation when dependence x stakes exceeds this."""


RULESET = Ruleset()


def ruleset_fingerprint() -> dict[str, object]:
    return {
        "ruleset": asdict(RULESET),
        "arms": {name: asdict(arm) for name, arm in sorted(ARMS.items())},
    }
