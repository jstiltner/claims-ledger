# Stage 1 results: the ledger in simulation

**Run:** 2026-12-14, held-out persons 10000–10999 (n = 1000), run once at frozen digest
`89f69b5628ffba64`, ruleset `2026-12-14.1`. The preregistration
(`docs/stage1_preregistration.md`) was committed first, in `8308a8a`. The data is in
`results/stage1_heldout_2026-12-14.json`.

**Read this first.** I wrote both the simulated people and the memory system. These results show
that the Section X disciplines do what they were built to do under assumptions taken from the
essay. They do not show that people behave like the simulation. The corpus label is
**Simulation**.

## Hypotheses

All comparisons use calibrated probabilities: each arm's temperature was fit on dev persons only.
Intervals are 95%, from a paired person-level bootstrap.

| | Prediction | Held-out estimate (95% CI) | Verdict |
|---|---|---|---|
| H1 | C's ECE is lower than A's | −0.018 (−0.026, −0.009) | supported |
| H1b | C's Brier score is lower than A's | −0.052 (−0.061, −0.044) | supported |
| H2 | C gives less probability than B to a claim that was false when shown and is still false | −0.094 (−0.102, −0.086) | supported |
| H3 | C is less often confident and wrong after the truth changed than A | −0.318 (−0.331, −0.304) | supported |
| H4 (predicted cost) | C's Brier score is worse than B's | +0.056 (+0.050, +0.061) | supported: the cost is real |

Per arm (calibrated):

| Arm | Brier | ECE | Accuracy | P(false shown claim) | Confident and wrong after change |
|---|---|---|---|---|---|
| A_naive | 0.402 | 0.054 | 0.732 | 0.335 | 0.441 |
| B_ledger_unmarked | **0.294** | 0.054 | **0.804** | 0.234 | 0.159 |
| C_ledger | 0.349 | 0.036 | 0.752 | **0.140** | **0.124** |

**The main finding is the trade, not the win over A.** The ledger disciplines beat a naive
memory on every preregistered measure, and that part was expected. The more informative result
is the comparison between B and C.

Section X's post-exposure rule, implemented literally, discounts *all* support that arrives after
a claim was shown, true or false. Doing so cuts the probability left on falsely shown claims from
0.23 to 0.14. It costs 0.056 Brier and 5 points of accuracy, because most shown claims are true
and their real confirmation is discounted too.

The essay presents marking post-exposure evidence as a pure gain. In this simulation it is a
trade. Which side of it is right depends on how much a wrong claim the person has been shown
costs, compared with general accuracy. The essay does not say.

## Ablations (Brier score of C minus one discipline, minus C's)

| Removed | Δ Brier (95% CI) | What else moved |
|---|---|---|
| root counting | +0.032 (+0.028, +0.037) | confident and wrong after change doubles (0.12 → 0.25) |
| temporal model | +0.056 (+0.052, +0.060) | ECE 0.036 → 0.092; the largest single effect |
| provenance (summaries and retrievals counted as evidence) | +0.005 (−0.004, +0.013) | P(false shown claim) 0.14 → 0.47 |
| append-only disputes | +0.027 (+0.023, +0.030) | |

Removing the provenance discipline barely moves average Brier, and its interval includes zero.
But it more than triples the probability held on claims that were shown falsely. The archive
citing itself hurts most exactly where the essay says it does: on claims that have been shown,
retrieved and summarized. Averaged over everything else, it is nearly invisible.

## Sensitivity sweep (300 sweep persons per setting, dev temperatures)

| Setting | Brier B → C | P(false shown) B → C |
|---|---|---|
| p_conform_behavior = 0 | 0.287 → 0.352 | 0.181 → 0.122 |
| p_conform_behavior = 0.3 | 0.292 → 0.354 | 0.199 → 0.124 |
| p_conform_behavior = 0.6 | 0.304 → 0.362 | 0.213 → 0.122 |
| p_conform_behavior = 0.9 | 0.312 → 0.363 | 0.243 → 0.124 |
| p_conform_truth = 0 | 0.306 → 0.356 | 0.215 → 0.125 |
| p_conform_truth = 0.5 | 0.299 → 0.383 | 0.220 → 0.130 |
| reliability_spread = 0 | 0.292 → 0.359 | 0.207 → 0.120 |
| reliability_spread = 0.25 | 0.300 → 0.364 | 0.228 → 0.129 |

Against the two predicted losses:
- **Genuine change after being shown (`p_conform_truth` = 0.5).** C's Brier cost grows from about
  0.05 to 0.084. **The prediction held.** When being shown a claim often makes it true, discounting
  post-exposure evidence throws away real signal.
- **No behavioral conformity (`p_conform_behavior` = 0).** The prediction was that C's advantage
  on falsely shown claims would shrink toward zero. **It did not.** The advantage fell from
  0.09–0.12 to 0.06 but stayed clearly positive.

  My explanation, which I have not tested: a false claim is shown because noise made it the
  plurality, and the same noise keeps producing support for it after exposure. Discounting that
  support helps whether or not the person conforms. So the discount is partly a correction for
  noisy plurality rather than only for the reflexive loop. That is a different mechanism from the
  one the essay names.

## Reported by construction, not tested

- **Confident claims resting on summaries.** The ledger arms show 0 by definition. A shows
  17,750 claim-checkpoints, and C without provenance shows 17,041.
- **Retrieval frequency against evidence.** For 4,581 of 6,058 retrieved claims (76%), the claim
  was retrieved more times than it had independent episodes of evidence. The ledger reports this
  difference; it never counts retrievals.
- **Disputed claims later supported.** 43% of claims the person disputed (n = 2,101) were true at
  day 720. Overwriting on dispute would have erased them. Appending disputes instead of
  overwriting is worth 0.027 Brier (ablation above).

## What this does not show

- That real people conform, drift, dispute or get misreported at these rates. Every one of those
  rates is a parameter I chose.
- That 0.25 is the right post-exposure weight. It was set a priori and not tuned. A weight that
  decays with time since exposure might keep most of H2's gain at less of H4's cost. That was not
  tested, and testing it now would mean a new preregistration and a new held-out range.
- Anything about exposure in proportion to dependence. That module is unit-tested
  (`tests/test_exposure.py`) but was not evaluated here.
- Anything about language models. Whether a real summarizer launders provenance is Stage 2's
  question.
