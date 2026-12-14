# Stage 3 results: a post-exposure discount limited to a window

**Run:** 2026-12-14, held-out persons 40000–40999 (n = 1000) and sweep persons 41000–41299, run
once at frozen digest `0900a32cf79a1930`, ruleset `2026-12-14.2`. The preregistration
(`docs/stage3_preregistration.md`) and the freeze were committed first, in `4bdafcc`. The data is
in `results/stage3_heldout_2026-12-14.json`.

**Read this first.** As in Stage 1, I wrote both the simulated world and the ledger. The world's
conformity window is 120 days, and the primary arm's window is also 120 days. That is the best
case by construction, so the D120 numbers are an upper bound. The mismatched windows below are
the more honest guide.

## Hypotheses

Every interval is 95%, from a paired person-level bootstrap. Probabilities are calibrated.

| | Prediction | Held-out estimate (95% CI) | Verdict |
|---|---|---|---|
| H11 | D120 has a lower Brier score than C | −0.042 (−0.046, −0.039) | supported |
| H12a | D120 gives less probability than B to falsely shown claims | −0.072 (−0.078, −0.065) | supported |
| H12b | D120 keeps at least half of C's false-shown gain over B | retention 0.78 | supported |
| H13 | with no reflexive loop at all, C still gives less probability than B to falsely shown claims | −0.050 (−0.061, −0.041) | supported |

Per arm, on held-out persons (calibrated):

| Arm | Brier | ECE | Accuracy | P(false shown claim) | Confident and wrong after change |
|---|---|---|---|---|---|
| B: no discount | 0.299 | 0.048 | 0.798 | 0.226 | 0.170 |
| D, 30-day window | **0.299** | 0.045 | 0.796 | 0.199 | 0.151 |
| D, 120-day window | 0.313 | 0.038 | 0.783 | 0.154 | 0.130 |
| D, 360-day window | 0.347 | 0.032 | 0.752 | 0.136 | **0.126** |
| C: discount forever | 0.355 | **0.030** | 0.746 | **0.133** | 0.128 |

## What this shows

**The trade becomes a dial.** The window length sets where a ledger sits between B and C. The
120-day window recovers 0.042 of C's 0.056 Brier cost, about three quarters, and keeps 78% of its
false-shown gain. It is not free: D120 is still 0.014 (0.011, 0.018) worse than B on Brier.

**The 30-day window is close to free.** Its Brier score is B's to three decimals, and it still
lowers the probability left on falsely shown claims from 0.226 to 0.199. That was not predicted;
it is read off the table.

**Section X's mechanism is not the only one at work.** H13 tests the explanation Stage 1 proposed
for its failed prediction, and supports it. With conformity switched off entirely, so that
nothing a person is shown changes what they do or are, the discount still lowers the probability
left on falsely shown claims: B 0.180, C 0.130. A false claim gets shown because noise made it
the plurality, and the same noise keeps producing support for it afterwards. Discounting
post-exposure support corrects for that whether or not the person conforms. So in this
simulation the discount is partly a correction for noisy pluralities, a mechanism the essay does
not name.

## Sweep (300 persons per setting, dev temperatures): Brier / P(false shown)

| Setting | B | D30 | D120 | D360 | C |
|---|---|---|---|---|---|
| no reflexive loop | 0.291 / 0.180 | 0.292 / 0.166 | 0.312 / 0.142 | 0.344 / 0.128 | 0.352 / 0.130 |
| world window 30 days | 0.291 / 0.193 | 0.293 / 0.171 | 0.316 / 0.146 | 0.352 / 0.132 | 0.361 / 0.135 |
| world window 360 days | 0.305 / 0.267 | 0.307 / 0.234 | 0.322 / 0.180 | 0.354 / 0.143 | 0.362 / 0.145 |
| `p_conform_truth` = 0.5 | 0.287 / 0.226 | 0.295 / 0.203 | 0.327 / 0.169 | 0.368 / 0.146 | 0.374 / 0.147 |

The three directional expectations written before the run all held:
- When the world's window (360 days) is longer than D's, D120's false-shown probability rises
  toward B's (0.154 → 0.180), and D360 does better there (0.143).
- When the world's window (30 days) is shorter, D30 has a lower Brier score than D120. This held
  in every setting, not only this one, so it says less than it seemed it would when written.
- When conformity is real (`p_conform_truth` = 0.5), D120's Brier score is below C's: 0.327
  against 0.374.

**Matching the world's window matters less than expected.** The ordering of the arms is the same
in every setting. A wrong window moves a ledger along the same dial; it does not reverse the
trade.

## What this does not show

- That real influence lasts 120 days, or any fixed time. The world's window is a parameter I
  chose.
- That a step is the right shape. A smooth decay was not tested.
- That 0.25 is the right weight inside the window. It was not varied.
- Which point on the dial is right. That depends on how much a wrong claim a person has been shown
  costs, compared with general accuracy, and the simulation cannot say.
- Anything about real people.
