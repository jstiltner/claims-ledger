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
  The guard has since been changed to per-citation provenance (see "After Stage 2" below).

## What this claims

1. The ledger implements Section X's properties as checked invariants
   (`tests/`, 53 tests):
   - claims as first-class objects with source type, timestamps, evidence pointers and dispute
     history;
   - consolidation that cannot upgrade a source, checked per citation;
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
2. **That 0.25 is the right post-exposure weight.** It was set a priori and not tuned. A
   discount limited to a window after exposure was tested in Stage 3; a smooth decay was not.
3. **That the discount only corrects for the reflexive loop.** The predicted loss at zero
   behavioral conformity did not appear; the advantage shrank but stayed positive. Stage 3
   tested why: with no loop at all, the discount still helps, consistent with it also
   correcting noisy pluralities (in simulation).
4. **Anything about free-text summaries without source labels**, other models, other prompts, or
   real people's data. Stage 2 used one model at one effort level, on synthetic items that came
   with their labels.
5. **That exposure in proportion to dependence was evaluated.** It is unit-tested only.

## Reproducing

| Command | Cost | What it does |
|---|---|---|
| `make test` | free | 53 unit and property tests, including the Stage 2 positive control against a fake model and a re-score of the committed Stage 2 outputs |
| `make verify` | free | re-derives the frozen Stage 1 digest (parameters, seeds and source hashes) and the ruleset digest; since the code moved on, it does this from a checkout of the `stage1-v1` tag |
| `git checkout stage1-v1 && python -m sim.run --split heldout --sweep` | free, ~4 min | re-derives Stage 1 from its tag; CI does this weekly and compares the result to the committed JSON |
| `python -m stage2.run --fake 0.3` | free | Stage 2 pipeline against a fake model that launders 30% (positive control) |
| `python -m stage2.run --live --model claude-opus-5-5 --budget-usd 12` | about $3 | a new Stage 2 run. **This is not a reproduction:** model outputs vary. |
| `git checkout stage3-v1 && python -m sim.stage3` | free, ~5 min | re-derives Stage 3; CI does this weekly |
| `make claims` | free | checks that the numbers in this README match the committed results |

Python 3.11+. `pip install -e ".[dev]"`, plus `".[stage2]"` for live runs.

## Order of events (git history)

| Commit | What |
|---|---|
| `8308a8a` | ledger, simulator and Stage 1 preregistration, before held-out |
| `2ca63d8` | Stage 1 held-out results (tag `stage1-v1`) |
| `8ea7af5` | Stage 2 protocol frozen at the approved budget, before any live call |
| `4846dcc` | Stage 2 analysis script, before any result was read |
| `d395230` | failed Stage 2 attempt 1 (no credits) recorded |
| `d731d56` | Stage 2 results (tag `stage2-v1`) |
| `f92b3cf` | per-citation provenance; nothing published moved |
| `41a3180` | Stage 2b harness and draft protocol (not run) |
| `4bdafcc` | Stage 3 preregistration and freeze, before held-out |
| (this) | Stage 3 results (tag `stage3-v1`) |

## After Stage 2: per-citation provenance

Stage 2's eight flagged sentences were honest prose under one sentence-level label that could not
describe a sentence mixing two sources. So the guard now takes a source per citation:
`SummarySentence.citations[].{claim_id, asserted_source}`, and a citation fails if it asserts more
than its own claim's source. The old shape still parses, as one label applied to every citation.
Two checks show nothing published moved:

- re-scoring the committed Stage 2 outputs with the new guard gives exactly 8/300 and 0/309
  (`tests/test_stage2.py`);
- re-deriving all of Stage 1 on the new code reproduces the committed held-out results: all 353
  values match, and only the digest field, which hashes the source, differs.

Stage 1's frozen digest hashes the source, so it no longer matches the working tree. That is
expected; `make verify` checks it at the tag instead. Whether the per-citation schema removes the
eight cases with a real model has not been tested. That is H10 of Stage 2b, which also asks the
harder question, whether a model launders in free text from untagged material. Its protocol is
drafted in `docs/stage2b_protocol.md` and has not been run.

## Stage 3: a discount that ends

Stage 1's trade, re-run with the post-exposure discount limited to a window after each exposure
(preregistered in `4bdafcc`, results in `docs/stage3_results.md`, 1,000 new held-out persons):

- **A window turns the trade into a dial.** With a 120-day window, a ledger keeps 78% of the
  full discount's gain on falsely shown claims and recovers 0.042 of its 0.056 Brier cost. A
  30-day window matches no discount on Brier (0.299) and still lowers false-shown probability
  from 0.226 to 0.199. The 120-day window equals the simulated world's conformity window by
  construction, so treat it as an upper bound. Mismatched windows keep the same ordering.
- **The discount does more than the essay says.** With the reflexive loop switched off
  entirely, it still lowers false-shown probability, from 0.180 to 0.130. That supports Stage 1's
  untested explanation: it also corrects noisy pluralities.

Same limits as Stage 1: a simulated world I wrote, and nothing about real people.

## Layout

- `src/claims_ledger/`: the ledger. Events, store, projection, consolidation guard, exposure,
  metrics, and a versioned ruleset.
- `sim/`: the simulated world and the Stage 1 runner.
- `stage2/`: items, prompts, model adapters, the runner and the frozen analysis.
- `stage2b/`: free-text items, the blind judge and its control set, scoring, runner and analysis
  (draft protocol; not run).
- `docs/`: preregistration, protocol and results.
- `results/`: dated result files.
- `frozen/`: the Stage 1 digest.

The semantics of "count independent episodes, not observations" and "keep post-exposure evidence
apart" come from the essay's in-page mirror (jstiltner/interactive-mirror). The event-sourcing
patterns come from Aegis, copied as patterns, not imported.

Code: MIT. Data: CC BY 4.0. Every subject is synthetic.
