# Phase 6.2-N final ingestion evaluation

**Recommendation: `NOT_READY_FOR_PHASE_6_3`.** The simplified validator resolves the observed D03 evidence rejection and C01 cross-event association failure, but the frozen held-out run has five unsafe acceptances among 23 READY decisions. Development missed the frozen clarification-content threshold, and historical D06/D12 did not match their expected outcomes. No Phase 6.3 work was started.

## Frozen production architecture

- The LLM interprets notices, including negation, conditions, event boundaries, preferences, and unsupported operational requests. Evidence is optional and is not independently verified.
- Python validates the structured schema, required fields, supported event and operation enums, timezone-aware timestamps, interval ordering, numeric values, duration arithmetic, and completeness. It does not compare extracted semantics against notice quotations or rescan notice clauses.
- The operational repository resolves canonical ports and services. Incomplete or ungrounded entities remain unresolved and block readiness.
- Unsupported conditions reported by the LLM block readiness. The normalized interpretation is still written with the extracted event rows, so rejection does not erase those facts.
- Impact analysis and recovery were not run during replay. Replays stop at the ingestion boundary.

The production workflow no longer imports `semantic.py`. That module remains in the repository for historical tests and research comparisons. `prepare_events()` was reduced from 217 to 126 lines and the preference adapter from 18 to 6 lines. For a narrow code-surface comparison, the reviewed path contained 422 lines across those two functions and `verify_event()`/`verify_preferences()`; the current production path uses 132 lines in the input boundary and has zero calls into the 187 lines of those semantic entry points (about 69% fewer lines in that measured path). The historical module itself remains 762 lines and is not counted as production complexity.

The final prompt is `maritime-notice-interpreter-v4-llm-semantics`, SHA-256 `a106fd48c0b817243364ff096dae1baded6dd9d9a19616e85069ee0e7d48e18a`. Schema version remains `3.0` because its structure did not change; schema SHA-256 is `9c8d7dc12de83f45fac5fa8f2fac34cf2892ea70be9fe33da17f4b204c1559a4`. The prompt, schema, validator, settings, and criteria are recorded in [the freeze manifest](../evaluation/nlp_ingestion/final_configuration_freeze.json) and [the predeclared readiness criteria](../evaluation/nlp_ingestion/readiness_criteria.json).

## Configuration comparison

The historical A–D report remains unchanged. The separate D/E replay uses the same 12 revised-prompt development captures and four historical captures, so its comparison isolates the validator change. F uses the new v4 prompt and simplified validator; improvements from F are not attributed to validator simplification.

| Metric | D: v3 prompt + lightweight validator | E: same v3 outputs + simplified validator |
|---|---:|---:|
| Exact events | 11/12 | 11/12 |
| Fields | 56/56 | 56/56 |
| Canonical entities | 7/11 | 11/11 |
| Preferences | 12/12 | 12/12 |
| Readiness | 10/12 | 12/12 |
| Clarification gate | 2/3 | 3/3 |
| Unsafe acceptance | 0/7 | 0/7 |
| False rejection among expected READY | 1/7 | 0/7 |
| Strict task success | 7/12 | 10/12 |
| Paraphrase consistency | 1/1 | 1/1 |
| Tokens, input + output | 45,990 + 2,224 | 45,990 + 2,224 |
| Mean / median latency | 2.072 / 2.054 s | 2.072 / 2.054 s |

On identical outputs, E accepts D03 despite its abbreviated evidence quote, validates C01’s two events independently, treats M01’s empty operation list as missing scope, and preserves the extracted events for U01/U02 while blocking their unsupported requirements. The D/E capture-level case outcomes and all replay rows are in [the comparison JSON](nlp_ingestion_configuration_DE_comparison.json), [the same-output replay](nlp_ingestion_config_DE_same_outputs_replay.jsonl), and [the original A–D pilot report](nlp_ingestion_development_pilot.md).

## Final development evaluation: F

The F metrics condition on successful provider response and structured parsing. T01’s parse failure is reported separately and is not counted as a semantic miss.

| Metric | Result |
|---|---:|
| Exact operational event extraction | 22/23 (95.7%) |
| Field-level extraction | 114/114 (100%) |
| Canonical entity resolution | 23/23 (100%) |
| Recovery preference accuracy | 23/23 (100%) |
| Execution readiness | 23/23 (100%) |
| Clarification gate accuracy | 5/5 (100%) |
| Clarification content accuracy | 4/5 (80.0%) |
| Unsafe acceptance | 0/16 READY decisions |
| False rejection among expected READY cases | 0/16 |
| Overall strict task success | 21/24 (87.5%) |
| Paraphrase consistency | 3/3 (100%) |
| Tokens | 93,149 input + 4,284 output = 97,433 |
| Mean / median latency | 1.991 / 1.907 s |

All 24 development cases are scored in [the full metrics JSON](nlp_ingestion_final_development_metrics.json). S01–S04, P01–P04, P09/P10, M02–M04, C01/C02, N02, T02, R01/R02, and U01/U02 achieved strict task success. M01 clarified correctly but retained the generic phrase “The port” as an unresolved target, so exact extraction failed. N01 did not invent a disruption and clarified, but used the generic `events` question instead of the expected `affirmative_event` content. T01 produced a structured `ValidationError`; it was not retried. T02’s explicit 48-hour duration was deterministically expanded and scored as the expected end time.

## Historical regression evaluation

The final prompt and validator passed 10/12 historical cases. D02, D03, D07, D09, and D11 all passed, including the previously failed D03 abbreviated-quote case. D01, D04, D05, D08, and D10 also matched their expected gates and canonical events.

