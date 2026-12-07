# Phase 6.2-F Final Verification Report

## A. Baseline

- Repository: `Quang0608/Autonomous-Supply-Chain-Rerouting-Agent`.
- Branch: `phase6-agent-dev`.
- Starting HEAD: `a8bf00d8f550544c4b1221e236e1d1e3482f7247` (`phase6.2 remediation`).
- Starting working tree: clean. No user changes were present to overwrite.
- Python: 3.12.1. Installed versions: LangGraph 1.2.25, LangChain Core 1.9.1, langchain-openai 1.8.7, Pydantic 2.14.4, OpenAI SDK 3.65.0, Neo4j driver 5.28.8, pytest 9.2.0, python-dotenv 1.2.4.
- Git line-ending setting: `core.autocrlf=true`.
- Previously reported baseline: 88 Phase 6 tests passed; full suite 219 passed, 7 failed, 11 errors, and 25 subtests passed.
- The configured local `.env` selects provider `openai`, model `gpt-5.4-mini`, credential variable `OPENAI_API_KEY`, timeout 60 seconds, output limit 4,000 tokens, temperature 0, one provider retry, one interpretation attempt, and disabled tracing. Credential presence was checked without displaying its value. Presence did not authorize a paid request budget.
- The existing Neo4j service was reachable; the expanded comparison completed against the running database without restarting or modifying it.

## B. Configuration and provider compatibility

The CLI now loads only repository-root `.env` through `python-dotenv`, with `override=False`; process environment variables therefore win. `.env` remains ignored and `.env.example` contains no secret. The model selection remains configurable and is not hardcoded into graph construction.

The installed `ChatOpenAI` factory constructs for the selected model and the `ProviderInterpretation` Pydantic schema successfully builds LangChain structured output with `method="json_schema"` and `include_raw=True`, without network access. The configured model parameters are temperature 0, `reasoning_effort="none"`, a 4,000 token cap mapped to the Chat Completions token-limit field, 60-second timeout, and one configured provider retry. A dedicated test checks factory settings and schema-chain construction. This confirms local SDK configuration compatibility only; it does not confirm the user's OpenAI project can invoke the model.

