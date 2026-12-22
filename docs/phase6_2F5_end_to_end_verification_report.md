# Stage 6.2-F5 end-to-end verification

**Decision: NOT_READY_FOR_PHASE_6_3**  
**F5 status: PARTIAL — integration run stopped after a structured parsing failure and an ingestion schema change.**

The user authorized proceeding with F5 after reviewing the F4 results. The F4 acceptance criteria remain mandatory and unmet, so F5 cannot qualify for READY. The current report records the partial end-to-end evidence and the new issue found during live execution. No Phase 6.3 work was started.

## Configuration and integrity

The F5 matrix referenced 20 existing cases: four frozen simulated notices (SC-001, SC-002, SC-004, SC-007), ten historical regressions (D01–D07 except D05, plus D09–D12), and six corrected development cases (S02, P10, U01, U02, M01, N01). The expected events and readiness labels were recorded before the LLM calls. Direct references were run from those expected canonical events, not from model outputs.

The direct reference execution used the actual enriched Neo4j repository and the frozen `research_1500` dataset and recovery policy. The existing `phase3.analyze` and `phase4.recover_ranked` functions were used without algorithm changes. JSON and Neo4j entity metadata matched during preflight. Seven of the 13 expected READY cases had affected shipments; direct references ran Phase 4 for all seven. Six expected READY cases had no affected shipments and did not require recovery. The reference capture is [phase6_2F5_direct_reference_v2.jsonl](../reports/phase6_2F5_direct_reference_v2.jsonl).

F5 used a separate 20-call allocation. All calls used snapshot `gpt-5.4-mini-2026-03-17`, temperature 0, 4,000 maximum output tokens, reasoning effort none, zero provider retries, one interpretation attempt, and tracing disabled. The prompt hash was `0d00f077a5448353e58237affc78c4d99cc052a3779c176caa51a2a6aada5339`; live captures used schema 4.0 and hash `70df59efa6020611d7b94f4c5564903d7a964e5915e7ebe41b5051fc41478513`.

The operational dataset manifest and recovery-policy hashes were checked against the F5 manifest before direct reference execution. No operational dataset or policy files were changed. Neo4j parity and the canonical graph audit are supported by the F3 runtime verification report.

## Partial live results

Eleven of 20 planned live calls were made. The provider returned for all 11; ten structured responses parsed successfully. D06 returned structured tool arguments but failed Pydantic parsing. No call was retried. The first runner version mislabeled the D06 parse failure as a provider failure; the [classification correction record](../reports/phase6_2F5_capture_classification_corrections.json) preserves the original fields and corrects the cause using saved response telemetry. The capture ledger has 11 reservations, 10 successful run completions, and one failed run completion. The failed completion is a structured parsing failure, not a provider connection failure. The original raw response and telemetry remain in the captures.

| Case | Expected | Observed | Downstream result |
|---|---|---|---|
| SC-001 | READY | CLARIFICATION_REQUIRED | Entity linker did not resolve `Port of Singapore (SGSIN)`; no Phase 3/4. Direct reference affected 7 shipments. |
| D02 | READY | COMPLETED | Phase 3 found zero affected shipments; Phase 4 correctly skipped. |
| D09 | CLARIFY | CLARIFICATION_REQUIRED | Correctly stopped on the negated/no-event ambiguity. |
| U01 | REJECT | FAILED | Unsupported reefer-power condition was explained; no Phase 3/4. |
| SC-002 | READY | CLARIFICATION_REQUIRED | Entity linker did not resolve the Singapore mention with its parenthesized ID; no Phase 3/4. Direct reference affected 1 shipment. |
| SC-004 | READY | COMPLETED | Phase 3 matched the direct reference at 5 affected shipments; Phase 4 returned RECOVERED for all 5. |
| SC-007 | READY | COMPLETED | Phase 3 matched the direct reference at 1 affected shipment; Phase 4 returned NO_REROUTE_REQUIRED. |
| D01 | READY | COMPLETED | Phase 3 matched the direct reference at 1 affected shipment; Phase 4 returned RECOVERED. |
| D03 | READY | COMPLETED | Phase 3 and direct reference both found no affected shipments; Phase 4 skipped. |
| D04 | READY | COMPLETED | Both disruption events were preserved; Phase 3 and direct reference found no affected shipments; Phase 4 skipped. |
| D06 | CLARIFY | FAILED | Provider returned a service mention with optional evidence offsets `0..0`; schema 4.0 rejected `source_end=0`, so the workflow stopped before linking or downstream tools. |

SC-001 and SC-002 are genuine F3 entity-linking failures for a recognized port name followed by a parenthesized canonical code. They were safely clarified and did not reach downstream tools. D06 is a structured parsing failure: its provider response contained a valid service suspension and a missing-service clarification, but optional evidence caused the parse rejection. The other ten live responses did not show a provider failure.

The full 20-case matrix is incomplete. D07, D10, D11, D12, S02, P10, U02, M01, and N01 were not called. The latest capture file is [phase6_2F5_captures.jsonl](../reports/phase6_2F5_captures.jsonl); invocation accounting is in [nlp_ingestion_f5_allocation.json](../data/agent-runs/phase6_live_dev/nlp_ingestion_f5_allocation.json). Full per-run evidence is stored beneath `data/agent-runs/phase6_f5/` and includes the normalized extraction, tool inputs/outputs, route validation, trace, and final response.

## Minimal integration fix and test results

The D06 failure reproduced an evidence-field constraint defect. Optional `EventEvidence.source_end` and `PreferenceEvidence.source_end` previously required a value greater than zero, which made a zero-length optional evidence span invalidate the complete structured response. These fields now allow zero, matching the existing nonnegative `source_start` contract. Evidence remains optional and is not independently verified. The schema version is now 4.1; the prompt is unchanged. New schema hash: `6e4e40f32c325339d042009f7c9c680c83c0a3ef8835a9d65116a1b0adde359e`.

The saved D06 provider response reparsed successfully offline with schema 4.1, retaining its service mention. It was not retried live. The 151 focused ingestion/agent tests passed. The full repository suite passed 367 tests and 25 subtests. One full-suite rerun initially failed because a test asserted schema 4.0 literally; that assertion now uses the schema version constant.

The F5 captures were made under schema 4.0, while the working implementation is now schema 4.1. These observations are preserved as schema 4.0 evidence and cannot be combined into a final single-configuration F5 evaluation. No further live calls were made after identifying the schema change.

## Readiness blockers

1. F4 remains below its frozen criteria: clarification-content accuracy was 2/5 (40%, minimum 90%), and historical exact gate/event accuracy was 11/12 (required 12/12; D11 failed on contradictory delay fields).
2. Independent F3 review of all 108 entity labels remains pending, including EL059.
3. SC-001 and SC-002 demonstrate unresolved linking of a port name with a parenthesized canonical ID.
4. D06 demonstrated the schema 4.0 optional-evidence parsing defect. Schema 4.1 has offline regression coverage, but the full F4 evaluation has not been rerun or frozen under it.
5. Only 11/20 F5 cases have live evidence. Nine remain uncalled, and the existing captures span the previous schema identity.

The current configuration is not frozen. Before F5 can complete, independently review the F3 labels; remediate and reevaluate F4 under schema 4.1 until all existing thresholds pass; freeze that exact configuration; then run the complete predeclared F5 matrix with a new allocation and configuration identity. The current F5 artifacts are preserved for diagnosis and are not a final acceptance run.

**NOT_READY_FOR_PHASE_6_3**
