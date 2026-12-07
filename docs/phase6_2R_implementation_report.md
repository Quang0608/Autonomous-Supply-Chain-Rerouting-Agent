# Phase 6.2-R Implementation Report

> Historical Phase 6.2-R status. The final hardening, benchmark diagnosis and current readiness decision are superseded by [Phase 6.2-F final verification](phase6_2_final_verification_report.md).

## A. Baseline

- Branch: `phase6-agent-dev`
- Starting and current implementation base: `320d3081c8dd28586864d51aef24ee9c74e945cd` (`implement LangGraph foundation and deterministic tool integration`). The branch began clean; this report and the hardening changes are uncommitted.
- Python: 3.12.1. Tested environment: LangChain Core 1.9.1, LangChain OpenAI 1.8.7, LangGraph 1.2.25, Pydantic 2.14.4, Neo4j driver 5.28.8, OpenAI SDK 3.65.0, pytest 9.2.0. `pip check` passes.
- Git line-ending configuration: `core.autocrlf=true`; there is no repository `.gitattributes` rule normalizing the protected JSON files. Tracked protected files are LF in Git and CRLF in the working tree.
- Frozen research dataset manifest: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46` (verified).
- Recovery policy: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0` (verified).

Clean-baseline results before edits: Phase 6.1/6.2 focused suite 68 passed; full suite 199 passed, 7 failed, 11 errors, and 25 subtests passed. The same pre-existing failures remain after changes; final full-suite result is 219 passed, 7 failed, 11 errors, 25 subtests passed.

## B. Hardening architecture

Added `src/maritime/agent/semantic.py` as a bounded, field-specific grammar and verifier. It independently checks event types, operation scopes, service semantics, source-grounded timestamps, numeric durations, and preference evidence. The verifier compares source-derived canonical values with model proposals. It is intentionally not described as a general natural-language entailment proof.

The interpreter continues to be injected through the existing Phase 6 workflow. `interpretation.py` resolves canonical IDs and mentions independently, detects disagreement, and retains ambiguity/unknown results for clarification. `workflow.py` merges explicit and extracted preferences field by field and preserves model-attempt failure telemetry. Failed/ambiguous input cannot enter Phase 3; Phase 4 remains gated on successful nonzero impact. Phase 3/4 algorithms, policy, and schemas were not changed.

## C. Semantic checks implemented

- Evidence quotations must be nonblank and exact; offsets must identify the quoted span; repeated ambiguous quotes need offsets; field attribution and clause association are checked.
- Supported numeric duration phrases parse to decimal hours, including integer/decimal hours, minutes, days, and a bounded written-number vocabulary. The parsed source amount must equal the proposal.
- Event type, closure scope, explicit exclusions, delay-vs-suspension distinction, departure-window semantics, and delay duration are checked independently.
- Supported explicit ISO timestamps and written calendar expressions normalize to UTC. UTC calendar-day intervals use half-open boundaries; explicitly inclusive ranges advance the exclusive end deterministically. Explicit start-plus-duration derives an end in Python. Unsupported timezone/relative-date expressions clarify instead of using machine time or guessed local time.
- Preference values require field-specific supporting phrases. Unrelated numeric text does not establish a preference. Supported explicit and extracted values are normalized before conflict comparison; nonconflicting fields merge, conflicts clarify, and unspecified values retain defaults.
- Compound notices are checked conservatively for supported disruption-bearing clauses, duplicates, missing events, and cross-associated evidence. If one material event is unresolved, the combined scenario is held.

The grammar deliberately has coverage limits. Novel phrasing, indirect implication, and ambiguous language may result in clarification or rejection. This is the fail-closed tradeoff for executable event input.

## D. Entity resolution and routing

Port/service IDs and textual mentions are resolved independently against the configured canonical repository and compared. Exact IDs, case-normalized IDs, exact names, and unique service endpoint pairs are supported. The resolver does not fuzzy-match. Ambiguous and correctable unknown targets produce clarification with candidate data when available; canonical repository corruption remains an execution error. Conflicting ID/name pairs are not resolved by preferring the model-proposed ID.

Candidate-local unresolved fields are carried into graph validation. Ambiguity, missing time/timezone/scope/duration, and preference conflicts terminate with `CLARIFICATION_REQUIRED`, null affected membership, and no Phase 3/4 call. Unsupported/contradictory values and infrastructure failures remain distinguishable. A valid operator-intervention outcome remains a completed analysis.

## E. Model attempts and telemetry

`llm.py` records observable per-attempt timestamps/duration, provider and requested/returned model where available, prompt version/hash, schema version, raw response, parsed output, parse/provider failure, usage metadata, and disposition. Observable usage is aggregated only from observed provider metadata. SDK-internal retry counts/usage that the integration cannot observe are marked unavailable. Invocation-local exception telemetry is persisted by the workflow, preventing an earlier request's mutable `last_call` data from being attributed to a later failure. No model response is fabricated on error and no fallback to the mock is performed.