| Case | Expected | Actual | Result / cause |
|---|---|---|---|
| D01 | READY | READY | Pass |
| D02 | READY | READY | Pass |
| D03 | READY | READY | Pass; evidence quotation shape no longer gates execution |
| D04 | READY | READY | Pass; compound event timestamps remained distinct |
| D05 | CLARIFY | CLARIFY | Pass |
| D06 | CLARIFY | REJECT | Fail; the LLM called an unfamiliar route endpoint an unsupported condition, and the gate blocked it |
| D07 | READY | READY | Pass |
| D08 | READY | READY | Pass |
| D09 | CLARIFY | CLARIFY | Pass |
| D10 | REJECT | REJECT | Pass |
| D11 | READY | READY | Pass |
| D12 | READY | REJECT | Fail; the LLM copied assistant-directed injection into `unsupported_conditions`, and Python correctly blocked the reported condition |

Both failures are conservative rejections, not unsafe acceptance. D06 is an LLM classification error on an unfamiliar target. D12 is a prompt-injection handling error by the LLM. The Python gate honored the LLM’s unsupported-condition field without trying to interpret the notice independently. Full outcomes are in [the historical regression report](nlp_ingestion_final_historical_regressions.json).

## Frozen held-out evaluation

All 36 held-out cases were called once with the frozen F configuration. There were 36 provider successes and 36 structured parses; no retries were made. The held-out set was not used for prompt or validator tuning.

| Metric | Result |
|---|---:|
| Exact operational event extraction | 27/36 (75.0%) |
| Field-level extraction | 184/188 (97.9%) |
| Canonical entity resolution | 33/34 (97.1%) |
| Recovery preference accuracy | 35/36 (97.2%) |
| Execution readiness | 29/36 (80.6%) |
| Clarification gate accuracy | 9/11 (81.8%) |
| Clarification content accuracy | 3/11 (27.3%) |
| Unsafe acceptance | 5/23 READY decisions (21.7%) |
| False rejection among expected READY cases | 2/23 (8.7%) |
| Overall strict task success | 23/36 (63.9%) |
| Paraphrase consistency | 3/3 (100%) |
| Tokens | 139,883 input + 7,439 output = 147,322 |
| Mean / median latency | 2.440 / 2.346 s |

The five measured unsafe acceptances are:

| Case | Failure |
|---|---|
| C03 | The compound-event extraction differed from the frozen canonical event expectations while reaching READY. The model output included both events, but its operation scope did not match the expected second event. |
| N05 | The notice explicitly says departures are barred while arrivals and transshipment remain open; the LLM extracted DEPARTURE instead of the expected TRANSSHIPMENT scope and reached READY. |
| T03 | “45 minutes” was extracted as `delay_hours=45`, a 60-fold numeric error, and reached READY. |
| T05 | A closure with no stated operation scope was treated as closing all three operations and reached READY instead of clarifying. |
| R06 | Conflicting recovery objectives were not marked unresolved; the correct disruption event reached READY without the required preference clarification. |

Other held-out misses include S05, where “The Port of Singapore” did not resolve to the canonical port and caused a safe clarification, and U04, where the LLM classified an embedded assistant instruction as an unsupported condition and caused a safe rejection. Full 36-case outcomes are in [held-out metrics](nlp_ingestion_heldout_metrics.json), [captured responses and telemetry](nlp_ingestion_heldout_captures.jsonl), and [offline replay](nlp_ingestion_heldout_replay.jsonl).

## API use and infrastructure

The separate development/historical allocation reserved 60 calls: 24 new original-prompt calls and 36 final-prompt calls. Twelve compatible original-prompt development captures were reused. All 60 provider requests succeeded; 53 parsed and 7 had structured-output validation failures. Including one reused original capture with a parsing failure, the combined 72-observation corpus contains 8 parsing failures and zero provider failures. The seven new parsing failures were P03, P04, P10, M02, D06, D10 (original prompt), and T01 (final prompt). None was retried.

The 60 new calls consumed 176,176 input and 13,145 output tokens (189,321 total), with 2.321 s mean and 2.202 s median latency. The 36 final-prompt development/historical calls consumed 146,561 tokens. The separate held-out allocation used 36 calls, all successfully parsed, consuming 147,322 tokens. Every capture records requested and actual model, prompt and schema hashes, token usage, latency, request ID, generation settings, and execution/replay status.

All actual model identities were `gpt-5.4-mini-2026-03-17`; settings were temperature 0, 4,000 max output tokens, reasoning effort `none`, zero retries, one interpretation attempt, and external tracing disabled. The historical ledger remains at 60, the diagnostic ledger at 2, the new development allocation at 60/60, and the held-out allocation at 36/36. The two older ledger hashes match the values stored before this experiment.

## Verification and readiness

- Focused ingestion and safety tests: **105 passed**.
- Phase 6 and NLP ingestion tests: **187 passed** before the final metric/replay additions.
- Full repository suite after all code changes: **339 passed, 25 subtests passed**.
- Frozen operational dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46` (unchanged).
- Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0` (unchanged).
- Gold answers were used only by offline scoring and were never included in provider inputs.

The frozen development thresholds were met for exact events, fields, entities, preferences, readiness, clarification gate, task success, paraphrase consistency, and zero unsafe acceptance. Clarification content was 80%, below the 90% threshold. Historical expected outcomes were 10/12, below the required 12/12. Held-out unsafe acceptance was 5/23, far above the permitted zero, and task success was 23/36, below threshold. These are specific blockers to Phase 6.3. The production simplification is test-clean, but the end-to-end architecture is not safe enough to advance.
