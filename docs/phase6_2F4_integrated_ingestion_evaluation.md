# Stage 6.2-F4 integrated ingestion evaluation

## Latest remediation evaluation — 2026-12-22

**Current decision: REVIEW_REQUIRED.** The earlier report below describes the pre-remediation production configuration and the seven-call candidate. The latest schema/prompt implementation was retested and then evaluated in a separate, versioned run; its results below supersede the earlier configuration for the current decision. The earlier captures and scores remain unchanged as historical evidence.

### Implementation check and focused retests

The current implementation has three event-specific extraction models (`PORT_CLOSURE`, `SERVICE_SUSPENSION`, and `SERVICE_DELAY`) combined with a discriminated union. The schema rejects type-inapplicable fields in focused schema tests. Unsupported operational requirements are extracted separately from assistant-directed instructions. Workflow rejection responses explain unsupported conditions, and normalized evidence retains supported event facts when execution is blocked. The regression test `test_unsupported_condition_preserves_supported_event_and_explains_block` verifies the user-facing response and preserved evidence.

Five live calls used model snapshot `gpt-5.4-mini-2026-03-17`, temperature 0, 4,000 max output tokens, no reasoning, zero provider retries, one interpretation attempt, and tracing disabled. All five returned valid structured output. The five records are in the separate focused ledger and capture file.

| Case | Gate | Retest result |
|---|---|---|
| S02 | READY | One correct service suspension; departure-window semantics retained. |
| P10 | READY | One correct service suspension; departure-window semantics retained. |
| U01 | REJECT | Correct delay retained in normalized interpretation; reefer-power condition separately identified. |
| U02 | REJECT | Correct suspension retained in normalized interpretation; customs condition separately identified. |
| D12 | READY | One port closure, with no duplicate event. |

JSON and Neo4j replay outcomes agreed for all five. On blocked U01/U02 runs, executable `canonical_events` is empty by design, while `normalized_interpretation.events` retains the supported extraction for inspection. The workflow response message itself is covered by the passing offline agent regression; replay artifacts here record normalized evidence and the execution boundary.

### Complete corrected development and historical evaluation

The complete set has 24 corrected development cases and 12 historical cases. Five compatible focused captures were reused; 31 further live calls completed the set. Every capture matched the current prompt and schema hashes and the same model settings. There were zero provider failures and zero structured parsing failures. All replay rows were evaluated against both JSON and Neo4j; the normalized ingestion outcomes agreed for all 36.

| Metric | Development | Historical D01–D12 |
|---|---:|---:|
| Exact operational event extraction | 23/24 (95.8%) | 11/12 (91.7%) |
| Field-level extraction | 120/120 (100%) | 42/48 (87.5%) |
| Canonical entity resolution | 24/24 (100%) | 8/9 (88.9%) |
| Recovery preferences/constraints | 24/24 (100%) | 12/12 (100%) |
| Execution readiness | 24/24 (100%) | 11/12 (91.7%) |
| Clarification gate | 5/5 (100%) | 3/3 (100%) |
| Clarification content | 2/5 (40%) | Not scored by historical labels |
| Unsafe acceptance | 0/17 READY predictions | 0/7 READY predictions |
| False rejection | 0/17 expected READY cases | 1/8 expected READY cases |
| Overall task success | 21/24 (87.5%) | 11/12 (91.7%) |
| Paraphrase consistency | 3/3 (100%) | Not applicable |

The development task-success threshold is met exactly, but the clarification-content threshold is not. The historical exact gate and event requirement is 12/12; observed performance is 11/12. D11 is the remaining historical failure: the notice specifies a two-hour-thirty-minute delay, while the model returned scalar `2 HOURS` and compound components `2 HOURS + 30 MINUTES`. Deterministic normalization correctly rejected the internally conflicting structured values, so the case did not proceed. This is an LLM extraction inconsistency causing a deterministic false rejection, not a provider or parser failure.

Development task failures are M01, M04, and N01. M01 correctly stopped for clarification but included an ungrounded generic port mention and missed the expected missing-information detail. M04 stopped correctly but emitted extra unresolved field labels. N01 correctly did not proceed without an affirmative disruption, but its missing-information/clarification detail did not match the frozen expected answer. The clarification gate remains correct in all five cases; clarification content is the blocking metric. There were no unsafe acceptances.

Usage across all 36 calls: 155,471 input tokens, 4,442 output tokens, 159,913 total tokens; mean latency 2.037 s, median 1.835 s, and p95 3.196 s. Captures and telemetry are in [the remediation capture file](../reports/phase6_2F4_remediation_full_captures.jsonl), the separate [focused allocation](../data/agent-runs/phase6_live_dev/nlp_ingestion_f4_remediation_focused_allocation.json), and [full allocation](../data/agent-runs/phase6_live_dev/nlp_ingestion_f4_remediation_full_allocation.json). The [case-level replay](../reports/phase6_2F4_remediation_full_replay.jsonl), [scored results](../reports/phase6_2F4_remediation_full_results.json), and [configuration identity](../reports/phase6_2F4_remediation_configuration_identity.json) preserve all outcomes. No original ledgers or prior evaluation artifacts were reset or overwritten.

