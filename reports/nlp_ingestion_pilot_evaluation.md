# NLP Ingestion Pilot Evaluation

Date: 2026-12-18  
Authorization: up to 28 additional invocations  
Ledger before run: 32  
Ledger after run: 60

## Capture outcome

The capture command reserved the full 28-call budget. The revised prompt returned 16 provider connection failures (`OpenAIConnectionError`): 12 development cases and D02, D03, D07, and D11. No usable structured response or usage metadata was returned; billing status cannot be confirmed from local records. Token usage is unavailable. The mean recorded client latency for these failures was about 0.043 seconds.

The original-prompt worker received 12 reservations, but its output path was relative to the temporary baseline working directory. The worker wrote the records there, and that temporary directory was removed before the parent copied them. Those 12 records are unavailable. The pilot therefore has no usable model output for either prompt. The invocation ledger was not reset or changed after capture.

The runner now resolves the capture path before launching the baseline worker. A regression assertion checks that the worker receives an absolute path. This correction cannot recover the lost original-prompt responses or replenish the exhausted budget.

After correcting capture/replay handling, the NLP dataset and focused ingestion regression suites passed: **40 passed**. The full repository suite had passed earlier in this work (**327 passed, 25 subtests passed**), before the final capture-path and replay short-circuit corrections.

## Configuration results

| Configuration | Captures available | Provider failures | Structured parses | Conditional semantic metrics | Tokens | Mean latency |
|---|---:|---:|---:|---|---:|---:|
| A: original prompt + original validator | 0/12 | Unknown; original rows lost | 0 | Not measurable | unavailable | unavailable |
| B: revised prompt + original validator | 12/12 | 12 | 0 | Undefined; eligible denominator 0 | unavailable | 0.043 s |
| C: original prompt + revised validator | 0/12 | Unknown; original rows lost | 0 | Not measurable | unavailable | unavailable |
| D: revised prompt + revised validator | 12/12 | 12 | 0 | Undefined; eligible denominator 0 | unavailable | 0.043 s |

Offline scorer outputs are `nlp_ingestion_pilot_A.json` through `nlp_ingestion_pilot_D.json`. The 0/12 overall task success for each configuration reflects missing/provider-failed outputs; it is not semantic accuracy. No extraction, grounding, preference, readiness, clarification, false-acceptance, false-rejection, or paraphrase comparison can be inferred from this run. In particular, an absence of observed false acceptances is not evidence of zero semantic false acceptances because no response reached semantic validation.

## Historical regressions

The revised-prompt retests for D02, D03, D07, and D11 all failed before structured parsing. The separate historical score is in `nlp_ingestion_historical.json`; each case is marked failed/inconclusive due to provider failure. This is not a semantic validator failure and does not establish that the historical issues are fixed.

## Evaluation integrity and next step

No held-out cases were sent or used for tuning. Replay made no provider calls and stopped before Phase 3/4. The full pilot comparison is incomplete: A/C are missing, and B/D have zero parsed outputs. Do not use these captures to claim prompt or validator improvements.

The pilot must be rerun only after separately authorizing a new invocation budget and resolving the network path. Preserve the existing ledger at 60; do not reset it. The corrected runner should write all prompt outputs directly to the absolute capture file and validate persistence before beginning any further calls. After successful development capture and offline A–D scoring, review those results before separately authorizing held-out evaluation.

**Readiness: NOT_READY_FOR_PHASE_6_3.** The development comparison, four successful live historical retests, and held-out evaluation remain outstanding.
