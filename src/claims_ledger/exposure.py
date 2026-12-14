"""Expose in proportion to dependence; budget the friction (Section X).

Dependence is counterfactual: how much does the recommendation change if a claim it relies on is
removed, or reversed? A recommendation that barely moves does not need its epistemics attached.
One that swings, on a consequential decision, shows the claims it swung on: at most
`max_surfaced_claims` of them, with their provenance, not the archive.

A recommender here is any function from beliefs to a score in [0, 1] (say, the probability it
recommends option A). This module does not know what the recommendation is about.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .config import RULESET, Ruleset
from .projection import AttributeBelief, ClaimView

Recommender = Callable[[Mapping[str, AttributeBelief]], float]


@dataclass(frozen=True)
class Dependence:
    claim_id: str
    removed: float
    """|score(all) - score(without this attribute's belief)|"""
    reversed: float
    """|score(all) - score(with this claim's value replaced by the runner-up)|"""

    @property
    def sensitivity(self) -> float:
        return max(self.removed, self.reversed)


def _without(beliefs: Mapping[str, AttributeBelief], attribute: str) -> dict[str, AttributeBelief]:
    belief = beliefs[attribute]
    uniform = {v: 1.0 / len(belief.distribution) for v in belief.distribution}
    return {**beliefs, attribute: AttributeBelief(attribute, uniform, belief.claims)}


def _reversed(beliefs: Mapping[str, AttributeBelief], attribute: str) -> dict[str, AttributeBelief]:
    belief = beliefs[attribute]
    ranked = sorted(belief.distribution, key=lambda v: (-belief.distribution[v], v))
    if len(ranked) < 2:
        return dict(beliefs)
    swapped = dict(belief.distribution)
    swapped[ranked[0]], swapped[ranked[1]] = swapped[ranked[1]], swapped[ranked[0]]
    return {**beliefs, attribute: AttributeBelief(attribute, swapped, belief.claims)}


def dependence(
    recommender: Recommender, beliefs: Mapping[str, AttributeBelief], relied_on: list[str]
) -> list[Dependence]:
    """Sensitivity of the recommendation to each relied-on attribute's current top claim."""
    base = recommender(beliefs)
    out: list[Dependence] = []
    for attribute in relied_on:
        top_value, _ = beliefs[attribute].top
        claim = next((c for c in beliefs[attribute].claims.values() if c.value == top_value), None)
        claim_id = claim.claim_id if claim else f"{attribute}=?"
        out.append(
            Dependence(
                claim_id=claim_id,
                removed=abs(base - recommender(_without(beliefs, attribute))),
                reversed=abs(base - recommender(_reversed(beliefs, attribute))),
            )
        )
    return sorted(out, key=lambda d: (-d.sensitivity, d.claim_id))


@dataclass(frozen=True)
class Disclosure:
    surfaced: tuple[ClaimView, ...]
    """Empty when the answer may stay clean."""
    sensitivities: tuple[Dependence, ...]


def what_this_rests_on(
    recommender: Recommender,
    beliefs: Mapping[str, AttributeBelief],
    relied_on: list[str],
    stakes: float,
    ruleset: Ruleset = RULESET,
    asked: bool = False,
) -> Disclosure:
    """The answer to 'what do you believe about me that makes this reasoning possible?'.

    Surfaces the load-bearing claims when dependence x stakes is high, or whenever the person
    asks — and even then only the top few, not the archive."""
    deps = dependence(recommender, beliefs, relied_on)
    by_id = {c.claim_id: c for b in beliefs.values() for c in b.claims.values()}
    load_bearing = [d for d in deps if d.claim_id in by_id]
    worst = load_bearing[0].sensitivity if load_bearing else 0.0
    if not asked and worst * stakes < ruleset.exposure_threshold:
        return Disclosure((), tuple(deps))
    top = load_bearing[: ruleset.max_surfaced_claims]
    return Disclosure(tuple(by_id[d.claim_id] for d in top), tuple(deps))
