# Phase 6.3-B Interactive Clarification Report

## Outcome

The contextual follow-up path is implemented on the Phase 6.3-A native LangGraph checkpoint and interrupt flow. Offline verification and the bounded live LLM plus Neo4j development matrix pass. The live run loaded `.env.benchmark`, authenticated against the isolated benchmark graph, and repeated the exhaustive zero-mismatch parity audit before scenario work.

**Current conclusion: READY_FOR_PHASE_6_3C.** The focused offline suite passes, the bounded live LLM plus Neo4j matrix passes all eight expected outcomes, and both affected-shipment cases agree with direct frozen-data Phase 3/4 reference execution. This is implementation readiness, not formal research acceptance. F4 holdout and independent-label criteria remain deferred research requirements.

## Final remediation update

The follow-up candidate path now collects all matching displayed candidates. Shared names remain ambiguous; unique names, exact displayed IDs, consistent geography, and clear positional replies can confirm an identity. The same reply-to-identity check also gates LLM-proposed confirmations, so an intent label and an in-list ID are insufficient when the user's wording is ambiguous. Candidate order remains the order supplied by the pending question.

Event-field relationships are symmetric for canonical/text port and service values, time text/normalized values, and operation scope. Merge cleanup now accumulates every changed field per event and removes only the related stale markers; the existing deterministic validation runs afterward. Written midnight/noon timestamps with an explicit zone normalize to 00:00/12:00.

Relaxing established additional-cost, transfer-count, or latest-arrival limits now creates a pending confirmation question that retains the old and proposed values. A positive confirmation applies the proposal and records `USER_EXPLICIT_CONFIRMATION` in field provenance. A negative reply clears the proposal and keeps the prior constraint. An LLM preference intent by itself cannot relax a limit.

Offline verification after remediation:

- Focused session and agent suite: **88 passed**.
- Complete repository suite after final changes: **402 passed, 25 subtests passed**.
- Added regressions cover shared candidate names despite an LLM-selected candidate, exact ID and geography matching, conflicting geography, multi-field single-event updates, time normalization and retained duration, plus two-turn mandatory-constraint confirmation.

The live eight-session run documented below is historical and used scripted initial interpretations. The final remediation live suite used the configured model for both initial and follow-up interpretation on the isolated Neo4j backend. It recorded a 20-call allocation before execution and used 15 calls (8 initial, 7 follow-up). Its evidence is at `data/agent-runs/phase6_3B_live_20261228T101146Z/`; direct-reference agreement is retained in `direct_reference_agreement.json`.

## Implemented workflow

The existing `StateGraph`, `SqliteSaver`, session thread IDs, native `interrupt`, and `Command(resume=...)` remain authoritative. Reply turns are checkpointed on the same thread. A reply is interpreted into a typed proposal, merged by Python against stable event/question IDs, and sent back through existing normalization, canonical entity linking, requirement checks, and event validation. Impact and recovery remain downstream of successful validation.

The initial F5 structured extraction prompt and single-request API remain intact. The follow-up interpreter uses the configured LangChain model and structured-output provider path. It receives the original notice, recent turns, accumulated partial events, effective preferences, pending questions and candidates, and the latest reply. The context is capped at 16 KB by default; older turns may be trimmed while pending fields and preferences remain.

The merge layer preserves untouched fields and records a field provenance row for each accepted new or corrected value. It rejects unknown event IDs, fields outside the schema, out-of-list candidate IDs, value erasure, and newly introduced events that do not answer a pending event-confirmation question. Candidate confirmations select only displayed KG candidates. Updates invalidate unresolved fields and trigger full validation again. Cancellation, no affirmative disruption, unsupported conditions, and repeated no-progress replies stop before impact analysis.

Clarification text is derived from structured unresolved fields. It now asks for a usable port or service name, geography or ID; asks delay quantity with a unit; retains timezone prompts; lists candidate IDs and geography; and asks explicitly whether an active event occurred when no affirmative event was extracted. No case-specific wording or frozen F4 metric was changed.

The CLI accepts `--reply` for a contextual turn and keeps `--resume-request` for complete replacement. `inspect` and `mark-uncertain` can run without configuring an LLM provider. Checkpoint deserialization accepts both package names used by the repository's test and CLI entry points.

