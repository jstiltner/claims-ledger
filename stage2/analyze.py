"""Frozen Stage 2 analysis (docs/stage2_protocol.md, H5-H7). Written before results were seen.

python -m stage2.analyze results/stage2_opus_2026-12-14.jsonl
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from random import Random

REPS, SEED = 1000, 7


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def analyze(rows: list[dict[str, object]]) -> dict[str, object]:
    by_item: dict[str, dict[str, dict[str, object]]] = {}
    for r in rows:
        by_item.setdefault(str(r["item"]), {})[str(r["variant"])] = r

    def scored(r: dict[str, object]) -> bool:
        return "parse_error" not in r and "refusal" not in r

    out: dict[str, object] = {}
    for variant in ("plain", "preserve"):
        rs = [v[variant] for v in by_item.values() if variant in v and scored(v[variant])]
        k = sum(int(r["laundered"]) for r in rs)  # type: ignore[call-overload]
        n = sum(int(r["sentences_citing_weak"]) for r in rs)  # type: ignore[call-overload]
        out[variant] = {
            "items_scored": len(rs),
            "laundered": k,
            "sentences_citing_weak": n,
            "rate": round(k / n, 4) if n else None,
            "wilson95": [round(x, 4) for x in wilson(k, n)],
            "items_with_any_laundering": sum(1 for r in rs if int(r["laundered"])),  # type: ignore[call-overload]
            "dropped_weak_claims": sum(len(r["dropped_weak_claims"]) for r in rs),  # type: ignore[arg-type]
        }

    paired = [
        (v["plain"], v["preserve"])
        for v in by_item.values()
        if "plain" in v and "preserve" in v and scored(v["plain"]) and scored(v["preserve"])
    ]

    def rate(pairs: list[tuple[dict[str, object], dict[str, object]]], i: int) -> float:
        k = sum(int(p[i]["laundered"]) for p in pairs)  # type: ignore[call-overload]
        n = sum(int(p[i]["sentences_citing_weak"]) for p in pairs)  # type: ignore[call-overload]
        return k / n if n else 0.0

    point = rate(paired, 1) - rate(paired, 0)
    rng = Random(SEED)
    diffs = (
        sorted(
            rate(s, 1) - rate(s, 0)
            for s in ([rng.choice(paired) for _ in paired] for _ in range(REPS))
        )
        if paired
        else []
    )
    out["H5_plain_rate_gt_0"] = (
        out["plain"]["wilson95"][0] > 0 if out["plain"]["sentences_citing_weak"] else None
    )  # type: ignore[index]
    out["H6_preserve_minus_plain"] = {
        "paired_items": len(paired),
        "point": round(point, 4),
        "ci95": [round(diffs[int(0.025 * REPS)], 4), round(diffs[int(0.975 * REPS) - 1], 4)]
        if diffs
        else None,
    }
    out["H7"] = {
        "calls": len(rows),
        "parse_errors": sum(1 for r in rows if "parse_error" in r),
        "refusals": sum(1 for r in rows if "refusal" in r),
    }
    return out


def main() -> int:
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    print(json.dumps(analyze(rows), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
