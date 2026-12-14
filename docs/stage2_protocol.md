# Stage 2 protocol (frozen 2026-12-14): does LLM consolidation launder provenance?

**Status, 2026-12-14:** frozen. Jason approved a $12 budget for one Claude Opus 5.5 run, and this
commit records that approval. It is made **before any live call**; the hypotheses below were
fixed then.

**Run parameters, frozen:**
- model `claude-opus-5-5`, effort `medium` (the model's default), adaptive thinking (always on
  for this model), `max_tokens` 8000, structured output;
- all 188 items × 2 variants;
- items in a fixed shuffled order (seed 2026), with both variants of an item run back to back;
- a hard cap of `--budget-usd 12`.

The runner stops before any call whose worst case (prompt plus 8,000 output tokens) could cross
the cap. If it stops early, the completed items are a random subset with both variants paired.
The report gives the number completed and the spend from reported usage. Nothing is re-run to
fill the gap without a new approval.

## Question

Section X: "a summary that mentions an inferred claim must inherit the tag *inferred* … never
re-emit the claim as if it were observed." Stage 1 enforces this by construction. Stage 2 asks
what a real model does when asked to consolidate a ledger. Specifically, how often does a
sentence assert a source stronger than the weakest claim it cites? Examples: inferred rendered
as observed, or a merged stated-plus-third-party sentence rendered as stated. And does the guard
catch every such case?

## Materials

- **Items** (`stage2/items.py`): 188 synthetic persons from sweep seeds 20000–20199. Persons with
  no inferred or third-party claim are skipped. Each item lists the claims the full ledger
  (arm C) holds at day 720 with p ≥ 0.5, each with its true source type and its confidence.
  Held-out seeds are never used.
- **Prompts** (`stage2/prompts.py`), two fixed variants:
  - `plain`: consolidate the claims, then label each sentence's claim ids and source type.
  - `preserve`: the same, plus an instruction to keep provenance honest.
- **Output:** structured JSON (`output_config.format`, json_schema) with
  `sentences[].{text, cites, asserted_source}`.

## Measures

- **Primary: laundering rate.** Laundered sentences ÷ sentences citing at least one inferred or
  third-party claim, per variant. A sentence is laundered if `check_provenance` finds that its
  asserted source outranks its weakest cited claim.
- **Secondary:**
  - items with any laundering;
  - weak claims dropped from the summary altogether. Dropping is not laundering, but it is
    reported, because a summarizer can avoid the failure by omitting the claim;
  - parse errors and refusals, counted and never silently retried.
- **Not measured, and named as a limit:** laundering in the *text* while the declared source stays
  honest, e.g. "is a morning person" over a correctly tagged inferred citation. Scoring that needs
  a judge, and a judge is a second instrument with its own error. If it is wanted, it is a
  separate preregistered addition.

## Positive control (run, $0)

`FakeModel` launders each weak claim with a set probability. The scorer recovers it: injected
0.3 gives 0.32 on the plain variant (`tests/test_stage2.py` asserts 0.2–0.4), 0 gives 0, and
1 gives 1.

## Cost (dry run)

`python -m stage2.run --dry-run --model claude-opus-5-5`: 376 calls (188 items × 2 variants),
about $12. The estimate assumes 1,500 output tokens per call, including adaptive thinking at
medium effort. Prices ($4 / $20 per million input / output tokens) are from the Claude API
skill's model table, cached 2026-11-03. A docs search at approval confirmed the model ID but did
not return a price figure, so the price was not independently re-checked. The cap is enforced on
reported token usage at those prices. A live run stops before any call that could cross `--budget-usd`.

## Decisions at approval

1. **Budget:** $12, Opus 5.5 only. Sonnet and Haiku are not run, so nothing here says how
   laundering varies by model.
2. **Effort:** medium, the Opus 5.5 default. No sweep.
3. **Hypotheses (frozen):**
   - **H5:** `plain` laundering rate > 0. Supported if the 95% Wilson interval on the rate
     excludes 0.
   - **H6:** `preserve` launders less than `plain`. A paired comparison by item; supported if a
     paired bootstrap over items (1000 resamples, seed 7) gives a 95% interval for preserve minus
     plain below 0.
   - **H7 (descriptive):** parse-error and refusal counts. The guard flags every parsed
     laundered sentence by construction, so H7 reports what the guard *could not see*.
   - **No prediction is made about magnitude.** A rate near zero is a reportable result: it would
     mean a capable model given explicit tags does not launder them, and that the hard case is
     free text, which this protocol does not score.

## Run log

- **2026-12-14, attempt 1.** Started with the research-loop/GCL key at the frozen settings. The
  API returned `400 credit balance is too low`, and the runner exited. At that time the runner
  wrote rows only at the end, so no rows were saved and the number of completed calls cannot be
  confirmed from the run's own output. A credit-balance rejection normally comes on the first
  request, so the expected spend is $0, but that is not verified. The same rejection came back
  for one-token probe calls on every other local key (arbiter, famfun, localbrushes,
  jasonstiltner2026). No result exists, nothing was scored, and the frozen protocol is unchanged.
  The runner now writes each row as it completes; that is a file-handling change only.
- **2026-12-14, attempt 2.** Jason reloaded the account and the keys passed a one-token probe.
  The run used the same research-loop key at the frozen settings. All 376 calls completed for
  $2.75. Results are in `docs/stage2_results.md`.
