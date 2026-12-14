from __future__ import annotations

import pytest

from claims_ledger import Ledger

DOMAINS = {"rhythm": ("morning", "evening", "flexible"), "home": ("single", "partnered")}
CLASSES = {"rhythm": "drifting", "home": "event_staled"}


@pytest.fixture
def ledger() -> Ledger:
    return Ledger("p", CLASSES)  # type: ignore[arg-type]