Prompt version is `maritime-notice-interpreter-v2r-semantic-evidence`, SHA-256 `c8d6bd8380899096b73e01410bf59d623b5a892054f3fdc9abfa56cd7e6ca531`; structured interpretation schema version is `3.0`. The official [GPT-5.4 mini model documentation](https://developers.openai.com/api/docs/models/gpt-5.4-mini) lists structured outputs and temperature support. Actual project entitlement was not tested.

The live suite requires `--execute`, a call ceiling from 1 to 12, one interpretation attempt per case, and it forces provider retries to zero. No API call was made: no maximum paid-call budget was authorized. Live provider reliability, model response correctness, actual token/latency usage, and natural-language-to-Neo4j execution remain unverified.

## C. Reproduced defects

| Finding | Result | Correction / verification |
|---|---|---|
| A quoted positive keyword accepted despite negation | Reproduced in direct verifier tests | Clause-scoped negation checks reject or clarify negative event predicates, operation scopes and preferences. |
| Decimal/fractional timestamp punctuation split a clause | Reproduced | One clause segmenter preserves decimal points and fractional seconds; targeted tests pass. |
| Multiple duration matches were always summed | Reproduced | Duration parser accepts explicit additive forms, supports written quantities, rejects ranges/alternatives/approximation/negative values, and recognizes revised-to values conservatively. |
| Delay value could be borrowed from the affected-window duration | Reproduced | Numeric verification checks the operational role of the source phrase; swapped window/delay evidence is rejected. |
| Written and ISO calendar ranges could diverge | Reproduced | Both use half-open UTC calendar-day rules; explicit timestamp ends are retained without adding a day. |
| Multiple target events in one sentence could be omitted | Reproduced | Coordinated repeated target/predicate clauses are separated; operation lists for one port remain one event. Detectable omissions hold execution. |
| Explicit supported preference could be omitted | Reproduced | LLM-mode validation checks clearly supported preference phrases even when extracted preferences are empty; fieldwise preference merge remains in place. |
| Rejected candidate might proceed to engines | Reproduced with an injected LLM-mode proposal | Graph regression confirms no Phase 3/4 tool calls and null impact membership for a negated event. |
| Historical staging commit could be mistaken for current agent HEAD | Reproduced in manifest logic | Verifier accepts an available historical generation commit while requiring all current frozen artifact, policy, scenario and evidence identities to match. No staging manifest was regenerated. |

## D. Semantic hardening

`semantic.py` now uses the same clause boundaries for evidence association, negation context and supported compound-event detection. It checks quotation offsets, event predicate support, operation exclusions, service departure-window semantics, temporal normalization, numeric evidence and preference evidence. Duration quantities normalize through seconds before conversion to Phase 3 delay hours, allowing ordinary decimal representations such as one minute without treating alternative durations as additive. Explicit inclusive date-only ranges normalize to `[start, midnight-after-final-day)`; exact timestamp boundaries are never advanced.

The supported grammar is intentionally narrow. It does not establish arbitrary-language entailment or general-purpose negation scope. Phrases outside the tested operational grammar must be clarified or rejected. Compound completeness covers explicit repeated disruption predicates and coordinated targets but does not prove that every implicit multi-event notice has been fully interpreted. A live model may be over-cautious; false-rejection rates are unavailable until the independent live suite is authorized and run.

The new offline suite includes negation, operation exclusions, numeric durations, duration roles, fractional timestamps, inclusive date intervals, multiple events, preference omissions, and fail-closed graph routing. Full Phase 6 tests pass.

## E. Live LLM results

No live model execution occurred. Therefore:

- Actual API invocations: 0; provider success/failure and model parse rates: not evaluated.
- Raw LLM exact event-set and field agreement: unavailable, denominator 0.
- Correct acceptance/rejection/clarification, false acceptance and false rejection: unavailable, denominator 0.
- End-to-end model-driven impact/recovery correctness: unavailable.
- Actual model ID returned, provider request IDs, latency and tokens: unavailable; no values are fabricated.
- Estimated cost: unavailable; no pricing estimate is supplied.

The independently authored suite is in `examples/phase6/live_dev/`. It contains 12 notices and separate expected semantics for closures, suspension, delay, compound input, clarification, unknown service, preference merge, inclusive dates, negation, unsupported capacity, decimal/additive delay, and prompt injection. `scripts/phase6_live_smoke.py` passes only the notice and structured caller preferences to the agent; it persists and hash-checks runtime evidence before reading expected semantics. The suite has an opt-in flag and a maximum call budget. Its code and request-boundary tests passed, but its live metrics are not results.

When a maximum of 12 calls is authorized, the bounded local command is:

```powershell
.\.venv\Scripts\python.exe scripts/phase6_live_smoke.py --execute --max-calls 12
```

The configured `.env` supplies the selected model and local key. Do not put the key in chat, command arguments, or a report. Reduce `--max-calls` and select cases with `--case D01` etc. for a smaller authorized run.

## F. Development evaluation

The expected notice semantics were authored independently of model output and are not passed in the public request. The suite's observable API, parsed-output, raw field agreement, execution-gating, clarification, and end-to-end metrics are defined by the runner. None has a live denominator yet. The suite is a development diagnostic, not formal benchmark evaluation.

## G. Backend parity

The existing Neo4j parity test was expanded to five paired JSON/Neo4j runs using the same mock interpretation and trusted dataset/policy identities. All five comparisons passed with zero semantic differences:

| Scenario | Preference | Membership and outcome |
|---|---|---|
| VNSGN departure closure | EARLIEST_ETA | `SHIP-000001`, `RECOVERED` |
| Same closure | MIN_COST | `SHIP-000001`, `RECOVERED` |
| Same closure | MIN_LEGS | `SHIP-000001`, `RECOVERED` |
| AEABU arrival closure | EARLIEST_ETA | Verified empty membership; Phase 4 skipped |
| Service delay plus later arrival closure | MIN_COST | Verified empty membership; both events passed to Phase 3; Phase 4 skipped |

The compound case's chosen windows affect no shipment, so it does not demonstrate compound recovery or Phase 4 parity. Delay absorption, operator intervention and scoped non-recovery were not included in this expanded live Neo4j matrix, although existing offline/JSON tests cover the supported outcome distinctions. The machine-readable evidence summary is `docs/phase6_2_neo4j_json_parity.json`; full runtime outputs remain under ignored `data/agent-runs/phase6_2r_parity/`.

No LLM-driven Neo4j request was made because it would incur a paid request without an authorized budget. Deterministic backend parity and LLM interpretation quality are separate results.

## H. Benchmark integrity and provenance

The pre-remediation benchmark failures were reproduced in a clean scratch clone of the starting HEAD with `core.autocrlf=true`. Exact inventory:

**Failures (7):**

- `test_sc007_absorbed_delay_preserves_destination_eta_and_deadline` — candidate revision byte-hash check failed.
- `test_all_technical_reviews_ready_with_human_dispositions_preserved` — blocked at SC-007 candidate revision hash.
- `test_regeneration_preserves_manual_annotations_and_metadata` — frozen SC-002 Phase 5 scenario hash failed.
- `test_explicit_human_approval_and_frozen_guard` — the hash error occurred before the expected explicit-approval rejection.
- `test_frozen_baseline_exact_agreement_and_production_hash` — frozen SC-002 scenario hash failed.
- `test_report_regeneration_retains_sc005_diagnostics_and_decision` — frozen SC-002 scenario hash failed.
- `test_candidate_generation_preserves_existing_sc005` — frozen SC-002 scenario hash failed.

**Errors (11):**

- `test_all_candidates_and_frozen_artifact_identities`
- `test_historical_reconciliation_preserves_feasibility_and_resolves_eta`
- `test_bounded_and_supplementary_evidence_are_distinct`
- `test_clarification_missing_fields_and_input_isolation`
- `test_verified_no_impact_exact_match_and_undefined_ratios[SC-006]`
- `test_verified_no_impact_exact_match_and_undefined_ratios[SC-012]`
- `test_verified_no_impact_exact_match_and_undefined_ratios[SC-013]`
- `test_mixed_recovery_scores_and_compound_leg_causes`
- `test_event_equivalence_and_missing_scope`
- `test_route_feasibility_rank_and_abstention_are_separate`
- `test_manifest_gate_and_digest_mismatch`

The 11 errors and the first two listed failures originated in the SC-007 candidate revision hash check: pinned candidate input hashes were compared against Windows-translated working-tree bytes. The other five failures reached the Phase 5 frozen-input guard and found the CRLF checkout of `examples/phase5/SC-002/scenario.json` instead of its pinned LF bytes. The checked-in comparison records for SC-002 and SC-012 also pinned the LF scenario bytes; those checkout conversions caused dependent comparison/membership failures. No protected content or expected result needed revision.

The staging manifest records historical generation commit `9066e1e64f705f1337aa30e94548113f72942912`; that object exists in Git. Development HEAD is intentionally not forced to equal it. Current artifact and policy identities still have to match exactly. The original staging manifest was not regenerated or modified.

`.gitattributes` now has narrow file/path rules for the mixed LF/CRLF hash-pinned inputs, comparison records, selected reports and SC-005 diagnostics. A scratch clone with `core.autocrlf=true` checked all 24 historical pins and 11 B1.1 discrepancy pins with zero mismatches. The benchmark v2 suite then passed 60/60; staging manifest contents match the current artifacts except for the intentionally historical workspace commit field.

No historical prose or structured content, expected outcomes, human dispositions, SC-005 findings or scoring semantics were edited. Only byte-level newline materialization was corrected where exact pins required it, and the verifier's historical provenance comparison was corrected. Benchmark approval/freeze was not attempted.

## I. Evidence and security

The dataset manifest SHA-256 is `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`. The recovery policy SHA-256 is `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`. Benchmark frozen-input checks and exact artifact pins pass. Neo4j parity traces include runtime evidence hashes and per-run IDs.

The live runner persists each actual response and verifies evidence hashes before comparison. The existing evidence store redacts credential-shaped fields and known environment secret values; the live runner suppresses exception text from console errors. Runtime model telemetry remains attempt-scoped and only aggregates observed provider usage. No token or cost fields were invented. Runtime import guards and path checks remain application-level safeguards; they do not provide OS-level filesystem isolation. Hidden benchmark expected records are kept in an evaluation-only sibling file and are not imported by agent modules or passed in requests.

## J. Regression

- Starting targeted Phase 6 baseline: 88 passed.
- Final targeted Phase 6 suite (agent, LLM, hardening and live-runner tests): 125 passed.
- Phase 3/Phase 4 production subset: 30 passed, 6 subtests passed.
- Benchmark v2 tests after portability/provenance remediation: 60 passed.
- Full repository suite after implementation: 275 passed, 25 subtests passed, zero failures/errors.
- `pip check`: passed.
- `git diff --check`: passed; Git emitted only newline-conversion advisory warnings for ordinary text files.

The starting full suite's 7 benchmark failures/11 errors are eliminated. No new deterministic regression was observed. This full-suite result was rerun after the final live-runner metric and retry-budget tests were added.

## K. Preservation

Frozen dataset manifest and recovery-policy hashes match the required values. Phase 3 and Phase 4 production source and algorithms were not changed. Canonical data, policy and benchmark expected outcomes were not changed. All 24 historical pins and 11 discrepancy-resolution pins reproduce in a scratch checkout. The staging manifest is unchanged and still not freeze-eligible. SC-005 remains `INCONCLUSIVE`; the 15 benchmark scenarios retain explicit human-approval blockers. No human disposition was changed, and no benchmark was approved or frozen.

## L. Remaining limitations

- **Code correctness:** The supported semantic grammar is conservative, cannot prove arbitrary linguistic entailment, and has not yet been measured against live model proposals. Compound completeness is bounded to recognizable patterns.
- **Live integration:** No paid OpenAI call or model-driven Neo4j execution occurred without a bounded authorized budget. Model access/entitlement and actual response quality remain unverified.
- **Backend coverage:** Expanded paired parity passes five cases; no live Neo4j comparison for operator intervention, delay absorption or scoped non-recovery was added.
- **Benchmark governance:** Technical integrity passes, but all 15 scenarios still require explicit human approval; SC-005's `INCONCLUSIVE` disposition remains unresolved. No release freeze or formal evaluation is authorized.
- **Deferred isolation:** Application-level controls are not process/filesystem sandboxing. Durable execution and stronger runtime/evaluator isolation remain later work.

## M. Files changed

- Semantic/runtime code: `src/maritime/agent/semantic.py`, `src/maritime/agent/workflow.py`, `src/maritime/agent/llm.py`, `scripts/phase6_agent.py`.
- Live development: 12 independent notices, cases and separate expectations under `examples/phase6/live_dev/`; `scripts/phase6_live_smoke.py`; `tests/test_phase6_live_smoke.py`.
- Regression: `tests/test_phase6_final_edges.py`; additions to `tests/test_phase6_llm.py`.
- Backend parity: `scripts/phase6_2r_backend_parity.py`, `docs/phase6_2_neo4j_json_parity.md`, `docs/phase6_2_neo4j_json_parity.json`.
- Dependency/config: `requirements.txt`, `requirements-py312.lock`, `.env.example`, `.gitattributes`.
- Benchmark maintenance: `evaluation/benchmark_v2/release/build_manifest.py` and `evaluation/benchmark_v2/tests/test_b1_contract.py`; newline-only working-tree byte corrections to the specifically pinned artifacts listed in `.gitattributes`.
- Reports: this report, `docs/phase5_benchmark_integrity_diagnosis.md`, and updated `docs/phase6_architecture.md`.

## N. Git status

Branch remains `phase6-agent-dev`; HEAD remains `a8bf00d8f550544c4b1221e236e1d1e3482f7247`. Changes are uncommitted. No branch was created; no commit or push was made. The working tree includes implementation files, test additions, reports, a path-specific `.gitattributes`, and exact newline-byte working-tree corrections for protected hash-pinned evidence. The user should review these changes before any commit.

## O. Readiness decision

**Agent readiness: `NOT_READY_FOR_PHASE_6_3`** — semantic defects are covered offline and JSON/Neo4j parity passes, but the required real provider call and end-to-end natural-language execution remain unverified. The independent live suite is prepared but unexecuted because no paid-call ceiling was authorized.

**Benchmark readiness: `BENCHMARK_GOVERNANCE_PENDING`** — technical integrity is verified, but explicit scenario approvals and the unresolved SC-005 disposition are still pending. The benchmark remains not freeze-eligible. No formal evaluation was performed.
