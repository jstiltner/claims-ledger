"""Re-derive the frozen Stage 1 digest and the ruleset digest; fail if either moved.

python tools/verify.py            # check
python tools/verify.py --freeze   # write frozen/stage1.json (only before held-out is run)
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from claims_ledger.config import RULESET_VERSION, ruleset_fingerprint  # noqa: E402
from sim.run import frozen_digest  # noqa: E402

FROZEN = ROOT / "frozen" / "stage1.json"
RULESET_DIGEST = ROOT / "src" / "claims_ledger" / "ruleset.digest.json"


def main() -> int:
    body = json.dumps(ruleset_fingerprint(), sort_keys=True, separators=(",", ":"))
    ruleset_sha = hashlib.sha256(body.encode()).hexdigest()
    current = {"ruleset_version": RULESET_VERSION, "stage1_digest": frozen_digest()}
    if "--freeze" in sys.argv:
        FROZEN.parent.mkdir(exist_ok=True)
        FROZEN.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"frozen {current['stage1_digest']}")
        return 0
    ok = True
    recorded = json.loads(RULESET_DIGEST.read_text())
    if recorded != {"ruleset_version": RULESET_VERSION, "sha256": ruleset_sha}:
        print("FAIL ruleset digest: thresholds changed without a version bump")
        ok = False
    frozen = json.loads(FROZEN.read_text())
    if frozen != current:
        was, now = frozen["stage1_digest"][:16], current["stage1_digest"][:16]
        print(f"FAIL stage1 digest: frozen {was} != current {now}")
        ok = False
    if ok:
        print(f"verified: ruleset {RULESET_VERSION}, stage1 digest {current['stage1_digest'][:16]}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