Configuration validation bounds timeout, token limit, provider/model selection, retry count, and interpretation attempts. Offline tests cover these behaviors. The invocation path is synchronous; concurrent use of one interpreter instance is not claimed.

## F. Tests and regression

- Focused Phase 6 agent/LLM tests after hardening: 88 passed.
- Full repository suite: 219 passed, 7 failed, 11 errors, 25 subtests passed.
- `pip check`: passed.
- Live same-case JSON/Neo4j agent parity: passed; see [backend parity report](phase6_2_neo4j_json_parity.md).
- Live LLM smoke tests: not run because no OpenAI credential was configured in the process and no authorized model-call budget was supplied. No paid API calls were made.

New offline tests cover value/evidence contradictions, dates/timezones/durations, operation widening, event-type mismatch, entity conflicts and ambiguity, operational canonical repository resolution, preference evidence and fieldwise merge, unresolved candidate fields, omitted/duplicate compound events, attempt usage aggregation, error evidence persistence, and stale telemetry prevention.

## G. Existing benchmark failures and root causes

All benchmark failures were reproduced on the clean baseline and remain unrelated to this patch. Protected evidence was not edited to clear them.

1. Eleven benchmark v2 setup errors and one SC-007 test failure stop at `SC-007: candidate revision hash mismatch`. The candidate metadata pins byte hashes for its notice/scenario inputs. Git stores these tracked files as LF, but this Windows checkout materializes them as CRLF (`git ls-files --eol` and `core.autocrlf=true`). The tests hash working-tree bytes. The same content therefore hashes differently; the test cannot load the candidate. Resolve in a separately reviewed portability/provenance change, preserving the frozen bytes and pins.
2. Six other benchmark/provenance tests fail because the checked-out `examples/phase5/SC-002/scenario.json` hashes to `c89a10f4...`, while the frozen input verifier expects `72676b7a...`. Its Git blob is the expected LF content; checkout conversion changes the working bytes. This triggers the initial frozen-input guard, including where a test expected a later “explicit approval” error.

The remaining six benchmark failures plus eleven setup errors are the same groups as the baseline; none are newly introduced. Do not modify benchmark references, expected outcomes, SC-005 evidence, or dispositions to work around line-ending translation. No benchmark approval/freeze was performed.

## H. Preservation and isolation

The required dataset manifest and policy SHA-256 values still match. No protected benchmark, historical, SC-005, dataset, or policy file is modified in Git status. New parity artifacts were written only under ignored `data/agent-runs/phase6_2r_parity/`. Runtime changes add no evaluator imports or access to hidden references. Import guards remain application-level checks, not OS-level filesystem isolation.

## I. Live verification status and next local command

Implementation readiness is established for the offline hardening paths and JSON/Neo4j parity. Live provider/model compatibility and interpretation quality remain unverified. After configuring a model identifier supported by the authorized OpenAI project and loading the credential through the user's local secret manager or environment (never commit `.env`), run an independent development notice:

```powershell
$env:AGENT_LLM_MODEL = '<authorized-model-id>'
# Load OPENAI_API_KEY from your local secret manager into this process.
.\.venv\Scripts\python.exe scripts/phase6_agent.py `
    --interpreter llm `
    --notice-file examples/phase6/dev_notice.txt `
    --backend json
```

The command uses the configured bounded timeout/output/retry settings and writes the model evidence under the runtime artifact directory. It must be run only with an approved request budget. The model identifier does not silently change on provider failure.

## J. Files changed

- Added: `src/maritime/agent/semantic.py`, `scripts/phase6_2r_backend_parity.py`.
- Modified: `src/maritime/agent/evidence.py`, `interpretation.py`, `llm.py`, `models.py`, `workflow.py`, `tests/test_phase6_agent.py`, `tests/test_phase6_llm.py`, `docs/phase6_architecture.md`.
- Added reports: this file and `docs/phase6_2_neo4j_json_parity.md`.

## K. Git state

Branch remains `phase6-agent-dev`; HEAD remains `320d3081c8dd28586864d51aef24ee9c74e945cd`. Changes are uncommitted. No branch was created, and no commit or push was made.

## L. Milestone decision

**PARTIAL — LIVE OR BACKEND VERIFICATION BLOCKED**

Semantic hardening, offline tests, and direct JSON/Neo4j same-scenario agent parity are verified. Live LLM provider verification remains blocked pending a configured authorized credential/model and request budget. The pre-existing Windows line-ending benchmark failures also remain open.
