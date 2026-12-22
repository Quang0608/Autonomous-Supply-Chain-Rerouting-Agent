# Stage 6.2-F4 integrated ingestion evaluation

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
