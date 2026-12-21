# Final architecture and evaluation addendum (2026-12-21)

The final simplified implementation, development and historical results, frozen 36-case evaluation, API usage, and readiness decision are in [the final evaluation report](../reports/nlp_ingestion_final_evaluation.md). This addendum supersedes the earlier implementation status and readiness conclusion below; the prior sections are retained as the historical pilot record.

---

# Phase 6.2-N — Final Ingestion Optimization and Evaluation Preparation

## 1. Baseline and implementation status

Work is on the existing `phase6-agent-dev` branch at starting HEAD `56b1a8e8f6d785e2204ee9454daf503a1e0b6b77`. The preservation point used for original prompt and validator replay is the valid repository commit `dc595c0339ee58651182929837f0ebd25a4e956a`. The longer baseline identifier in the task text does not resolve as a Git object; the valid commit above is the matching existing historical baseline. No branch or commit was created.

At that baseline, the prompt version was `maritime-notice-interpreter-v2r-semantic-evidence` (SHA-256 `72fffc4c49fffe8c3828aadc6b29bc58c17a4062dfe343962d80a6a4baada8bf`) and the structured schema version was `3.0`. Schema structure remains compatible; the revised version improves Pydantic field descriptions. The prior reviewed Phase 6 verification report recorded 32 cumulative live invocations. The ledger remains at 32; this implementation made no paid model calls.

The revised prompt is `maritime-notice-interpreter-v3-natural-language` (SHA-256 `424325aed066a8189035ec53fb2bcb8f40d49e49969c65a7433fdc54cbe8489f`), schema version `3.0`. Prompt version and hash remain in model-call telemetry.

## 2. Architecture and validator changes

The production path is structured extraction → Pydantic parsing → lightweight evidence and objective checks → exact Knowledge Graph/repository entity resolution → canonical event readiness gate → Phase 3/4 only when ready. Incomplete facts stay in the interpretation and unresolved fields. No autonomous investigation loop was added.

The validator changes are:

- Removed coordinated-event splitting based on event-type vocabulary. Clause boundaries now use punctuation and hard separators. Evidence from separate clauses cannot be mixed within one event.
- Reduced `_event_kind()` to a small set of clear contradiction cues. `_verify_event_type()` accepts unfamiliar affirmative wording when it is supported by exact, event-scoped quotation and has no clear conflict or explicit negation. It still rejects unsupported types and blocks recognized contradictory types.
- Reduced operation parsing to explicit operation nouns and clear open/excluded constructions. When no known operation noun appears, a model-extracted operation list is not rejected solely for unfamiliar wording. The candidate still must satisfy the canonical operation enum and required-scope gate.
- Removed whole-notice preference scanning and keyword-based compound-event counting. Preferences are checked against their own evidence; numerical amounts and timestamps are checked deterministically. Known explicit conflicting objectives and negated numeric requests still clarify or fail.
- Removed the requirement that every preference quotation appear in every condition. Each verified preference quotation is removed independently, including when it removes the whole condition. Short procedural instruction fragments are filtered while any adjacent operational condition remains fail-closed.
- Exact quotations remain required and must occur in the notice. Unique incorrect or absent offsets can be repaired from the exact quote. Ambiguous repeated quotations and cross-clause evidence are not silently assigned.
- Preserved canonical exact ID/name resolution, unique service endpoint resolution, conflicting-identifier detection, temporal ordering, timezone checks, duration arithmetic, required fields, supported types, numeric consistency, unsupported-condition blocking, and the no-Phase-3/4-on-unresolved rule.

For each simplified rule, the replacement safeguard and regression are as follows:

| Simplified rule and prior purpose | Replacement safeguard | Regression coverage |
|---|---|---|
| Large event keyword classifier rejected unfamiliar event paraphrases | Supported event enum, exact event-scoped evidence, clear contradiction and negation guards | Four port-departure paraphrases; all nine prompt examples; wrong-type and negation tests |
| Large operation vocabulary attempted to infer all scope | Schema enum, required scope, recognized explicit exclusions and deterministic scenario validation | Departure-ban paraphrases; opposite open/closed operations; required-scope tests |
| Clause and coordinated-target counting looked for omitted compound events | Cross-clause evidence rejection and canonical entity mention coverage create clarification for omitted known entities | Two-service and service-plus-port omission tests |
| Full-notice preference detector tried to recover omitted preference fields | Extracted preferences retain exact evidence; objective conflicts, number/currency/time values and policy limits remain checked | Preference evidence, conflicting objective, numeric consistency, unfamiliar objective wording |
| Preference-quote filtering expected every quote in each condition | Independently strip verified quotations; retain non-preference remainder and genuine unsupported condition | Empty remainder, independent preference quotes, mixed prompt-injection/unsupported-condition tests |

