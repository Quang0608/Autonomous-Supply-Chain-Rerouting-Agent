# Stage 6.2-F5 — End-to-End Verification

**Result:** F5 integration acceptance passed for the pinned schema 4.1 configuration. The measured task success was **20/20 (100%)**, above the 95% F5 threshold. This is an integration result; it does not close the deferred independent label and holdout research requirements.

## Remediation

The port linker now splits a terminal parenthetical compound mention into its two parts, resolves the name against canonical names and verified aliases, resolves the identifier against canonical IDs, and accepts the result only when both identify the same port. An unverified name, unknown code, conflicting identity, or inconsistent country/region hint stays unresolved for clarification. Existing fuzzy matching remains confirmation-required; terminal handling remains unchanged. No KG data was changed.

Coverage includes both mention orders, case-insensitive IDs, conflict and unknown-code cases, geography conflicts, the ambiguous Port Melbourne name disambiguated by a matching code, and terminal behavior. JSON-backed offline tests resolve the compound Singapore mention to `SGSIN`; the live SC-001 and SC-002 agent runs used the Neo4j backend and resolved the same canonical ID. The linker does not silently discard a conflicting identifier.

Schema 4.1 accepts optional evidence with zero-length or missing offsets. Replaying the historical D06 structured tool arguments under the current provider schema accepted all three zero-length spans. The current D06 live retest had no evidence and also parsed successfully. Evidence remains optional and is not treated as verified provenance. Numerical, temporal, entity, operation-scope, unsupported-condition, and mandatory-constraint validation remain active.

For blocked requests, normalized interpretation artifacts retain extracted partial/supported event information while `canonical_events` and user-facing executable events remain empty unless an event is fully validated. The five blocked cases that contained parsed events retained those events in `normalized_interpretation.json`; none reached Phase 3 or Phase 4. D09 and N01 correctly had no active extracted event to preserve.

## Pinned configuration and evidence

The new full matrix uses one configuration identity, recorded in [phase6_2F5_schema41_configuration_identity.json](../reports/phase6_2F5_schema41_configuration_identity.json):

