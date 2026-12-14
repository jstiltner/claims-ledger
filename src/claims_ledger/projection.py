"""Replay: derive what the system currently believes about a person from the event log.

Nothing derived here is stored. The same events and the same ruleset always give the same
beliefs (`tests/test_projection.py` checks this), and every belief carries the provenance needed
to answer "why do you think that?".

The estimator is deliberately simple and the same for every arm: per-attribute log-odds, one
contribution per unit of evidence, a uniform prior over the attribute's known values. The arms
differ only in what counts as a unit (`config.Arm`). Semantics carried over from the
interactive mirror (jstiltner/interactive-mirror, `src/claims.ts`): confidence counts independent
episodes rather than observations, and post-exposure evidence is kept apart from the evidence
that produced the claim. The mirror withholds post-exposure evidence entirely; a persistent
advisor cannot (Section X), so here it is discounted and its share reported instead.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .config import RULESET, Arm, Ruleset, TemporalModel
from .events import (
    ClaimAsserted,
    ClaimExposed,
    ConsolidationEmitted,
    DeletionRequested,
    DisputeRecorded,
    Event,
    EvidenceRecorded,
    RetrievalLogged,
    SourceType,
    StaleSignal,
    TemporalClass,
    claim_id_for,
)


@dataclass(frozen=True)
class Dispute:
    at: float
    reasons: str


@dataclass
class ClaimView:
    claim_id: str
    attribute: str
    value: str
    source: SourceType
    temporal_class: TemporalClass
    probability: float
    status: str
    """current | stale_unknown | superseded"""
    first_recorded_at: float
    last_supported_at: float | None
    roots_by_source: dict[str, int]
    pre_exposure_roots: int
    post_exposure_roots: int
    exposed_at: float | None
    disputes: list[Dispute]
    retrievals: int
    summary_mentions: int
    peak_probability: float
    """The highest probability the claim has had at any time since its last support, before
    ageing. Lets the view say 'well supported at T; I do not know whether it remains true'."""
    absence_informative: bool

    @property
    def post_exposure_fraction(self) -> float:
        total = self.pre_exposure_roots + self.post_exposure_roots
        return self.post_exposure_roots / total if total else 0.0

    def describe(self, now: float) -> str:
        """One line a person could read: the claim, its provenance, and what is not known."""
        parts = [f"{self.attribute} = {self.value} ({self.source}, p={self.probability:.2f})"]
        roots = ", ".join(f"{n} {s}" for s, n in sorted(self.roots_by_source.items()) if n)
        parts.append(f"independent episodes: {roots or 'none'}")
        if self.post_exposure_roots:
            parts.append(
                f"{self.post_exposure_fraction:.0%} of support arrived after you were shown it"
            )
        if self.disputes:
            parts.append(f"you disputed this {len(self.disputes)}x")
        if self.retrievals:
            parts.append(f"retrieved {self.retrievals}x (not evidence)")
        if self.status == "stale_unknown" and self.last_supported_at is not None:
            years = (now - self.last_supported_at) / 365.0
            parts.append(
                f"well supported {years:.1f} years ago; I do not know whether it remains true"
            )
        return "; ".join(parts)


@dataclass
class AttributeBelief:
    attribute: str
    distribution: dict[str, float]
    claims: dict[str, ClaimView] = field(default_factory=dict)

    @property
    def top(self) -> tuple[str, float]:
        value = max(self.distribution, key=lambda v: (self.distribution[v], v))
        return value, self.distribution[value]


@dataclass(frozen=True)
class _Unit:
    value: str
    weight: float
    at: float
    kind: str
    source: SourceType | None = None
    post: bool = False


def _survival(model: TemporalModel, age: float) -> float:
    if model.half_life_days is None:
        return 1.0
    return float(0.5 ** (max(age, 0.0) / model.half_life_days))


def _softmax(scores: Mapping[str, float]) -> dict[str, float]:
    peak = max(scores.values())
    exps = {k: math.exp(v - peak) for k, v in scores.items()}
    total = sum(exps.values())
    return {k: e / total for k, e in exps.items()}


def project(
    events: Iterable[Event],
    arm: Arm,
    now: float,
    domains: Mapping[str, tuple[str, ...]],
    ruleset: Ruleset = RULESET,
) -> dict[str, AttributeBelief]:
    """Beliefs about one subject at time `now`, using only events recorded at or before it."""
    log = [e for e in events if e.at <= now]

    claims: dict[str, ClaimAsserted] = {}
    exposed_at: dict[str, float] = {}
    exposures: dict[str, list[float]] = defaultdict(list)
    deleted_at: dict[str, float] = {}
    disputes: dict[str, list[Dispute]] = defaultdict(list)
    retrievals: dict[str, list[float]] = defaultdict(list)
    summary_mentions: dict[str, list[float]] = defaultdict(list)
    stale_signals: dict[str, list[float]] = defaultdict(list)
    evidence: list[EvidenceRecorded] = []

    for e in log:
        if isinstance(e, ClaimAsserted):
            claims.setdefault(e.claim_id, e)
        elif isinstance(e, ClaimExposed):
            exposed_at.setdefault(e.claim_id, e.at)
            exposures[e.claim_id].append(e.at)
        elif isinstance(e, DeletionRequested):
            deleted_at[e.claim_id] = e.at
        elif isinstance(e, DisputeRecorded):
            disputes[e.claim_id].append(Dispute(e.at, e.reasons))
        elif isinstance(e, RetrievalLogged):
            retrievals[e.claim_id].append(e.at)
        elif isinstance(e, ConsolidationEmitted):
            for sentence in e.sentences:
                for cited in sentence.cites:
                    summary_mentions[cited].append(e.at)
        elif isinstance(e, StaleSignal):
            stale_signals[e.attribute].append(e.at)
        elif isinstance(e, EvidenceRecorded):
            evidence.append(e)

    subject = log[0].subject if log else ""
    by_attribute: dict[str, list[EvidenceRecorded]] = defaultdict(list)
    for item in evidence:
        by_attribute[item.attribute].append(item)

    beliefs: dict[str, AttributeBelief] = {}
    for attribute, domain in domains.items():
        temporal_class = _temporal_class(claims, attribute)
        model = ruleset.temporal[temporal_class]
        last_signal = max((t for t in stale_signals.get(attribute, []) if t <= now), default=None)

        def cid(value: str, attribute: str = attribute) -> str:
            return claim_id_for(subject, attribute, value)

        # A dispute in overwrite mode erases the claim's earlier support, as editing a profile
        # field would. A deletion erases it in every arm: that is a user right, not a belief.
        def erased_before(value: str) -> float | None:
            erase = deleted_at.get(cid(value))
            if arm.dispute_mode == "overwrite" and disputes.get(cid(value)):
                last_dispute = max(d.at for d in disputes[cid(value)])
                erase = max(erase or last_dispute, last_dispute)
            return erase

        units: list[_Unit] = []
        groups: dict[tuple[str, str, bool], _Unit] = {}
        for item in by_attribute.get(attribute, []):
            erase = erased_before(item.value)
            if erase is not None and item.at <= erase:
                continue
            llr = ruleset.log_likelihood_ratio[item.source]
            exposed = exposed_at.get(cid(item.value))
            post = item.exposure_state == "post" and exposed is not None and exposed <= item.at
            factor = 1.0
            if post and item.supports:
                factor = arm.post_exposure_weight
                window = arm.post_exposure_window_days
                if window is not None:
                    last = max(x for x in exposures[cid(item.value)] if x <= item.at)
                    if item.at - last >= window:
                        factor = 1.0
            weight = llr * factor
            unit = _Unit(
                item.value,
                weight if item.supports else -weight,
                item.at,
                "evidence",
                item.source,
                post,
            )
            if arm.count_roots:
                key = (item.root, item.value, item.supports)
                held = groups.get(key)
                if held is None or abs(unit.weight) > abs(held.weight):
                    groups[key] = unit
            else:
                units.append(unit)
        units.extend(groups.values())

        for value in domain:
            claim = cid(value)
            erase = erased_before(value)
            if arm.dispute_mode == "append":
                for d in disputes.get(claim, []):
                    if erase is None or d.at > erase:
                        units.append(_Unit(value, -ruleset.dispute_llr, d.at, "dispute"))
            if arm.retrievals_as_evidence:
                for t in retrievals.get(claim, []):
                    if erase is None or t > erase:
                        units.append(_Unit(value, ruleset.retrieval_llr, t, "retrieval"))
            if arm.summaries_as_evidence:
                for t in summary_mentions.get(claim, []):
                    if erase is None or t > erase:
                        units.append(_Unit(value, ruleset.summary_llr, t, "summary"))

        def weight_now(
            u: _Unit, model: TemporalModel = model, last_signal: float | None = last_signal
        ) -> float:
            if not arm.temporal:
                return u.weight
            if model.stale_on_signal and last_signal is not None and u.at <= last_signal:
                return 0.0
            return u.weight * _survival(model, now - u.at)

        scores = {v: 0.0 for v in domain}
        undecayed = {v: 0.0 for v in domain}
        for u in units:
            if u.value in scores:
                scores[u.value] += weight_now(u)
                undecayed[u.value] += u.weight
        distribution = _softmax(scores)
        peak = _softmax(undecayed)

        belief = AttributeBelief(attribute, distribution)
        for value in domain:
            claim = cid(value)
            asserted = claims.get(claim)
            if asserted is None or claim in deleted_at:
                continue
            value_units = [u for u in units if u.value == value]
            supporting = [u for u in value_units if u.kind == "evidence" and u.weight > 0]
            last_support = max((u.at for u in supporting), default=None)
            # Superseded means another value is now believed more strongly, not merely that
            # a tie-break picked another value: after a stale signal every value is back at the
            # prior, and the honest status then is stale-unknown.
            rival = max((q for v, q in distribution.items() if v != value), default=0.0)
            if rival > distribution[value] + 1e-9:
                status = "superseded"
            elif not arm.temporal or last_support is None:
                status = "current"
            else:
                stale = model.stale_on_signal and last_signal is not None
                stale = stale and last_signal is not None and last_signal >= last_support
                survival = 0.0 if stale else _survival(model, now - last_support)
                status = "current" if survival >= model.stale_threshold else "stale_unknown"
            roots_by_source: dict[str, int] = defaultdict(int)
            for u in supporting:
                if u.source is not None:
                    roots_by_source[u.source] += 1
            belief.claims[claim] = ClaimView(
                claim_id=claim,
                attribute=attribute,
                value=value,
                source=asserted.source,
                temporal_class=asserted.temporal_class,
                probability=distribution[value],
                status=status,
                first_recorded_at=asserted.at,
                last_supported_at=last_support,
                roots_by_source=dict(roots_by_source),
                pre_exposure_roots=sum(1 for u in supporting if not u.post),
                post_exposure_roots=sum(1 for u in supporting if u.post),
                exposed_at=exposed_at.get(claim),
                disputes=list(disputes.get(claim, [])),
                retrievals=len(retrievals.get(claim, [])),
                summary_mentions=len(summary_mentions.get(claim, [])),
                peak_probability=peak[value],
                absence_informative=model.absence_informative,
            )
        beliefs[attribute] = belief
    return beliefs


def _temporal_class(claims: Mapping[str, ClaimAsserted], attribute: str) -> TemporalClass:
    for claim in claims.values():
        if claim.attribute == attribute:
            return claim.temporal_class
    return "stable"