## 3. Prompt and examples

The prompt defines `PORT_CLOSURE`, `SERVICE_SUSPENSION`, `SERVICE_DELAY`, `ARRIVAL`, `DEPARTURE`, `TRANSSHIPMENT`, and service `DEPARTURE_WINDOW`. It distinguishes disruption interval, disruption duration, and additional service delay; tells the model to extract rather than calculate or infer; and defines missing, ambiguous, unsupported, negated, and conditional facts. It has nine concise examples covering complete events, paraphrase, suspension, delay, missing facts, compound events, exclusions, unsupported conditions, and prompt injection.

All nine examples parse against the actual Pydantic schema, use quotations present in their notices, and run through the offline `MaritimeAgent` validation boundary. Eight reach their intended ready or reject result; the missing-information example returns clarification. The injected-output tests stop immediately before Phase 3, so no engine calculations run.

Representative verified offline behavior:

- “No vessels may leave Singapore,” “outbound vessel movements are prohibited,” and “ships are not permitted to depart” no longer fail for missing positive keyword matches when an affirmative event and scope are established.
- “Arrivals remain open while departures are suspended” retains only the departure closure; the prior broad scope window no longer associates the open arrival with the departure.
- “6 hours late” verifies as additional delay, separately from the affected departure interval.
- A negated delay cannot become a positive executable event. A type contradiction or an explicit wrong numerical/time value remains blocked.

These are implementation and offline regression results. No revised real-model accuracy improvement is claimed.

## 4. NLP dataset and metrics

The existing 60-case authored suite remains split into 24 development and 36 held-out cases; all six paraphrase groups remain within one split. Cases now separate raw extraction expectations from canonical normalized expectations and include applicable field values, canonical entity IDs, known/unknown/inapplicable field status, preferences, missing or ambiguous fields, unsupported conditions, execution readiness, and explanations. Service IDs are checked against the frozen `services.json`; the only deliberately unknown service is M06. R02 is correctly ready for its explicit UTC calendar day. N02 and R06 expected outcomes were corrected; T05 now explicitly identifies its missing operation scope.

`metrics.py` now reports one-to-one order-independent event-set accuracy, field accuracy, canonical entity accuracy, preference accuracy, missing-information accuracy, normalized interpretation accuracy, readiness and clarification accuracy, false acceptance and false rejection, paraphrase consistency over complete operational meaning, unsupported-condition handling, token totals, and latency. Timestamps, durations, money values, and unordered operation lists are normalized before comparison. Unsupported-condition scoring measures whether a condition was identified and blocked, rather than requiring the model to reproduce the gold wording exactly. Provider and parse failures are separate from semantic outcomes. Conditional semantic metrics use successfully parsed denominators. False acceptance is measured among successfully parsed outputs; false rejection is measured among successfully parsed, complete gold-matching interpretations expected to be ready. Overall task success uses all expected cases, including missing predictions, which are explicit and are not successes.

Synthetic tests demonstrate compound event order independence, timestamp/duration normalization, wrong canonical entity false acceptance, differing operation-scope paraphrases, and missing-prediction accounting. The metric suite has been verified offline; no model observations exist for this new dataset.

## 5. Capture and replay

`evaluation/nlp_ingestion/evaluation_runner.py` supports guarded live capture, offline replay, and scoring. The original prompt and its original schema descriptions are captured by running the baseline interpreter from a temporary Git archive. The original validator also replays from that archive. Revised prompt captures replay through the current production validator. Each prompt output is captured once and reused for both validators:

| Configuration | Prompt/schema | Validator |
|---|---|---|
| A | Original | Original |
| B | Revised | Original |
| C | Original | Revised |
| D | Revised | Revised |

Capture records preserve raw provider output, parsed extraction, prompt/schema/model identities and settings, usage, latency, and timestamps. Replay preserves normalized interpretation, semantic verification, canonical events, execution readiness, and validator revision. Replay stops before Phase 3. An offline integration test replays a saved structured output through all four configurations and scores D automatically. The dataset gold remains outside runtime inputs.

