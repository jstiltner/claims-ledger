"""Re-derive the frozen Stage 1 digest and the ruleset digest; fail if either moved.

python tools/verify.py            # check
python tools/verify.py --freeze   # write frozen/stage1.json (only before held-out is run)

Stage 1 is closed and tagged `stage1-v1`. The digest hashes the ledger's source, so once the code
moves on (the per-citation guard, 2026-12-14) the working tree no longer matches it, and that is
expected. Then the check runs at the tag instead: the frozen digest must equal the one re-derived
from the tagged tree, and the tag's frozen file must equal this one. Anything else fails. The
weekly CI job re-derives the published Stage 1 numbers from the same tag.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from claims_ledger.config import RULESET_VERSION, ruleset_fingerprint  # noqa: E402
from sim.run import frozen_digest  # noqa: E402

FROZEN = ROOT / "frozen" / "stage1.json"
STAGE1_TAG = "stage1-v1"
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
    where = "working tree"
    if frozen["stage1_digest"] != current["stage1_digest"]:
        where = f"tag {STAGE1_TAG} (the working tree has moved on since Stage 1 closed)"
        at_tag = digest_at_tag()
        if at_tag != frozen:
            was = frozen["stage1_digest"][:16]
            now = (at_tag or {}).get("stage1_digest", "unavailable")[:16]
            print(f"FAIL stage1 digest: frozen {was} != re-derived at {STAGE1_TAG} {now}")
            ok = False
    if ok:
        print(
            f"verified: ruleset {RULESET_VERSION}; "
            f"stage1 digest {frozen['stage1_digest'][:16]} at {where}"
        )
    return 0 if ok else 1


def digest_at_tag() -> dict[str, str] | None:
    """Re-derive the Stage 1 digest from a checkout of the tag; None if that is impossible."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout

    try:
        if json.loads(git("show", f"{STAGE1_TAG}:frozen/stage1.json")) != json.loads(
            FROZEN.read_text()
        ):
            print(f"FAIL frozen/stage1.json differs from the one at {STAGE1_TAG}")
            return None
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "stage1"
            git("worktree", "add", "--detach", str(tree), STAGE1_TAG)
            try:
                code = (
                    "import json,sys; sys.path[:0]=['src','.']; "
                    "from claims_ledger.config import RULESET_VERSION as v; "
                    "from sim.run import frozen_digest as d; "
                    "print(json.dumps({'ruleset_version': v, 'stage1_digest': d()}))"
                )
                out = subprocess.run(
                    [sys.executable, "-c", code],
                    cwd=tree,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                result: dict[str, str] = json.loads(out)
                return result
            finally:
                git("worktree", "remove", "--force", str(tree))
    except (subprocess.CalledProcessError, ValueError) as exc:
        print(f"FAIL could not re-derive at {STAGE1_TAG}: {exc}")
        return None


if __name__ == "__main__":
    raise SystemExit(main())
