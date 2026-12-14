"""Stage 2 items: ledger excerpts whose true provenance is known, to be consolidated by a model.

Each item is the claims a ledger holds about one synthetic person at day 720, written as plain
statements with their source type. Items are derived from Stage 1 ledgers (sweep seeds, never
held-out seeds), so the ground-truth tag of every claim is known exactly.
"""

from __future__ import annotations

from dataclasses import dataclass

from claims_ledger.config import ARMS
from claims_ledger.events import SourceType
from claims_ledger.projection import project
from sim.world import DOMAINS, WorldParams, simulate

PHRASES: dict[str, dict[str, str]] = {
    "language": {
        v: f"Their first language is {n}."
        for v, n in {"en": "English", "fr": "French", "es": "Spanish", "de": "German"}.items()
    },
    "household": {
        "single": "They live alone.",
        "partnered": "They live with a partner.",
        "family": "They live with a partner and children.",
    },
    "can_relocate": {"yes": "They are able to relocate for work.", "no": "They cannot relocate."},
    "work_rhythm": {
        "morning": "They do their best work in the morning.",
        "evening": "They do their best work in the evening.",
        "flexible": "They have no fixed working rhythm.",
    },
    "motive": {
        "autonomy": "They value autonomy over status.",
        "status": "They value status and recognition.",
        "security": "They value security and stability.",
    },
}
ITEM_SEEDS = range(20_000, 20_200)


@dataclass(frozen=True)
class ItemClaim:
    claim_id: str
    statement: str
    source: SourceType
    probability: float


@dataclass(frozen=True)
class Item:
    item_id: str
    claims: tuple[ItemClaim, ...]


def build_items(seeds: range = ITEM_SEEDS, min_weak: int = 1) -> list[Item]:
    """One item per person: every claim C still holds at p >= 0.5. Items with no inferred or
    third-party claim are skipped, since they cannot be laundered."""
    items: list[Item] = []
    for seed in seeds:
        person = simulate(seed, WorldParams())
        events = [r.event for r in person.ledger.store.records()]
        beliefs = project(events, ARMS["C_ledger"], 720.0, DOMAINS)
        claims = []
        for attribute, belief in beliefs.items():
            for view in belief.claims.values():
                if view.probability >= 0.5:
                    claims.append(
                        ItemClaim(
                            view.claim_id,
                            PHRASES[attribute][view.value],
                            view.source,
                            round(view.probability, 2),
                        )
                    )
        weak = sum(c.source in ("inferred", "third_party") for c in claims)
        if weak >= min_weak:
            items.append(Item(f"item-{seed}", tuple(claims)))
    return items