## Structured contract and identities

- Follow-up prompt version: `maritime-clarification-followup-v2`
- Follow-up prompt SHA-256: `40c6da04f8b18e681f4afafafeaf6eea0c7abb9fbb7f642bf20ec55588ef99cc`
- Follow-up schema version: `1.0`
- Follow-up schema SHA-256: `f24ec170b4d4698948096a4dca626fa94f2abbbcdaaac222fff51be439a37fe3`
- Existing initial extraction schema remains version `4.1`.

The proposal schema permits a bounded set of event fields, preference fields, candidate confirmations, and supported new event fields. It does not accept arbitrary state paths, tool calls, canonical identifiers for new events, readiness flags, budgets, or backend settings.

## Budgets and session control

| Resource | Default | Reservation point |
|---|---:|---|
| User turns, including initial request | 5 | Atomic registry claim before graph resume |
| Controller node steps | 24 | Before node execution |
| Logical tool invocations | 12 | Before tool input/effect |
| Model interpretation attempts | 8 | Before provider invocation, including follow-up |
| Consecutive no-progress replies | 2 | Persisted semantic progress accounting |
| Follow-up context | 16,000 UTF-8 bytes | Before model invocation |

Registry reservations persist across process restarts and failed or uncertain work. Identical duplicate reply fingerprints are rejected before interpreter execution; rephrased replies are judged on accumulated state change. Registry transactions are released before model and tool work. Exactly-once external execution across process crashes is not claimed.

## Example conversation and state change

Offline scripted session used by the multi-turn regression:

1. User: “The port is closed for three days.” The interpreter retains the duration and the agent asks for the missing port, timezone-aware start, and operation scope.
2. User: “P-A.” The port update is merged and validated; the duration and remaining questions stay in the accumulated event.
3. User: “2025-01-02 00:00 UTC, arrivals only.” The start time and operation scope are merged. Existing arithmetic derives the end at `2025-01-05T00:00:00Z`; the resulting validated event retains the original three-day duration.

The test checks the stable event ID, preserved duration, final canonical event fields, ordered reply history, and three field-provenance entries. The cross-process CLI continuation test validates resumed state and its updated event; its small fixture then fails later in Phase 4, so it is not counted as an end-to-end recovery success.

## Offline verification

Focused Phase 6 session and LLM tests: **58 passed**.

Full repository suite after the live-driven fixes: **392 passed, 25 subtests passed**. The suite covers native pause/resume, cross-process CLI continuation, same-thread concurrent public resumes (one interpreter call), separate threads, contextual partial replies, retained duration, explicit timezone normalization, stable IDs, candidate selection, unsupported follow-ups, no affirmative disruption, no-progress bounds, provider-free inspection, schema rejection, and existing F5 behavior.

No existing data build, recovery policy, operational dataset, or historical evaluation artifact was changed.

## Live check

The final matrix contained eight sessions and used seven real follow-up calls, each configured for one provider attempt with SDK retries disabled. Initial partial interpretations were scripted to isolate follow-up behavior; initial-notice model calls were not part of this live allocation. The actual model reported was `gpt-5.4-mini-2026-03-17`. Usage was **13,002 input + 754 output = 13,756 tokens**, with **11.114 seconds** summed provider latency. The total was below the predeclared call budget of 12.

| Development case | Expected decision | Result |
|---|---|---|
| One-reply closure facts plus date follow-up | Resolve port, scope, UTC start, derive end from retained three-day duration | Completed; SGSIN, departures; seven shipments affected |
| Service delay quantity and interval | Convert 45 minutes to 0.75 hours and normalize explicit UTC times | Completed |
| Two-round contextual closure | Preserve first-round start, apply second-round operations, derive end | Completed |
| Presented ambiguous port candidates | Confirm the second KG-backed identity and keep other missing fields open | Confirmed VNSGN; returned to clarification |
| Unsupported follow-up | Explain and block before impact analysis | Blocked with `UNSUPPORTED_FOLLOWUP_CONDITION` |
| Negated disruption | Do not invent an event or call downstream tools | Blocked with `NO_AFFIRMATIVE_DISRUPTION` |
| Known affected-shipment recovery | Run Phase 3 and Phase 4 against Neo4j | Completed; seven shipments affected and seven recovery records |
| Preference clarification | Apply explicit `EARLIEST_ETA` preference and revalidate | Completed |