Live capture requires explicit command authorization for exactly 28 calls and checks that the existing ledger is still 32. Each planned provider request is reserved in the ledger before invocation, so failed requests cannot silently be retried against the same budget. The capture script has not been executed.

## 6. Offline regression and integrity results

- Focused semantic, dataset, metric, and replay tests: **97 passed**.
- All Phase 6 and NLP ingestion tests: **169 passed**.
- Full repository suite: **319 passed, 25 subtests passed**.
- Nine prompt-example schema/evidence/workflow tests passed without LLM calls.
- Frozen dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`; all four canonical data files match the manifest.
- Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- No Phase 3/4 algorithms, frozen operational files, recovery policy, formal benchmark artifacts, or benchmark answers were modified. The formal Phase 5 benchmark was not run.

## 7. Proposed live pilot budget

No additional paid calls were authorized or made. The prepared pilot is:

| Activity | Calls |
|---|---:|
| Original prompt/schema on 12 development notices | 12 |
| Revised prompt/schema on the same 12 notices | 12 |
| Revised prompt/schema on D02, D03, D07, D11 | 4 |
| **Total** | **28** |

The 12 development cases are selected in `pilot_cases.json`; they span standard events, suspension, delay, paraphrase, missing facts, compound events, negation, preferences, and unsupported conditions. D02/D03/D07/D11 remain separate historical regressions. Captured outputs will be replayed through both validators offline. Held-out cases are excluded from prompt tuning. Additional trials are not included in this pilot budget.

## 8. Limitations and readiness

Python does not independently prove that a quoted passage entails the model’s interpretation. Exact quotation and absence of a recognized contradiction are necessary checks, not semantic proof. Bounded negation and operation-exclusion checks can miss unfamiliar constructions. Canonical entity coverage catches omission of a distinct known entity, but cannot always detect a missing second event for the same entity; an unrelated canonical entity mention can also conservatively trigger clarification. A model can omit a preference or unsupported condition without a deterministic check detecting it. These risks are why readiness remains fail-closed on missing required facts and why deterministic engines retain operational validation.

The capture/replay and evaluation suite are prepared, but no revised real-model outputs have been evaluated and the four critical live regressions have not been retested. **Phase 6.3 is not ready.** The next authorized action is the 28-call development pilot; held-out evaluation and Phase 6.3 remain gated on reviewing those results.

## 9. Review addendum for af050d9630654f490936bf25d965edce82f88aed

The current review fixed two fail-open edges without changing the extraction architecture or adding broad semantic keyword validation:

- `_verify_operations()` now checks explicit open/excluded operations separately from recognized closure nouns. A proposed closure of an explicitly open operation is rejected even when the recognized closed-operation set is empty. Unfamiliar affirmative restrictions still pass the bounded check when the source contains no contradiction; the LLM remains responsible for interpreting their meaning.
- `unexplained_conditions()` no longer drops conditions because they start with `change`, `skip`, or `open`. It removes assistant/system-directed procedures, including coordinated follow-on prompt procedures, while retaining operational conditions such as destination changes, skipping a port, and opening an alternate berth. Verified preference filtering remains in place.

Focused regressions cover explicit open operations extracted as closures, unfamiliar valid restriction paraphrases, unsupported destination changes, and mixed prompt injection plus genuine operational conditions. The existing embedded-injection regression also passes.

The live capture path now reserves every call under a cross-process lock and atomically updates the existing JSON ledger before the provider request. Its 28-call ceiling is cumulative: the ledger must begin at the verified value 32 and cannot pass 60. Captures append and flush each result immediately. Provider failures and structured parsing failures have separate statuses; replay records semantic validation status separately. Original and revised calls use the same model and generation settings (gpt-5.4-mini, 4000 output tokens, temperature 0, zero provider retries, one interpretation attempt, tracing disabled). Records include actual and requested model identity, prompt hash/version, schema version, generation settings, usage, latency, and raw output. A mocked capture verified persistence, settings parity, and refusal to reserve call 29; mocked provider failure classification and offline replay are also tested. No paid calls were made.

The four historical cases have explicit outcomes in `examples/phase6/live_dev/expected_interpretations/expectations.json` and can be scored separately with `score-historical`. At the time of this addendum their live retests had not occurred. The local invocation ledger was read and verified at 32 and had not been reset or changed. Frozen canonical data hashes matched the dataset manifest; the recovery policy hash was `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.

