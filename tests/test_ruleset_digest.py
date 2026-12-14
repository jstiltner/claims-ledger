"""Changing a threshold without bumping RULESET_VERSION fails here (pattern from the mirror)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from claims_ledger.config import RULESET_VERSION, ruleset_fingerprint

DIGEST = Path(__file__).parents[1] / "src" / "claims_ledger" / "ruleset.digest.json"


def test_ruleset_matches_its_recorded_digest() -> None:
    recorded = json.loads(DIGEST.read_text())
    body = json.dumps(ruleset_fingerprint(), sort_keys=True, separators=(",", ":"))
    actual = hashlib.sha256(body.encode()).hexdigest()
    assert recorded["ruleset_version"] == RULESET_VERSION, (
        "bump RULESET_VERSION and the digest together"
    )
    assert recorded["sha256"] == actual, (
        "ruleset changed: bump RULESET_VERSION, regenerate the digest"
    )
