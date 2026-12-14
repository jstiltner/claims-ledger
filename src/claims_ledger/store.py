"""Append-only, hash-chained event storage.

Each stored record carries the hash of the record before it, so an edit to or removal of any
past event breaks the chain at that point and `verify_chain` names where. This is what
"the claim is never silently overwritten" means mechanically: not that overwriting is
impossible, but that it cannot happen without leaving evidence.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, TypeAdapter

from .events import Event

GENESIS = "0" * 64
_EVENT_ADAPTER: TypeAdapter[Event] = TypeAdapter(Event)


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    seq: int
    prev: str
    hash: str
    event: Event


def _digest(seq: int, prev: str, event: Event) -> str:
    body = json.dumps(
        {"seq": seq, "prev": prev, "event": event.model_dump(mode="json")},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class ChainError(Exception):
    def __init__(self, seq: int, reason: str) -> None:
        super().__init__(f"record {seq}: {reason}")
        self.seq = seq
        self.reason = reason


class Store(Protocol):
    def append(self, event: Event) -> Record: ...
    def records(self) -> Iterator[Record]: ...
    def __len__(self) -> int: ...


class MemoryStore:
    def __init__(self) -> None:
        self._records: list[Record] = []

    def append(self, event: Event) -> Record:
        prev = self._records[-1].hash if self._records else GENESIS
        seq = len(self._records)
        record = Record(seq=seq, prev=prev, hash=_digest(seq, prev, event), event=event)
        self._records.append(record)
        return record

    def records(self) -> Iterator[Record]:
        return iter(tuple(self._records))

    def events(self) -> list[Event]:
        return [r.event for r in self._records]

    def __len__(self) -> int:
        return len(self._records)


class JsonlStore:
    """One JSON record per line. Opened in append mode only; nothing here rewrites the file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._last_hash = GENESIS
        self._count = 0
        if path.exists():
            for record in self.records():
                self._last_hash = record.hash
                self._count += 1

    def append(self, event: Event) -> Record:
        seq = self._count
        record = Record(
            seq=seq, prev=self._last_hash, hash=_digest(seq, self._last_hash, event), event=event
        )
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(record.model_dump_json() + "\n")
        self._last_hash = record.hash
        self._count += 1
        return record

    def records(self) -> Iterator[Record]:
        with self.path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield Record.model_validate_json(line)

    def __len__(self) -> int:
        return self._count


def verify_chain(records: Iterator[Record]) -> int:
    """Re-derive every hash. Returns the number of records; raises ChainError at the first
    record that was edited, removed, reordered or inserted."""
    prev = GENESIS
    count = 0
    for expected_seq, record in enumerate(records):
        if record.seq != expected_seq:
            raise ChainError(expected_seq, f"sequence gap (found {record.seq})")
        if record.prev != prev:
            raise ChainError(record.seq, "previous-hash mismatch")
        if _digest(record.seq, record.prev, record.event) != record.hash:
            raise ChainError(record.seq, "content does not match its hash")
        prev = record.hash
        count += 1
    return count


def parse_event(data: object) -> Event:
    return _EVENT_ADAPTER.validate_python(data)
