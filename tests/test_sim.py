"""The simulator is deterministic per seed, and every person's log is a valid chain."""

from __future__ import annotations

from claims_ledger import verify_chain
from sim.world import WorldParams, simulate


def test_same_seed_same_history() -> None:
    a, b = simulate(3, WorldParams()), simulate(3, WorldParams())
    assert [r.hash for r in a.ledger.store.records()] == [r.hash for r in b.ledger.store.records()]


def test_every_log_verifies_and_contains_the_reflexive_loop() -> None:
    kinds: set[str] = set()
    for seed in range(15):
        person = simulate(seed, WorldParams())
        verify_chain(person.ledger.store.records())
        kinds |= {r.event.kind for r in person.ledger.store.records()}
    assert {
        "evidence",
        "claim",
        "exposed",
        "dispute",
        "retrieval",
        "consolidation",
        "stale_signal",
    } <= kinds