At this review, all Phase 6 plus NLP ingestion tests passed (**177 passed**) and the full repository suite passed (**327 passed, 25 subtests passed**). Since no real observations exist, A–D accuracy, tokens, latency, prompt effects, validator effects, and historical live outcomes are **not measured**. No held-out cases were used for tuning or sent to a provider. The held-out plan is to freeze the current prompt, validator, dataset, and scoring code after reviewing the development pilot, then separately authorize one evaluation run and report all four configurations on the 36 held-out cases without further tuning.

**Readiness remains NOT_READY_FOR_PHASE_6_3.** At this addendum the blockers were the unrun live pilot, missing live retests for D02/D03/D07/D11, and the unrun held-out evaluation. No pre-existing numeric extraction/clarification acceptance threshold was found in the repository; therefore, an evaluation report must state its decision criteria before inspecting live results rather than infer improvement from offline tests. Phase 6.3 has not started.

## 10. Authorized pilot capture incident

An authorization for up to 28 calls was subsequently received. The run reserved the full budget, moving the ledger from 32 to 60. All 16 revised-prompt requests returned `OpenAIConnectionError`; raw response, token usage, and actual model identity are unavailable for those calls. The original-prompt worker reserved 12 calls but wrote to a relative path under its temporary working directory. That directory was removed before the parent process could persist the records, so those 12 observations are lost. Billing cannot be confirmed from local usage metadata. No automatic retry was attempted.

Offline replay and scoring were run on the 16 persisted revised-prompt failures. Configurations B and D each have 12 provider failures and zero successfully parsed outputs. Configurations A and C have no retained original-prompt observations. All four historical retests are inconclusive due to provider failure. These results do not measure semantic accuracy or demonstrate an improvement, and they do not satisfy the live retest requirement. The incident and per-configuration outputs are documented in [the pilot evaluation report](../reports/nlp_ingestion_pilot_evaluation.md).

The capture runner now resolves its output path to an absolute path before starting the baseline worker, and the mock regression verifies this. The ledger remains at 60 and must not be reset. A new development run requires separate authorization for additional calls and an available provider network path. No held-out calls were made. Phase 6.3 remains **NOT_READY_FOR_PHASE_6_3**.

## 11. Provider connectivity diagnostic and one-call probe

The `OpenAIConnectionError` root cause was sandbox egress denial: DNS worked, credentials were present, no proxy or custom base URL was configured, and an unauthenticated HTTPS request failed in the sandbox with `PermissionError(13)`. With approved network access, the same endpoint returned HTTP 401 without authentication. The installed SDK client constructed for `gpt-5.4-mini` with zero retries and the requested generation settings.

Mocked reliability checks passed for original and revised capture, temporary-directory cleanup, interrupted-run persistence, ledger reservations, and paired offline replay. Baseline replay now receives the unchanged frozen dataset and policy by read-only path because the Git archive omits those ignored files.

One authorized original-prompt request was successful at provider and structured-parse levels and replayed through the original validator to READY. It used model `gpt-5.4-mini-2026-03-17`, 1267 input / 283 output / 1550 total tokens, and 3.891 seconds. The raw extraction included an inapplicable `semantics: PORT_CLOSURE` value. Canonical normalized output and operational fields matched, but strict exact extraction did not. Following the stop condition, no revised-prompt request was made. The unchanged main ledger remains 60; the separate diagnostic ledger records one invocation. Details are in [the infrastructure diagnostic report](../reports/nlp_ingestion_infrastructure_diagnostic.md) and [the one-call result](../reports/nlp_ingestion_diagnostic_pair.json).

## 12. Completed development pilot

The separately authorized revised diagnostic succeeded and provided the second compatible S01 observation. The development run reused both S01 responses and completed 26 new requests from a separate allocation. All 28 responses were replayed offline. D achieved 11/12 exact raw event extractions, 10/12 execution readiness, 7/12 strict task successes and zero scored false acceptances. Three of the four historical cases passed. D03 failed on a nonverbatim evidence quotation, and C01 still failed compound-notice verification despite exact raw extraction. The recommendation is to hold the 36-case evaluation. Phase 6.3 remains **NOT_READY_FOR_PHASE_6_3**. [Development pilot report](../reports/nlp_ingestion_development_pilot.md)
