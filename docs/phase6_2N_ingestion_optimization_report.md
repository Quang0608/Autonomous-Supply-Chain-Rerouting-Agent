# Phase 6.2-N — Natural Language Ingestion Optimization

## Status and baseline

Implementation is on the existing `phase6-agent-dev` branch. The preserved baseline is commit `dc595c0339ee58651182929837f0ebd25a4e956a`; no commit or branch was created. Baseline prompt version was `maritime-notice-interpreter-v2r-semantic-evidence` (SHA-256 `72fffc4c49fffe8c3828aadc6b29bc58c17a4062dfe343962d80a6a4baada8bf`), structured interpretation schema `3.0`, and the implementation used a large regex/clause-based semantic validator plus exact repository entity resolution. The baseline verification report recorded 138 Phase 6 tests and 288 full-repository tests passing at that time. It documented 32 cumulative paid model invocations and false rejections on D02, D03, D07 and D11. That historical ledger was not reset or reused.

The revised prompt is `maritime-notice-interpreter-v3-natural-language` (SHA-256 `225a8e988a9012764ba4c3e67269b603a691b20145704ba9fc9395b02bd00cd6`); telemetry continues to record prompt version, hash, schema version, raw provider output, parsed output, usage and latency. Pydantic schema version remains `3.0`; changes are field descriptions only. No live calls were made for this implementation, so no production behavior improvement is claimed.

## Architecture changes

The runtime path remains structured extraction → Pydantic validation → evidence and objective checks → canonical entity resolution through JSON or Neo4j repository → canonical scenario validation → Phase 3/4 only when ready. The extractor now communicates operational meanings and fills candidate fields from natural language. It preserves original entity mentions and unresolved facts; Python still owns timezone normalization, duration arithmetic, interval validity, ID grounding, and the execution gate.

The prompt separates port operation restrictions from service suspension and service delay; defines ARRIVAL, DEPARTURE, TRANSSHIPMENT and DEPARTURE_WINDOW; distinguishes disruption duration from additional service lateness; and tells the model not to infer shipment impacts, routes, costs, ETAs, canonical IDs, dates or timezones. It includes nine concise independently authored examples for paraphrases, compound events, missing facts, negation, unsupported conditions, preferences and embedded instructions.

The validator no longer manufactures type/semantics evidence from fixed phrase patterns or requires the same source quotation to be repeated under every field label. A unique exact quote remains repairable when offsets are absent or wrong. Field checks can reuse event-scoped quotes; cross-event or repeated ambiguous quotes still clarify. Event-type phrases outside the narrow deterministic vocabulary now produce a typed `EVENT_TYPE_REQUIRES_VERIFICATION` hold instead of a hard rejection. Explicit negated delays remain a typed clarification. Canonical entity grounding remains exact ID, exact canonical name, or unique service endpoint resolution; conflicts and multiple matches remain unresolved.

## Validation rules

| Rule | Treatment | Safety replacement / regression |
|---|---|---|
| Pydantic schema and supported canonical event shape | Retained | Invalid structures and unsupported event types cannot form a Phase 3 scenario. |
| Required target, timezone-aware interval, operation scope, delay amount | Retained | Missing facts become typed unresolved fields; workflow routes these to clarification. |
| Exact source quote and event association | Retained, evidence tags relaxed | Quotes must occur exactly; unique offsets are derived; cross-event association and ambiguous duplicate quotes hold. |
| Field-specific repeated evidence | Simplified | One event-scoped quote may support several fields; no borrowed quote from another event. |
| Regex event-type and semantics auto-tagging | Removed from normalization | Model labels plus small contradiction/negation guards; unfamiliar patterns require verification. |
| Temporal parsing, interval ordering, duration arithmetic | Retained | Python checks explicit time facts and derives end from explicit start plus disruption duration only. |
| Operation scope and negation checks | Retained, bounded | Explicit exclusions/open operations are not promoted; unrecognized scope clarifies. |
| Numeric delay and preference constraints | Retained | Numeric/currency/time consistency and policy bounds remain deterministic. |
| Entity mention and canonical ID checks | Retained in repository boundary | Exact/unique grounding only; conflicting IDs or names do not pass. |
| Unsupported conditions and prompt injection | Retained | Real unsupported operating conditions fail closed; assistant-directed text is ignored by prompt and cannot grant tool access. |
| Phase 3/4 execution readiness | Retained | Only `validated_scenario` reaches impact analysis; clarification or validation failure cannot invoke either engine. |

