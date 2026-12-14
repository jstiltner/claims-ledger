"""The log is append-only in the only sense that can be checked: any edit leaves a broken chain."""

from __future__ import annotations

from pathlib import Path

import pytest

from claims_ledger import ChainError, JsonlStore, Ledger, MemoryStore, verify_chain
from claims_ledger.store import Record


def _filled(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "observed", "r1")
    ledger.record_evidence(2, "rhythm", "evening", "stated", "r2")
    ledger.dispute(3, "p:rhythm=morning", "no")


def test_untouched_chain_verifies(ledger: Ledger) -> None:
    _filled(ledger)
    assert verify_chain(ledger.store.records()) == len(ledger.store)


@pytest.mark.parametrize("tamper", ["edit", "delete", "swap"])
def test_any_rewrite_of_history_is_detected(ledger: Ledger, tamper: str) -> None:
    _filled(ledger)
    records = list(ledger.store.records())
    if tamper == "edit":
        e = records[1].event.model_copy(update={"value": "evening"})
        records[1] = Record(seq=1, prev=records[1].prev, hash=records[1].hash, event=e)
    elif tamper == "delete":
        del records[1]
    else:
        records[1], records[2] = records[2], records[1]
    with pytest.raises(ChainError):
        verify_chain(iter(records))


def test_jsonl_store_round_trips_and_resumes(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    ledger = Ledger("p", {"rhythm": "drifting", "home": "event_staled"}, JsonlStore(path))
    _filled(ledger)
    reopened = JsonlStore(path)
    assert len(reopened) == len(ledger.store)
    reopened.append(ledger.store.records().__next__().event)
    assert verify_chain(JsonlStore(path).records()) == len(ledger.store) + 1


def test_memory_store_exposes_no_mutation() -> None:
    store = MemoryStore()
    assert not any(hasattr(store, name) for name in ("update", "delete", "remove", "pop"))
