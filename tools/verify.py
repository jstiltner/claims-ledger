"""Re-derive each stage's frozen digest and the ruleset digest; fail if any moved.

python tools/verify.py                    # check
python tools/verify.py --freeze stage3    # write frozen/stage3.json (only before held-out runs)

A stage's digest hashes the ledger's source as well as its parameters, so once the code moves on
the working tree stops matching a closed stage, and that is expected. A closed stage is tagged
(`stage1-v1`); its check then runs at the tag: the frozen digest must equal the one re-derived
from the tagged tree, and the tag's frozen file must equal this one. Anything else fails. The
weekly CI job re-derives the published Stage 1 numbers from the same tag.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from claims_ledger.config import RULESET_VERSION, ruleset_fingerprint  # noqa: E402

RULESET_DIGEST = ROOT / "src" / "claims_ledger" / "ruleset.digest.json"
# stage -> (module with frozen_digest(), tag once the stage is closed)
STAGES = {"stage1": ("sim.run", "stage1-v1"), "stage3": ("sim.stage3", "stage3-v1")}


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


def tag_exists(tag: str) -> bool:
    return bool(git("tag", "-l", tag).strip())


def digest_at_tag(
    stage: str, module: str, tag: str, frozen: dict[str, str]
) -> dict[str, str] | None:
    try:
        if json.loads(git("show", f"{tag}:frozen/{stage}.json")) != frozen:
            print(f"FAIL frozen/{stage}.json differs from the one at {tag}")
            return None
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / stage
            git("worktree", "add", "--detach", str(tree), tag)
            try:
                code = (
                    "import json,sys; sys.path[:0]=['src','.']; "
                    "from claims_ledger.config import RULESET_VERSION as v; "
                    f"from {module} import frozen_digest as d; "
                    f"print(json.dumps({{'ruleset_version': v, '{stage}_digest': d()}}))"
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
        print(f"FAIL could not re-derive {stage} at {tag}: {exc}")
        return None


def check_stage(stage: str) -> bool:
    module, tag = STAGES[stage]
    path = ROOT / "frozen" / f"{stage}.json"
    if not path.exists():
        print(f"skip {stage}: not frozen yet")
        return True
    frozen = json.loads(path.read_text())
    key = f"{stage}_digest"
    current = importlib.import_module(module).frozen_digest()
    if frozen[key] == current and frozen["ruleset_version"] == RULESET_VERSION:
        print(f"verified: {stage} digest {current[:16]} at working tree")
        return True
    if not tag_exists(tag):
        print(
            f"FAIL {stage} digest: frozen {frozen[key][:16]} != current {current[:16]}; "
            f"no tag {tag}"
        )
        return False
    at_tag = digest_at_tag(stage, module, tag, frozen)
    if at_tag != frozen:
        now = (at_tag or {}).get(key, "unavailable")[:16]
        print(f"FAIL {stage} digest: frozen {frozen[key][:16]} != re-derived at {tag} {now}")
        return False
    print(f"verified: {stage} digest {frozen[key][:16]} at tag {tag} (the code has moved on since)")
    return True


def main() -> int:
    if "--freeze" in sys.argv:
        stage = sys.argv[sys.argv.index("--freeze") + 1]
        module, _ = STAGES[stage]
        record = {
            "ruleset_version": RULESET_VERSION,
            f"{stage}_digest": importlib.import_module(module).frozen_digest(),
        }
        path = ROOT / "frozen" / f"{stage}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"frozen {stage} {record[f'{stage}_digest']}")
        return 0
    body = json.dumps(ruleset_fingerprint(), sort_keys=True, separators=(",", ":"))
    ok = True
    recorded = json.loads(RULESET_DIGEST.read_text())
    if recorded != {
        "ruleset_version": RULESET_VERSION,
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
    }:
        print("FAIL ruleset digest: thresholds changed without a version bump")
        ok = False
    else:
        print(f"verified: ruleset {RULESET_VERSION}")
    for stage in STAGES:
        ok = check_stage(stage) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