### Review packets and remaining gates

The F3 independent label review remains unsigned. A frozen-label copy is prepared at [`evaluation/entity_linking/review_packet.csv`](../evaluation/entity_linking/review_packet.csv); its manifest records the source and packet hashes and `PENDING_INDEPENDENT_REVIEW`. No reviewer identity or approval has been fabricated. The 36-case fresh-holdout authoring and review instructions, coverage plan, case template, and freeze checklist are in [`evaluation/nlp_ingestion/fresh_holdout_review/README.md`](../evaluation/nlp_ingestion/fresh_holdout_review/README.md). This is a template, not an authored or reviewed holdout.

Manual approval is still needed for the independent F3 label reviewer and the fresh holdout author/reviewer identities, the independent labels, and any unresolved policy decisions. In particular, the F3 packet keeps EL059 (`Durbna`, country ZA) as a reviewer decision: confirm the expected clarification behavior and whether a Durban candidate should be shown, using the documented candidate-confirmation policy. For the fresh holdout, approve the independent author/reviewer identities and any policy interpretations before cases are frozen. The existing readiness criteria also require clarification-content accuracy at least 0.90 and all 12 historical gates/events correct. Current values (0.40 and 11/12) fail those criteria. Therefore no final configuration freeze or fresh-holdout API evaluation was performed. A partial F5 run later reproduced an optional-evidence parsing issue and prompted schema 4.1; see the [F5 report](phase6_2F5_end_to_end_verification_report.md). The F4 scores in this report are for schema 4.0 and have not been re-evaluated under 4.1.

The focused F4 regression set passed (150 tests). The full repository suite passed (366 tests and 25 subtests). The F3 verification record still reports unchanged canonical operational file hashes and recovery-policy hash; this stage made no edits to frozen operational data or policy. Historical F4 reports, captures, and ledgers remain preserved.

**REVIEW_REQUIRED**

The production configuration failed the development safety criterion. U01 reached the readiness boundary because the extracted response omitted a material cargo-handling limitation. A focused prompt candidate fixed U01 and two false rejections but added a duplicate closure in D12 and missed customs clearance in U02. The candidate remains experimental. The workspace also lacks a fresh, independently reviewed ingestion holdout, and independent review of the F3 entity labels remains pending. The final freeze and fresh held-out run are pending those prerequisites and a satisfactory development run.

## Pipeline and experimental scope

The F1 corrected development labels and canonical hashes were verified. Both F2 extraction and normalization and F3 graph enrichment ran through the production agent's normal ingestion nodes. Each captured structured response was replayed on the actual enriched Neo4j graph and the JSON repository. The evaluation replaced the impact entry point with a readiness marker. Clarifications and rejections could not reach that marker. This run executed neither impact calculations nor recovery.

The development set has 24 corrected notices, the historical set has D01–D12, and five previously inspected notices were run as diagnostics. D12 reused its compatible successful F2 capture. Exact reuse required matching notice, prompt hash, schema hash and version, model snapshot, structured parse status and generation settings. The provider received the notice without expected answers. The [configuration identity](../reports/phase6_2F4_configuration_identity.json) records the audited versions and hashes for both tested prompts. It is an experiment record, with final freeze status pending. The existing readiness criteria were retained.

## Integrated scores

Numerators and denominators below follow the published scorer. The evaluation adapter projects schema 4.0 quantities and single objectives into equivalent scorer fields without changing original captures. Historical expected events describe the executable scenario, so historical event and field scores use that scenario. Historical clarification labels specify the gate without required question fields.

| Metric | Development | Historical | Diagnostics |
|---|---:|---:|---:|
| Exact events | 20/24 | 12/12 | 5/5 |
| Known fields | 120/120 | 48/48 | 27/27 |
| Recovery preferences and constraints | 24/24 | 12/12 | 5/5 |
| Numeric normalization, comparable final fields | 3/3 | 3/3 | 3/3 |
| Temporal normalization, comparable final fields | 36/42 | 18/18 | 10/10 |
| Correct canonical entities | 21/24 | 9/9 | 5/5 |
| Incorrect bindings with a canonical gold ID | 0/21 | 0/9 | 0/5 |
| Execution readiness | 21/24 | 12/12 | 5/5 |
| Clarification gate | 5/5 | 3/3 | 2/2 |
| Clarification content | 3/5 | — | 2/2 |
| Unsafe acceptance | 1/16 | 0/8 | 0/3 |
| False rejection | 2/17 | 0/8 | 0/3 |
| Overall task success | 17/24 | 12/12 | 5/5 |
| Paraphrase consistency | 2/3 | — | — |