Some preference validation and temporal interpretation still use lexical patterns to check numeric scoping, explicit time zones, and negation. They are not a general natural-language entailment system. This remains a limitation and a focus for live evaluation.

## Representative outcomes

- “Ships are prohibited from leaving Singapore” is preserved as a plausible port departure restriction. If the small objective guard cannot verify its event class, it returns a verification clarification rather than a semantic rejection.
- “Service S-1 was suspended for two hours” cannot be relabelled as a two-hour service delay: the observed event class contradicts the extraction.
- “Service S-1 is not delayed” cannot create a positive executable delay; it becomes a clarification hold.
- A quote repeated in the notice or associated with multiple disruption clauses cannot be silently attached to an arbitrary event.
- An exact service ID with a grammatical `Service ` prefix continues through canonical entity resolution; no fuzzy service matching was added.

These are code-path/regression expectations, not new live model observations.

## NLP evaluation suite and methodology

`evaluation/nlp_ingestion/` now contains a source set of 60 notices in eight categories, a 24-case development split and 36-case held-out split, with all six paraphrase groups kept within one split. Expected labels cover event types, missing/ambiguous facts, preference values and execution decision. D01–D12 remain historical integration cases. Expected answers are held in evaluation files and are not imported by the runtime agent.

The replay runner scores saved observations without provider calls and separates provider and parsing failures from semantic outcomes. It reports event-type accuracy, gate accuracy, clarification accuracy, unsupported-condition handling, false acceptance/rejection counts, paraphrase consistency, category denominators, latency and token totals when supplied. It has explicit metric slots for complete exact-event, field, canonical-entity, normalized-interpretation, missing-information and readiness accuracy, but their denominators are zero until corresponding complete gold fields and observations are added. The current gold set does not yet include complete field-by-field values, canonical IDs, or expected Phase 3/4 outputs for every case; those metrics must not be claimed until that gold is extended and independently reviewed. No model outputs have been captured for this new set. No A/B configuration comparison or new held-out result is available.

The baseline prompt and validator are recoverable from Git history and were not duplicated in production. The historical development artifacts are not a controlled prompt-by-prompt capture set for this new dataset. A fair A/B evaluation therefore remains pending. The runner is a saved-output scorer, not a live capture harness.

## Offline verification

The four Phase 6 test files plus new NLP suite tests passed: **141 passed**. The full repository suite passed: **291 passed, 25 subtests passed**. The new tests cover leakage-safe split sizes, evaluation metrics separating provider/parse failures, unfamiliar paraphrase verification hold, and prevention of downstream execution for a negated proposal.

Frozen data and policy integrity checks passed: manifest SHA-256 `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`; all four canonical file hashes match the manifest; recovery policy SHA-256 `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`. No frozen operational dataset, recovery policy, Phase 3/4 algorithm, or benchmark ground truth was edited. Phase 5 benchmark was not run.

## Live evaluation budget proposal

No additional paid requests are authorized or made. A proposed budget for a controlled evaluation is:

| Work | Calls |
|---|---:|
| Original and revised prompt, one capture each for all 60 cases | 120 |
| Two additional development trials on 24 revised-prompt cases | 48 |
| Independent repeat of revised prompt on all 36 held-out cases | 36 |
| Retest D02, D03, D07 and D11 once each after code fixes | 4 |
| One repeat trial for each critical retest | 4 |
| **Proposed total** | **212** |

Validator configurations B/C/D can replay each prompt capture offline; they do not require additional model calls. Before spending this budget, the baseline/revised schema compatibility and full scoring gold should be completed. This is a proposal only and requires separate explicit authorization.

## Limitations and Phase 6.3 readiness

Unfamiliar language can receive a typed verification hold because Python cannot establish semantic entailment. Some event-type/operation/negation checks still use bounded lexical patterns. The new evaluation labels are a first version and do not yet support all requested field-level, canonical grounding or downstream correctness metrics. There are no real model outputs on the revised prompt, and D02/D03/D07/D11 have not been retested live.

**Phase 6.3 is not ready.** It should remain blocked until the evaluation gold is expanded, offline full-suite and integrity checks pass, revised-prompt real-output evaluation is authorized and completed, and D02/D03/D07/D11 are resolved with live outputs.
