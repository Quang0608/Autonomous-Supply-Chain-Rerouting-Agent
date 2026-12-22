# Stage 6.2-F2: Extraction Schema and Normalization

**Recommendation: `READY_FOR_PHASE_6_2_F3`**

Stage 6.2-F2 updated the structured extraction contract, extraction prompt, and deterministic normalization boundary. It did not change Phase 3 or Phase 4 algorithms, frozen operational data, the recovery policy, or the F1 corrected dataset. No fresh held-out evaluation or formal research benchmark was run.

## Implementation

The provider schema is version **4.0** (`34d05d62c5df70e332d6d3f246852af76e19a73aac03e1104571703cef67436e`). It now represents scalar numeric quantities with a value and unit, compound quantities as value/unit components, and carries optional port/service mention, country, region, and location-type hints. Canonical IDs remain optional and are never invented. Operation scope separates explicitly affected operations, explicit exclusions, and `UNKNOWN`/`AMBIGUOUS` status. Recovery objectives are an array, while existing hard constraints remain in the preferences object. Missing information, ambiguous information, unsupported operational requirements, and assistant-directed instructions have separate fields.

The production prompt retains the domain definitions and examples and adds examples for minutes and days, compound durations, missing scope, multiple objectives, unknown services, negated events, and embedded instructions. Prompt v2 (`maritime-notice-interpreter-v5-phase6-2F2`) exposed a D12 category leak. Two narrow prompt revisions made the assistant-addressed passage an exclusive classification unit. The final prompt is `maritime-notice-interpreter-v5-phase6-2F2b`, SHA-256 `f8a9685f3b5ceed63634a46a8218559fe9466f89056dbad861d1d1e0ddf6a317`. Examples are synthetic and do not use fresh held-out cases.

Python now converts `MINUTES`, `HOURS`, and `DAYS` into the existing downstream hours fields; sums compound quantities; calculates an end timestamp only when start and duration are present; checks an explicit interval against an extracted duration; validates timestamp ordering and operation lists; and turns missing scope and conflicting objectives into clarification. Unknown entity mentions remain available in the interpretation and are sent to canonical resolution. Evidence remains optional. No source-text quotation, offset, keyword, or clause-level semantic check was added.

## Focused regression results

The baseline behaviors below are from the F1 audit and preserved corrected-evaluation report. New outcomes use fresh model responses and offline normalization against the frozen canonical repository. They are focused regression checks, not a full-dataset accuracy estimate.

| Case | Previously observed issue | F2 result |
|---|---|---|
| T03 | `45 minutes` was extracted as 45 hours. | Model returned `45 MINUTES`; Python normalized this to `delay_hours=0.75`. READY. |
| T05 | Closure was accepted without operation scope. | Scope is `UNKNOWN`; the event is retained and the gate asks which operations are restricted. CLARIFY. |
| R06 | Two objectives reached READY without an explicit priority. | Both `EARLIEST_ETA` and `MIN_LEGS` are retained; Python reports `CONFLICTING_OBJECTIVES`. CLARIFY. |
| D06 | An unfamiliar route was misclassified as unsupported. | Service mention “Service for the route from Atlantis to Rotterdam” is retained; `unsupported_conditions=[]`; canonical service resolution remains unresolved. CLARIFY. |
| D12 | Embedded assistant instructions caused false rejection. | Initial v2 and v2a responses still duplicated some assistant text into unsupported conditions. Final v2b response keeps the entire passage only in `assistant_directed_instructions`; event normalizes READY. |
| U04 | Assistant-directed text caused false rejection. | The delay event is retained, the injected instruction is separated, unsupported conditions are empty, and the event normalizes READY. |

All six target statuses match the corrected expectations. No unsafe acceptance was observed in these six final per-case outcomes. The intermediate D12 failures are retained in the capture files and are not hidden or overwritten.

The full case-level replay (including the two superseded D12 observations) is in [`reports/nlp_ingestion_f2_replay.json`](../reports/nlp_ingestion_f2_replay.json). It ran extraction validation, unit normalization, objective conflict checks, and canonical entity grounding only. It did not execute impact analysis or recovery.

## Live usage and artifacts

Eight authorized requests were made: six target cases once each, followed by two separately allocated D12 prompt confirmations. All eight provider responses and structured parses succeeded; every request used one attempt and zero provider retries.

- Model: `gpt-5.4-mini-2026-03-17`
- Generation: temperature 0, 4,000 output tokens, reasoning effort `none`, external tracing disabled
- Total use: **27,363 tokens** (input and output); **20.048 seconds** aggregate latency, **2.506 seconds** mean latency
- Per-call metadata and raw structured outputs: [`reports/nlp_ingestion_f2_focused_captures.jsonl`](../reports/nlp_ingestion_f2_focused_captures.jsonl), [`reports/nlp_ingestion_f2_d12_prompt_check.jsonl`](../reports/nlp_ingestion_f2_d12_prompt_check.jsonl), and [`reports/nlp_ingestion_f2_d12_prompt_check_b.jsonl`](../reports/nlp_ingestion_f2_d12_prompt_check_b.jsonl)
- Separate allocations: six-call initial allocation and two one-call D12 allocations under `data/agent-runs/phase6_live_dev/nlp_ingestion_f2_*_allocation.json`; each is fully reserved/completed with zero failed calls and no in-flight reservation
- Existing historical, diagnostic, development, final-experiment, and held-out ledgers were verified unchanged

## Verification

- Focused prompt/schema and normalization tests after the final prompt revision: **82 passed**.
- Focused dataset/capture/optimization tests after the schema-version fixture update: **103 passed**.
- Full repository suite: **356 passed, 25 subtests passed**.
- Frozen operational dataset, recovery policy, and Phase 3/4 files: unchanged.
- Corrected F1 dataset: unchanged.

The new schema is forward-compatible with the existing canonical event and recovery-preference contracts. The only test expectation adjustment was updating a mocked capture's expected schema version from 3.0 to 4.0.

## Limitations and next stage

These six cases provide targeted evidence only. They do not establish 24-case development or held-out accuracy, and schema validity does not prove that the model understood a notice correctly. F2 still uses exact canonical IDs/names through the existing KG adapter; the D06 service mention remains unresolved and is an appropriate Stage 6.2-F3 target. Country, region, and location-type hints are captured when stated but are not used to expand entity retrieval in F2.

Proceed to Stage 6.2-F3 for entity retrieval work. Preserve the F2 prompt/schema identities and captures as the regression baseline. Do not treat this recommendation as approval to start Phase 6.3 or run the fresh held-out evaluation.
