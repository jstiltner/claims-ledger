# claims-ledger

**A model of a person as claims with provenance.** This is Section X of
["The Archive That Cites Itself"](https://jasonstiltner.com/writing/archive-that-cites-itself/#section-x),
built and tested. It was tested in two ways: in a simulation (Stage 1) and in one experiment with
a real language model (Stage 2).

The two headline results:
- **Stage 1 (simulation).** The disciplines Section X proposes beat a naive memory on every
  preregistered measure. One of them, marking evidence that arrived after the person was shown a
  claim, turned out to be a trade rather than a pure gain. It cuts the probability left on
  falsely shown claims from **0.23 to 0.14**, and it costs **0.056 Brier**, because true claims
  that were shown get discounted too.
- **Stage 2 (real model).** Asked to consolidate a ledger whose claims carry source labels, Claude
  Opus 5.5 upgraded a weaker source in **8 of 300** sentences (2.7%). With an instruction to keep
  provenance honest, it did so in **0 of 309**. All 8 merged two sources under one sentence-level
  label, and in 7 of them the text still attributed the weaker source. That points to a flaw in
  this design rather than in the model: provenance needs to be per citation, not per sentence.

## What this claims

1. The ledger implements Section X's properties as checked invariants
   (`tests/`, 32 tests):
   - claims as first-class objects with source type, timestamps, evidence pointers and dispute
     history;
   - consolidation that cannot upgrade a source;
   - disputes stored, not resolved;
   - post-exposure evidence tagged;
   - temporal validity by kind of claim;
   - dependence-gated exposure with a three-claim budget;
   - a hash-chained, append-only log.
2. **Stage 1:** under the simulated world in `sim/world.py`, run once on 1,000 held-out persons
   after the preregistration was committed:
   - C beats A on ECE (−0.018) and Brier score (−0.052);
   - C holds less probability than B on falsely shown claims (−0.094);
   - C is less often confident and wrong after a change than A (−0.318);
   - C is worse than B on Brier score (+0.056), as predicted.

   Every interval excludes zero (`docs/stage1_results.md`).
3. **Stage 2:** the laundering rates above, at the frozen protocol, for $2.75
   (`docs/stage2_results.md`).

## What this does not claim

1. **That people behave like the simulation.** I wrote both the simulated world and the memory
   system. Conformity, drift, dispute and misreporting rates are all parameters I chose.
   Stage 1 shows the design does what it was built to do under the essay's assumptions.
2. **That 0.25 is the right post-exposure weight.** It was set a priori and not tuned. A weight
   that decays after exposure was not tested.
3. **That the discount only corrects for the reflexive loop.** The predicted loss at zero
   behavioral conformity did not appear; the advantage shrank but stayed positive. The likely
   reason, untested, is that the discount also corrects for noisy pluralities.
4. **Anything about free-text summaries without source labels**, other models, other prompts, or
   real people's data. Stage 2 used one model at one effort level, on synthetic items that came
   with their labels.
5. **That exposure in proportion to dependence was evaluated.** It is unit-tested only.

## Reproducing

| Command | Cost | What it does |
|---|---|---|
| `make test` | free | 32 unit and property tests, including the Stage 2 positive control against a fake model |
| `make verify` | free | re-derives the frozen Stage 1 digest (parameters, seeds and source hashes) and the ruleset digest |
| `python -m sim.run --split heldout --sweep` | free, ~4 min | re-derives Stage 1; CI does this weekly and compares the result to the committed JSON |
| `python -m stage2.run --fake 0.3` | free | Stage 2 pipeline against a fake model that launders 30% (positive control) |
| `python -m stage2.run --live --model claude-opus-5-5 --budget-usd 12` | about $3 | a new Stage 2 run. **This is not a reproduction:** model outputs vary. |
| `make claims` | free | checks that the numbers in this README match the committed results |

Python 3.11+. `pip install -e ".[dev]"`, plus `".[stage2]"` for live runs.

## Order of events (git history)

| Commit | What |
|---|---|
| `8308a8a` | ledger, simulator and Stage 1 preregistration, before held-out |
| `2ca63d8` | Stage 1 held-out results |
| `8ea7af5` | Stage 2 protocol frozen at the approved budget, before any live call |
| `4846dcc` | Stage 2 analysis script, before any result was read |
| `d395230` | failed Stage 2 attempt 1 (no credits) recorded |
| `d731d56` | Stage 2 results |

## Layout

- `src/claims_ledger/`: the ledger. Events, store, projection, consolidation guard, exposure,
  metrics, and a versioned ruleset.
- `sim/`: the simulated world and the Stage 1 runner.
- `stage2/`: items, prompts, model adapters, the runner and the frozen analysis.
- `docs/`: preregistration, protocol and results.
- `results/`: dated result files.
- `frozen/`: the Stage 1 digest.

The semantics of "count independent episodes, not observations" and "keep post-exposure evidence
apart" come from the essay's in-page mirror (jstiltner/interactive-mirror). The event-sourcing
patterns come from Aegis, copied as patterns, not imported.

Code: MIT. Data: CC BY 4.0. Every subject is synthetic.