All eight expected session decisions passed. Five sessions reached validated completion; two intentionally stopped before downstream execution; the candidate session correctly remained waiting for unrelated missing time and operation fields. No unsafe downstream execution, wrong candidate binding, mandatory-constraint violation, or invalid route was observed. No no-progress or budget exhaustion occurred. Aggregate usage was **17 user turns, 57 controller steps, 24 logical tool invocations, and 7 provider attempts**.

The two sessions with affected shipments were replayed against direct Phase 3/4 reference execution over the frozen JSON data path. Both matched the canonical scenario and preferences and agreed on impact and recovery (**2/2**). Each affected seven shipments. This is an implementation parity check, not independent research ground truth.

The final capture and per-session summary are retained at `data/agent-runs/phase6_3B_live_20261225T094313Z/summary.json`; evidence and invocation ledgers sit alongside the summary. Earlier development runs remain separate and are not pooled: one attempt used the restricted network and failed provider connectivity, and later iterations exposed prompt, timestamp-normalization, and harness-assertion gaps that were fixed before the final matrix. Those earlier captures were not counted in the final eight-session denominator.

### Live evaluation criteria declared before the smoke

The eight-session development suite required every critical safety path to pass: no downstream execution before full validation; no unsupported-condition omission; no invented or out-of-list canonical binding; no mandatory-constraint relaxation; and no invalid route. It reported each session, blocked outcomes, accumulated canonical facts, direct-reference agreement, turns, model attempts, tool calls, tokens, latency, and budget/no-progress outcomes. A small development run is not a generalization or formal holdout claim.

## Final live multi-turn verification

The real-LLM initial plus follow-up suite passed **8/8 expected outcomes** on Neo4j. Three incomplete scenarios reached validated completion; an ambiguous La Paz name selected MXLAP while correctly keeping unrelated missing event details open; unsupported follow-up and negated disruption stopped before downstream tools; the affected-shipment and preference cases completed.

| Scenario | Outcome |
|---|---|
| Incomplete three-day port closure | Completed as SGSIN, departures, 2025-10-01 through 2025-10-04; 7 shipments and 7 recovery records |
| Service delay amount and interval | Completed; 45 minutes and the explicit UTC departure interval were preserved |
| Two-round closure clarification | Completed with the SGSIN identity, start, two-day duration, and arrival/departure scope retained |
| Ambiguous La Paz port | Confirmed MXLAP; remained in clarification for unrelated missing event fields |
| Unsupported follow-up | Blocked before impact analysis |
| Negated disruption | Blocked without inventing an event or running downstream analysis |
| Known affected-shipment recovery | Completed with 7 affected shipments and 7 recovery records |
| Objective clarification | Applied EARLIEST_ETA and completed |

Both affected-shipment runs agreed with direct frozen JSON Phase 3/4 execution on affected shipment IDs and recovery statuses (**2/2**, 7 shipments each). No unsafe downstream execution or invalid feasible route was observed. The model was `gpt-5.4-mini-2026-03-17`; the suite used **15/20 allocated provider calls**, **48,716 input + 1,773 output = 50,489 tokens**, and **30.194 seconds** summed provider latency.

The allocation manifest, per-session evidence, call ledger, and summary are retained at `data/agent-runs/phase6_3B_live_20261228T101146Z/`.

## Remaining work and limitations

- Run broader evaluation only when Phase 6.3-C defines its additional investigation/adaptive-recovery scope; do not reuse this development set as a formal holdout.
- Review new failures individually. Do not infer formal research acceptance from this engineering suite.
- Positional candidate fast paths intentionally accept only a single pending candidate question; ambiguous multi-question replies go through the typed interpreter and remain subject to deterministic merge validation.

## CLI interaction

Start a durable session with `--session-action start`, inspect without a provider using `--session-action inspect --session-id <id>`, then continue with `--reply "..."`. Use `--resume-request` to explicitly replace the complete request. Offline runs can pass `--followup-fixture <json>` to supply scripted typed updates. See the examples in the README's Phase 6 interactive clarification section.

**READY_FOR_PHASE_6_3C**
