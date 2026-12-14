"""Every number the README states must match the committed results it came from.

The canonical values are computed from the result files, never typed in; the README must
contain each one as written.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def canonical() -> dict[str, str]:
    s1 = json.loads((ROOT / "results" / "stage1_heldout_2026-12-14.json").read_text())
    s2 = json.loads((ROOT / "results" / "stage2_opus_2026-12-14.analysis.json").read_text())
    run = json.loads((ROOT / "results" / "stage2_opus_2026-12-14.json").read_text())
    h = s1["hypotheses"]
    arms = s1["arms"]

    def signed(x: float) -> str:
        return f"{'+' if x > 0 else '−'}{abs(x):.3f}".replace("−0.", "−0.")

    return {
        "false-shown B": f"{arms['B_ledger_unmarked']['false_shown_probability'][0]:.2f}",
        "false-shown C": f"{arms['C_ledger']['false_shown_probability'][0]:.2f}",
        "H4 cost": f"{h['H4_brier_C_minus_B_predicted_cost'][0]:.3f}",
        "H1 ECE": signed(h["H1_ece_C_minus_A"][0]),
        "H1b Brier": signed(h["H1b_brier_C_minus_A"][0]),
        "H2": signed(h["H2_false_shown_C_minus_B"][0]),
        "H3": signed(h["H3_stale_confident_C_minus_A"][0]),
        "plain laundered": f"{s2['plain']['laundered']} of {s2['plain']['sentences_citing_weak']}",
        "preserve laundered": (
            f"{s2['preserve']['laundered']} of {s2['preserve']['sentences_citing_weak']}"
        ),
        "plain rate": f"{100 * s2['plain']['rate']:.1f}%",
        "spend": f"${run['spent_usd']:.2f}",
        "persons": f"{s1['persons']:,}",
    }


def main() -> int:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = {k: v for k, v in canonical().items() if v not in readme}
    for key, value in missing.items():
        print(f"README does not state {key} as {value!r}")
    if not missing:
        print(f"README: {len(canonical())} canonical numbers present")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
