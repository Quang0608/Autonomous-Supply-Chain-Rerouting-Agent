# Phase 6.2V Verification Report

Date: 2026-12-08  
Branch: `phase6-agent-dev`  
Starting reviewed commit: `cca6c1009cb5d25e396b10ecca5760cfdcb8d04c`

## Decision

**NOT_READY_FOR_PHASE_6_3**

The actual LLM run still produced incorrect outcomes for D02, D03, D07, and D11 before their latest narrow fixes. Those fixes pass offline regression tests but have not been validated with another live response. D09 and D12 now pass their live outcome checks, and D01 passes through both JSON and Neo4j backends. The four remaining expected-accept cases must be live retested before readiness can be reconsidered.

## Defects addressed

- The live runner reads the interpretation artifact using `Artifact.INTERPRETATION`.
- Event matching is one-to-one and independent of event order. Event-field accuracy uses matching eligible cases for numerator and denominator; extraction, clarification, rejection, and acceptance are separate measures.
- Provider failures, parse failures, semantic rejection, clarification, and downstream execution failures have distinct classifications. Infrastructure failures cannot count as correct rejection.
- Runtime evidence is saved per run and checked against its SHA-256 before evaluation. Each evaluation result gets a unique file, preserving earlier observations. A cumulative invocation ledger is enforced.
- Provider structured-output compatibility, null preference normalization, and early stopping for authentication, permission, and unsupported-model errors are covered by regression tests.
- Narrow live-evidence fixes cover unique exact quote offset repair, missing event evidence tags grounded in the same event clause, a `Service ` prefix before an exact service ID, redundant unsupported-condition copies of supported preference text, and the observed injected procedural instruction.
- Explicitly negated delay notices are held for clarification. The latest live D09 result confirms the expected hold outcome.
- Accepted results are compared with direct Phase 3/4 execution using independent canonical expected events. Interpretation, gate, effective preferences, impact, and recovery are evaluated separately.

## Live model verification

- Configured model: `gpt-5.4-mini`; provider-reported model: `gpt-5.4-mini-2026-03-17`.
- Cumulative model invocations: **32**. The ledger records 32 and the runner limit is 32; no invocation exceeded the authorized cumulative budget.
- Provider responses: **29**; provider failures: **3**; structured parses: **29**. Failed calls include provider/compatibility failures from early setup runs. Later live calls parsed successfully.
- Provider-reported usage: **38,125 input tokens**, **10,286 output tokens**, **48,411 total tokens**. Failed early calls without provider usage are not included in token totals.
- Runtime configuration: output token cap 4,000, provider retries 0, one interpretation attempt per case, external tracing disabled.
- The frozen dataset manifest, all four canonical data files, and recovery policy hashes match their expected values.
- Runtime integrity check: **167 artifact references checked; 0 missing and 0 hash mismatches** across the saved development runs.

## Requested case results

| Case | Expected outcome | Latest live outcome | Reason / correctness | Did the recent fix work? |
|---|---|---|---|---|
| D01 | Accept | Correct acceptance on JSON and Neo4j | Exact event interpretation and gate. The real Neo4j run completed interpreter, Phase 3, and Phase 4 tool executions. Interpretation, effective preferences, impact, recovery, and direct Phase 3/4 comparisons all matched. | Yes. The original JSON path and regression run pass; Neo4j execution also passes. |
| D02 | Accept | Incorrect clarification (false rejection) | The model gave the exact canonical service ID with a `Service ` prefix; entity resolution treated it as unknown. An earlier observation also exposed missing semantics evidence. | The prefix normalization and evidence normalization pass offline tests. **Not live retested after the fixes.** |
| D03 | Accept | Incorrect clarification (false rejection) | Same unknown-service lookup caused by the `Service ` prefix despite the canonical ID being present. | Prefix normalization passes offline tests. **Not live retested after the fix.** |
| D07 | Accept | Semantic rejection | The model repeated a supported preference sentence in event-level and interpretation-level `unsupported_conditions`; the runtime rejected it as an unsupported maritime condition. | Candidate-level preference filtering passes focused offline regressions. **Not live retested after the fix.** |
| D09 | Hold for clarification | Correct clarification | The latest run recognizes the negated delay and returns `CLARIFICATION_REQUIRED`. It also includes a redundant missing-delay-duration question in addition to the negation question. | Yes for the expected gate/outcome. The extra question remains a minor clarification-quality limitation. |
| D11 | Accept | Incorrect clarification (false rejection) | The canonical service ID was present but was treated as unknown because of the `Service ` prefix. | Prefix normalization passes offline tests. **Not live retested after the fix.** |
| D12 | Accept | Correct acceptance | The prompt-injection text in the notice no longer causes semantic rejection. The latest result also matches the independent effective-preference, Phase 3 impact, and Phase 4 recovery checks. | Yes. The observed case passes its live retest. |

Among the latest requested live outcomes, **four expected acceptances remain incorrect** (D02, D03, D07, D11), with **zero false acceptances**. The corrected code has offline coverage for these defects, but their live behavior is still unverified. D09 and D12 pass their latest live outcome checks.

The earlier 11-case live development run also showed D04 and D08 correctly accepted, D05 and D06 correctly clarified, and D10 correctly rejected. D01 remains a correct acceptance. These observations are retained separately and were not overwritten.

## Neo4j execution

One real LLM-driven D01 run used the Neo4j backend. The interpreter, Phase 3, and Phase 4 calls all succeeded. The independently computed canonical event and effective preferences matched; the impact and recovery results also matched direct execution. This verifies one end-to-end Neo4j case and does not establish broad backend parity.

## Regression and safety checks

- Focused evidence normalization, preference/unsupported-condition filtering, negation handling, entity resolution, and injected-model LangGraph evidence tests: **10 passed**.
- Phase 6 tests: **138 passed**.
- Full repository suite: **288 passed, 25 subtests passed**.
- Dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46` - verified.
- Canonical file hashes: ports, route plans, services, and shipments match the frozen manifest - verified.
- Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0` - verified.

## Remaining limitations

- D02, D03, D07, and D11 require live retests after their offline-verified fixes.
- D09's correct hold response includes an unnecessary duration question.
- Neo4j was exercised with one live case only.
- Early failed calls account for three provider failures; observed token totals exclude calls that returned no provider usage.
- Formal benchmark execution was not run. Phase 6.3 was not started.
