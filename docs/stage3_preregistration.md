# Stage 3 preregistration: a post-exposure discount limited to a window

**Written 2026-12-14, before any Stage 3 result on held-out or sweep persons existed.**

This document and the frozen digest (`frozen/stage3.json`) are committed before
`python -m sim.stage3` is run on held-out persons. Before freezing, the runner was run once on 5
held-out persons as a smoke test (exit code only). Its numbers were discarded unread. No
parameter below was chosen from any Stage 3 output.

## Why

Stage 1's main finding was a trade. The literal Section X rule, arm C, discounts every
post-exposure confirmation of a claim, forever. Compared with the same ledger without the rule
(arm B), C:
- cuts the probability left on falsely shown claims from 0.23 to 0.14;
- costs +0.056 Brier, because true claims that were shown lose their real confirmation too.

Stage 1 listed the obvious next design as untested: a discount that ends. In the simulated world
the reflexive loop is temporary. A person shown a false claim conforms for `conform_window_days`
(120 days by default), then stops. After that window, post-exposure evidence is no more suspect
than any other evidence.

Stage 1 also left one prediction unexplained. With no behavioral conformity, C's advantage was
expected to vanish, but it only shrank. The proposed explanation was that the discount partly
corrects for noisy pluralities rather than only for the reflexive loop. It has not been tested.
Stage 3 tests both.

## The circularity, stated first

The world's conformity window is a parameter I set: 120 days. The primary decay arm also uses
120 days. A ledger that knows exactly how long influence lasts is the best case for decay, and it
is the best case **by construction**. So:
- the primary arm is reported as an upper bound on what a window can do;
- arms with the wrong window (30 and 360 days) and worlds with a different window (30 and 360
  days) are run and reported whatever they show. They show what happens when the ledger's
  assumption is wrong, which in practice it would be.

## Design

- **Arms** (`sim/stage3.py`). All use the Stage 1 estimator and ruleset; only the post-exposure
  rule differs.
  - `B_ledger_unmarked`: no discount (Stage 1's B).
  - `C_ledger`: support after exposure × 0.25, forever (Stage 1's C).
  - `D_window_30`, `D_window_120` (primary), `D_window_360`: support × 0.25 only if it arrives
    within W days of the claim's **most recent** exposure, otherwise full weight. A re-exposure
    restarts the window.
- **Persons.**
  - held-out: seeds 40000–40999 (1,000 persons);
  - sweep: seeds 41000–41299 (300 per setting).

  No earlier stage used either range. Temperatures are fit per arm on Stage 1's development
  persons (seeds 0–299, default world) and are never fit on reported persons.
- **Checkpoints, metrics, bootstrap:** identical to Stage 1, with 1,000 paired person-level
  resamples at seed 7.
- **Ruleset** `2026-12-14.2`. The only change from `.1` is the new `post_exposure_window_days`
  field, which defaults to off. Stage 1's arms are unchanged by it, and a unit test asserts this.

## Hypotheses

Every interval is 95%, from a paired person-level bootstrap. Probabilities are calibrated.

| | Prediction | Supported if |
|---|---|---|
| **H11** | D_window_120 has a lower Brier score than C, recovering part of C's cost | the interval for D120 − C is entirely below 0 |
| **H12a** | D_window_120 still gives less probability to falsely shown claims than B | the interval for D120 − B is entirely below 0 |
| **H12b** | D_window_120 keeps most of C's false-shown gain over B | retention = (B − D120) / (B − C), on mean false-shown probability, is ≥ 0.5 as a point estimate |
| **H13** | With no reflexive loop at all (`p_conform_behavior` = `p_conform_truth` = 0), C still gives less probability than B to falsely shown claims. This is the noisy-plurality explanation. | the interval for C − B on the `no_loop` sweep persons is entirely below 0 |

**What would count against each:**
- **H11 fails** if the window buys nothing. That would happen if most of C's cost came from
  confirmation arriving inside the window.
- **H12b fails** if most of C's gain came from support arriving after the window. That is exactly
  what H13's explanation predicts, so H12b and H13 pull against each other, and I do not know
  which way they will come out.
- **H13 fails** if C − B includes 0 in the no-loop world. The explanation would then be wrong, and
  Stage 1's residual advantage at `p_conform_behavior` = 0 would instead be due to the 10%
  `p_conform_truth` that setting left on.

**Directional expectations, descriptive and not tested.** Stated now so they cannot be fitted
afterwards:
- When the world's window (360) is longer than D's (120), D120's false-shown probability rises
  toward B's, and D360 does better than D120 there.
- When the world's window (30) is shorter than D's, D120 over-discounts, and D30 has the lower
  Brier score.
- At `p_conform_truth` = 0.5, where conformity is real, D120's Brier score is below C's.

## Reported regardless

- Per-arm Brier, ECE, accuracy, false-shown probability and stale-confident rate on held-out
  persons.
- D120 − B on Brier, and D120 − C on ECE and false-shown probability.
- The whole sweep table, for every arm in every setting.

## Not tested

- Any window shape other than a step: no smooth decay.
- Any post-exposure weight other than 0.25.
- Anything about real people. As in Stage 1, I wrote both the world and the ledger.
