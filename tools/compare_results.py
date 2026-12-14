"""Compare a re-derived Stage 1 result to the committed one; exit 1 on any difference.

python tools/compare_results.py /tmp/rederived.json [results/stage1_heldout_<date>.json]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    fresh = json.loads(Path(sys.argv[1]).read_text())
    if len(sys.argv) > 2:
        committed_path = Path(sys.argv[2])
    else:
        committed_path = sorted((ROOT / "results").glob("stage1_heldout_*.json"))[-1]
    committed = json.loads(committed_path.read_text())
    if fresh == committed:
        print(f"re-derived result matches {committed_path.name}")
        return 0
    for key in sorted(set(fresh) | set(committed)):
        if fresh.get(key) != committed.get(key):
            print(f"MISMATCH in {key!r}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