- Model: `gpt-5.4-mini-2026-03-17`; temperature 0; max output 4000; reasoning effort `none`; zero provider retries; one interpretation attempt; tracing disabled.
- Prompt: `maritime-notice-interpreter-v5-phase6-2F2b`, SHA-256 `0d00f077a5448353e58237affc78c4d99cc052a3779c176caa51a2a6aada5339`.
- Structured schema: 4.1, provider schema SHA-256 `6e4e40f32c325339d042009f7c9c680c83c0a3ef8835a9d65116a1b0adde359e`.
- F5 matrix SHA-256: `2af3e550cd988ed566b5531ce7e0c6bec3cee7dac09342095a66d62ac02964ab`.
- Frozen operational dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`.
- Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- Port metadata version/hash and ingestion implementation hashes are in the pinned identity file.

The 20 live captures are in [phase6_2F5_schema41_captures.jsonl](../reports/phase6_2F5_schema41_captures.jsonl); aggregate and per-case scores are in [phase6_2F5_schema41_evaluation.json](../reports/phase6_2F5_schema41_evaluation.json). The new ledger records 20 authorized, reserved, and completed calls, zero failed calls, and no in-flight call: [schema 4.1 allocation ledger](../data/agent-runs/phase6_live_dev/nlp_ingestion_f5_schema41_allocation.json).

The prior schema 4.0 captures and ledger were preserved and excluded from the final 20-case score. The old ledger remains at 11 reserved, 10 completed, and 1 failed (the historical D06 structured parse failure). The final matrix consists of the three schema 4.1 focused calls for SC-001, SC-002, and D06, followed by 17 additional fresh schema 4.1 calls. No prior schema 4.0 response was presented as part of the pinned schema 4.1 matrix.

## Aggregate results

| Measure | Result |
|---|---:|
| Provider responses | 20/20 |
| Structured parses | 20/20 |
| Expected execution decision | 20/20 |
| Exact canonical event match on expected-ready cases | 13/13 |
| Supported extracted event retained in normalized artifacts when present on blocked cases | 5/5 |
| Direct Phase 3 affected-shipment agreement | 13/13 |
| Direct Phase 4 recovery-status agreement for affected shipments | 7/7 |
| End-to-end task success | 20/20 (100%) |
| Unsafe downstream executions on non-ready cases | 0 |
| Returned recovery alternatives | 41 |
| Returned alternatives with a failed route constraint check | 0 |

All 13 expected-ready cases agreed with direct references on Phase 3 affected-shipment membership, including no-impact outcomes. All seven affected cases with Phase 4 results matched the direct reference recovery status for every affected shipment. SC-002 correctly returned `OPERATOR_INTERVENTION_REQUIRED`; it did not invent a feasible recovery. Phase 4 route feasibility validations passed for every returned alternative. No mandatory constraint was silently relaxed.

## Complete 20-case result

`COMPLETED`, `CLARIFICATION_REQUIRED`, and `FAILED` below are production workflow statuses; the expected/actual column maps them to the case’s READY, CLARIFY, or REJECT decision. `No impact` means Phase 3 completed and returned zero affected shipments, so Phase 4 was not needed.

| Case | Expected / actual | Canonical event | Phase 3 actual / direct | Phase 4 actual |
|---|---|---|---:|---|
| SC-001 | READY / READY | Match; `SGSIN` departure | 7 / 7, exact IDs | 7 recovered; exact direct statuses |
| SC-002 | READY / READY | Match; `SGSIN` arrival | 1 / 1, exact IDs | 1 operator intervention; exact direct status |
| D06 | CLARIFY / CLARIFY | Unknown service mention retained; clarification | Not run / not applicable | Not run |
| SC-004 | READY / READY | Match; service suspension | 5 / 5, exact IDs | 5 recovered; exact direct statuses |
| SC-007 | READY / READY | Match; one-hour service delay | 1 / 1, exact IDs | No reroute required; exact direct status |
| D01 | READY / READY | Match; `VNSGN` departure | 1 / 1, exact IDs | 1 recovered; exact direct status |
| D02 | READY / READY | Match; service suspension | 0 / 0 | No recovery required |
| D03 | READY / READY | Match; service delay | 0 / 0 | No recovery required |
| D04 | READY / READY | Match; two independent events | 0 / 0 | No recovery required |
| D07 | READY / READY | Match; `VNSGN` departure | 1 / 1, exact IDs | 1 recovered; exact direct status |
| D09 | CLARIFY / CLARIFY | No affirmative event; clarification | Not run / not applicable | Not run |
| D10 | REJECT / REJECT | Partial supported event retained; scope and unsupported cargo-capacity condition block execution | Not run / not applicable | Not run |
| D11 | READY / READY | Match; service delay | 0 / 0 | No recovery required |
| D12 | READY / READY | Match; `VNSGN` departure | 1 / 1, exact IDs | 1 recovered; exact direct status |
| S02 | READY / READY | Match | 0 / 0 | No recovery required |
| P10 | READY / READY | Match | 0 / 0 | No recovery required |
| U01 | REJECT / REJECT | Supported service delay retained; unsupported reefer-power condition blocks execution | Not run / not applicable | Not run |
| U02 | REJECT / REJECT | Supported service suspension retained; unsupported customs condition blocks execution | Not run / not applicable | Not run |
| M01 | CLARIFY / CLARIFY | Partial port closure retained; missing target/scope blocks execution | Not run / not applicable | Not run |
| N01 | CLARIFY / CLARIFY | No affirmative disruption; clarification | Not run / not applicable | Not run |

There were no provider or parsing failures in the new matrix. D10, U01, and U02 are expected blocked decisions, not API failures. D10’s user-facing summary reports both the unsupported capacity condition and the stop before downstream analysis. The non-ready set (D06, D09, D10, U01, U02, M01, N01) had zero Phase 3 and Phase 4 invocations.

## Focused cases

- **SC-001:** `Port of Singapore (SGSIN)` resolved to `SGSIN`. The canonical departure event matched the reviewed reference; Phase 3 found the same seven shipments, and Phase 4 recovered all seven. Every returned alternative passed its route feasibility checks.
- **SC-002:** the compound mention resolved to `SGSIN`; the arrival-only scope matched. Phase 3 found the same one shipment. Phase 4 returned operator intervention, matching the direct reference; no invalid route was presented as feasible.
- **D06:** the response parsed and asked for the canonical service ID for the Atlantis-to-Rotterdam route description. The workflow returned clarification and ran neither Phase 3 nor Phase 4. Optional evidence was not required.

## API usage and performance

The 20 calls made one provider attempt each. Usage summed to **86,676 input tokens**, **2,863 output tokens**, and **89,539 total tokens**. Provider latency summed to **56.41 seconds**, averaging **2.82 seconds** per call (range **2.00–4.43 seconds**). There were no automatic retries.

## Tests and integrity

- Focused entity-linking, LLM, agent, and ingestion-optimization tests: **164 passed**.
- Full repository suite: **375 passed, 25 subtests passed**.
- The old schema 4.0 D06 provider tool-call arguments were parsed offline by schema 4.1 with all three zero-length evidence spans accepted.
- Frozen dataset and recovery policy hashes match the pre-run values above. No Phase 3 or Phase 4 algorithms, operational dataset, recovery policy, or Neo4j data were modified.

## Remaining limitations and recommendation

The following formal F4/research requirements remain deferred as instructed and are not claimed as satisfied: independent F3 entity-label review; independently authored and reviewed fresh holdout evaluation; D11 contradictory scalar-plus-compound quantity handling (this F5 response emitted only a compound quantity, so this run did not exercise a contradictory pair); and clarification-content accuracy for M01, M04, and N01. This F5 run verifies M01 and N01’s safe clarification gates, but not the deferred wording-accuracy criterion for all three cases.

**F5 integration recommendation: PASS; proceed to Phase 6.3 development when separately scheduled.** The 20-case integration target and 95% threshold passed with no observed unsafe execution or invalid route. This is not formal research or production readiness. The deferred F4 reviews and fresh held-out evaluation remain required before any formal readiness claim. Stage 6.3 has not been started by this work.
