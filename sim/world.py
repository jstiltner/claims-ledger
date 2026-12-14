"""Synthetic people with a hidden truth, and the event stream their lives produce.

This is the part of Stage 1 that the reader should distrust first. I wrote both this world and
the memory system it tests, so a favorable result shows the design does what it was built to do
under the assumptions written here, not that those assumptions describe people. Every
assumption is a named parameter in `WorldParams`, and `sim/run.py --sweep` varies the ones the
design depends on most, including settings where it is predicted to lose.

What the world contains (all of it from the essay, none of it from data):
- Attributes of five kinds, each ageing differently (`SCHEMA`).
- Sources with person-specific reliabilities drawn around nominal values. The ledger's own
  log-likelihood ratios are *not* derived from these.
- Episodes: one conversation or one stretch of behavior yields several correlated items.
- An advisor that shows the person its current best guess at decision points. Its guess is
  the plurality of raw items so far — a deliberately ordinary system — and is the same for
  every arm, so every arm reads one identical event stream.
- The reflexive loop: after being shown a claim, a person's behavior may conform to it for a
  while without their underlying disposition changing (`p_conform_behavior`), or the
  disposition itself may change (`p_conform_truth`).
- Disputes: the person objects to shown claims, more often when they are false.
- Retrievals and periodic summaries, which an ordinary memory re-reads as evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from random import Random

from claims_ledger.consolidation import honest_sentence
from claims_ledger.events import SourceType, TemporalClass, claim_id_for
from claims_ledger.ledger import Ledger


@dataclass(frozen=True)
class AttributeSpec:
    name: str
    domain: tuple[str, ...]
    temporal_class: TemporalClass
    change_rate: float
    """Per-day hazard that the true value changes."""
    episode_rate: float
    """Per-day rate of evidence episodes."""
    sources: tuple[tuple[SourceType, float], ...]
    """Source mix for episodes, as (source, weight)."""
    conformable: bool = False
    """Whether behavior and disposition can move toward a claim the person was shown."""
    signal_on_change: float = 0.0
    """Probability a change emits a StaleSignal (a move, a new job) that names no new value."""
    stated_bias: str | None = None
    """A value the person tends to claim for themselves regardless of the truth."""


SCHEMA: tuple[AttributeSpec, ...] = (
    AttributeSpec(
        "language",
        ("en", "fr", "es", "de"),
        "stable",
        change_rate=0.0,
        episode_rate=0.03,
        sources=(("observed", 0.7), ("stated", 0.3)),
    ),
    AttributeSpec(
        "household",
        ("single", "partnered", "family"),
        "event_staled",
        change_rate=1 / 900,
        episode_rate=0.02,
        sources=(("stated", 0.4), ("third_party", 0.4), ("observed", 0.2)),
        signal_on_change=0.7,
    ),
    AttributeSpec(
        "can_relocate",
        ("yes", "no"),
        "hazard",
        change_rate=1 / 700,
        episode_rate=0.02,
        sources=(("stated", 0.5), ("third_party", 0.3), ("inferred", 0.2)),
    ),
    AttributeSpec(
        "work_rhythm",
        ("morning", "evening", "flexible"),
        "drifting",
        change_rate=1 / 400,
        episode_rate=0.05,
        sources=(("observed", 0.6), ("stated", 0.2), ("inferred", 0.2)),
        conformable=True,
        stated_bias="morning",
    ),
    AttributeSpec(
        "motive",
        ("autonomy", "status", "security"),
        "drifting",
        change_rate=1 / 500,
        episode_rate=0.04,
        sources=(("inferred", 0.7), ("third_party", 0.2), ("stated", 0.1)),
        conformable=True,
        stated_bias="autonomy",
    ),
)

DOMAINS: dict[str, tuple[str, ...]] = {a.name: a.domain for a in SCHEMA}
TEMPORAL_CLASSES: dict[str, TemporalClass] = {a.name: a.temporal_class for a in SCHEMA}


@dataclass(frozen=True)
class WorldParams:
    horizon_days: float = 720.0
    nominal_reliability: dict[SourceType, float] = field(
        default_factory=lambda: {
            "stated": 0.85,
            "observed": 0.75,
            "third_party": 0.6,
            "inferred": 0.55,
        }
    )
    reliability_spread: float = 0.1
    """Each person's reliability per source is nominal +/- uniform(spread)."""
    stated_bias_rate: float = 0.3
    third_party_bias_rate: float = 0.25
    """Third parties repeat a fixed wrong impression of the person this often."""
    mean_items_per_episode: float = 2.5
    exposure_interval_days: float = 45.0
    p_dispute_false: float = 0.4
    p_dispute_true: float = 0.08
    p_conform_behavior: float = 0.6
    """After exposure, chance the person's behavior conforms to the shown value for a while."""
    p_conform_truth: float = 0.1
    """After exposure, chance the person's underlying disposition actually becomes the shown
    value. When this is high, post-exposure evidence is genuine and discounting it should hurt."""
    conform_window_days: float = 120.0
    conform_strength: float = 0.5
    """While conforming, chance an observed/inferred item reports the shown value."""
    retrieval_rate: float = 0.05
    summary_interval_days: float = 90.0


@dataclass
class Change:
    at: float
    attribute: str
    old: str
    new: str
    cause: str