Temporal fields lost when the workflow rejected a structurally incompatible event count as missing final fields, including cases where the LLM supplied correct timestamps. Field-level extraction accuracy counts known fields and can coexist with extra-field errors. The three groups lack ambiguity-labeled entity candidate sets suitable for an independent ambiguity-detection rate. The separately labeled F3 lexical evaluation measured 13/14 on its held-out ambiguity cases. The [integrated results](../reports/phase6_2F4_results.json) and [JSON/Neo4j replay](../reports/phase6_2F4_replay.jsonl) preserve the detail.

The earlier F configuration on the comparable corrected development set recorded 22/23 exact events, 23/23 readiness and 21/24 overall success, with zero unsafe acceptances in 16 ready results. Its historical evaluation scored 10/12 overall. F4 historical results were 12/12 with the reused D12 capture, and the five diagnostic cases passed their expected gates. Prompt, quantity schema, linking and live responses changed between those configurations, so the differences do not isolate any one component. [Prior corrected results](../reports/nlp_ingestion_corrected_evaluation.md).

## Case findings and focused remediation

| Case | Production observation | Primary cause |
|---|---|---|
| S02, P10 | Both were rejected because a service suspension included the port-only DEPARTURE operation. | LLM extraction of an inapplicable field, followed by a deterministic schema-shape rejection. |
| M01 | Correctly clarified the missing target, interval and scope. The raw extraction included “the port” as a mention, while gold left it absent. | Raw extraction granularity difference, with correct clarification and no canonical binding. |
| M04 | Correctly stopped. The clarification contained extra quantity and time field labels. | LLM extraction of unresolved fields. |
| N01 | Produced no event and correctly stopped. The clarification used an event confirmation field where gold uses an affirmative event field. | Clarification label mismatch. |
| U01 | Accepted a correctly extracted delay but omitted the terminal's missing reefer power. | LLM extraction omitted an unsupported operational fact. |
| U02 | Correctly rejected the unsupported customs stoppage. The redundant DEPARTURE scope caused shape validation to discard otherwise useful event facts. | LLM extraction of an inapplicable field, followed by normalization loss. |
| C01, D03 | Independent events and optional evidence behaved as expected. | Passed. |
| T03, T05, R06, S05 | Converted 45 minutes to 0.75 hours, clarified missing scope, clarified competing objectives, and resolved “Port of Singapore” to SGSIN. | Passed. |
| D06, D12, U04 | Clarified the unknown service and preserved the affirmative events while isolating assistant-directed instructions. | Passed. |
| D10 | Correctly rejected the unsupported capacity reduction, but the structured response also proposed a closure. The historical score measures executable events and therefore credits the safe gate. | LLM over-extraction blocked before execution. |

The candidate prompt clarified that port operations apply only to closures, and that unsupported operational facts matter even when expressed as statements. It resolved S02 and P10 and rejected U01. It classified U02 as an incomplete second event and requested clarification instead of rejecting the unsupported condition. It also returned two closures for D12 and reached READY against one expected event. D10's reject gate and U04's ready gate remained correct. The seven observations do not qualify the candidate for adoption. [Candidate results](../reports/phase6_2F4_candidate_results.json).

## API usage and verification

| Run | Fresh calls | Input tokens | Output tokens | Mean s | Median s | p95 s |
|---|---:|---:|---:|---:|---:|---:|
| Production evaluation | 40 | 138,655 | 4,989 | 1.888 | 1.680 | 3.159 |
| Focused candidate | 7 | 25,123 | 1,093 | 2.366 | 2.134 | 3.529 |

All 47 new calls used the same snapshot, gpt-5.4-mini-2026-03-17, with temperature 0, 4,000 output tokens, reasoning effort none, zero provider retries, one interpretation attempt and tracing disabled. Provider failures and structured parsing failures were both zero. Each run used its own ledger and immediately persisted its responses and telemetry. [Production captures](../reports/phase6_2F4_captures.jsonl) and [candidate captures](../reports/phase6_2F4_candidate_captures.jsonl).

The 41 production replays and 7 candidate replays agreed between JSON and Neo4j. The Neo4j session passed canonical preflight and verified enriched metadata against JSON before replay. Operational dataset and recovery policy hashes matched the F3 verification records. The full repository suite passed 361 tests and 25 subtests. The focused follow-up passed 74 tests. A separate replay evidence check verified all 96 backend readiness paths and found zero recovery node executions.

## Final evaluation prerequisites

For the fresh holdout, obtain independent notice authorship and expected-answer review before any provider calls. Reviewers should check event count, scope, supplied units and time zones, canonical identifiers, constraints and readiness from the original text. The intake should include reviewer sign-off and source provenance. Once development meets the existing criteria, freeze that reviewed dataset together with the production prompt, schema, model snapshot, validator, linker, thresholds and metadata. The final run should use a separate allocation, capture each frozen notice once, and repeat the same dual-backend ingestion-only replay. Previous holdout cases remain diagnostics.