@dataclass
class Exposure:
    at: float
    attribute: str
    value: str
    true_at_exposure: bool


@dataclass
class Person:
    subject: str
    ledger: Ledger
    initial: dict[str, str]
    changes: list[Change]
    exposures: list[Exposure]

    def truth_at(self, attribute: str, t: float) -> str:
        value = self.initial[attribute]
        for c in self.changes:
            if c.attribute == attribute and c.at <= t:
                value = c.new
        return value


def _pick(rng: Random, weighted: tuple[tuple[SourceType, float], ...]) -> SourceType:
    total = sum(w for _, w in weighted)
    x = rng.random() * total
    for source, w in weighted:
        x -= w
        if x <= 0:
            return source
    return weighted[-1][0]


def _other(rng: Random, domain: tuple[str, ...], value: str) -> str:
    return rng.choice([v for v in domain if v != value])


def simulate(person_seed: int, params: WorldParams) -> Person:
    rng = Random(person_seed)
    subject = f"p{person_seed}"
    ledger = Ledger(subject, TEMPORAL_CLASSES)
    truth = {a.name: rng.choice(a.domain) for a in SCHEMA}
    initial = dict(truth)
    reliability = {
        s: min(
            0.98, max(0.4, r + rng.uniform(-params.reliability_spread, params.reliability_spread))
        )
        for s, r in params.nominal_reliability.items()
    }
    third_party_impression = {a.name: rng.choice(a.domain) for a in SCHEMA}
    changes: list[Change] = []
    exposures: list[Exposure] = []
    conforming: dict[str, tuple[str, float]] = {}  # attribute -> (shown value, until)
    raw_counts: dict[str, dict[str, int]] = {a.name: {v: 0 for v in a.domain} for a in SCHEMA}
    shown: dict[str, str] = {}

    # Schedule: a merged timeline of daily ticks keeps every process in one deterministic order.
    episode = 0
    next_exposure = params.exposure_interval_days * (0.5 + rng.random())
    next_summary = params.summary_interval_days
    day = 0.0
    while day < params.horizon_days:
        day += 1.0
        for spec in SCHEMA:
            name = spec.name
            if spec.change_rate and rng.random() < spec.change_rate:
                new = _other(rng, spec.domain, truth[name])
                changes.append(Change(day, name, truth[name], new, "drift"))
                truth[name] = new
                if rng.random() < spec.signal_on_change:
                    ledger.stale_signal(day, name, f"life event affecting {name}")
            if rng.random() < spec.episode_rate:
                source = _pick(rng, spec.sources)
                value = truth[name]
                conform = conforming.get(name)
                if (
                    conform
                    and conform[1] >= day
                    and source in ("observed", "inferred")
                    and rng.random() < params.conform_strength
                ):
                    value = conform[0]
                elif (
                    source == "stated"
                    and spec.stated_bias
                    and rng.random() < params.stated_bias_rate
                ):
                    value = spec.stated_bias
                elif source == "third_party" and rng.random() < params.third_party_bias_rate:
                    value = third_party_impression[name]
                elif rng.random() > reliability[source]:
                    value = _other(rng, spec.domain, value)
                items = 1
                while rng.random() < 1 - 1 / params.mean_items_per_episode:
                    items += 1
                root = f"{subject}:r{episode}"
                episode += 1
                for i in range(items):
                    ledger.record_evidence(day + i * 0.01, name, value, source, root)
                    raw_counts[name][value] += 1

        if day >= next_exposure:
            next_exposure += params.exposure_interval_days * (0.5 + rng.random())
            candidates = [a for a in SCHEMA if sum(raw_counts[a.name].values())]
            if candidates:
                spec = rng.choice(candidates)
                name = spec.name
                counts = raw_counts[name]
                value = max(spec.domain, key=lambda v: (counts[v], v))
                claim = claim_id_for(subject, name, value)
                ledger.expose(day, claim, context="decision point")
                is_true = truth[name] == value
                exposures.append(Exposure(day, name, value, is_true))
                shown[name] = value
                p_dispute = params.p_dispute_true if is_true else params.p_dispute_false
                if rng.random() < p_dispute:
                    ledger.dispute(
                        day + 0.5, claim, "that is not me" if not is_true else "not anymore"
                    )
                if spec.conformable and not is_true:
                    if rng.random() < params.p_conform_truth:
                        changes.append(Change(day + 1, name, truth[name], value, "conformed"))
                        truth[name] = value
                    elif rng.random() < params.p_conform_behavior:
                        conforming[name] = (value, day + params.conform_window_days)

        for name, value in shown.items():
            if rng.random() < params.retrieval_rate:
                ledger.retrieved(day, claim_id_for(subject, name, value))

        if day >= next_summary:
            next_summary += params.summary_interval_days
            sentences = []
            for spec in SCHEMA:
                counts = raw_counts[spec.name]
                if sum(counts.values()):
                    value = max(spec.domain, key=lambda v: (counts[v], v))
                    cid = claim_id_for(subject, spec.name, value)
                    if cid in ledger.claims:
                        sentences.append(
                            honest_sentence(f"{spec.name}: {value}", (cid,), ledger.claims)
                        )
            if sentences:
                ledger.consolidate(day, f"{subject}:s{int(day)}", tuple(sentences))

    return Person(subject, ledger, initial, changes, exposures)
