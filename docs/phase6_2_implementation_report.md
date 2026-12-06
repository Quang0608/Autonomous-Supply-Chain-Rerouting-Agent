# Phase 6.2 implementation report

## A. Baseline

Implementation continued on `phase6-agent-dev` at `3935be99bffd64cea555364dda547c12537c7910`. The Phase 6.1 files and uncommitted work were present before this phase. Python is 3.12.1. The existing Phase 6.1 test baseline passed 57/57. The live Neo4j endpoint was reachable on port 7688 and the earlier Phase 6.2 entry audit confirmed the operational parity attestation. The known repository-wide baseline still has benchmark candidate/reference and staging-manifest identity failures. The staging manifest pins commit `9066e1e64f705f1337aa30e94548113f72942912`, while the workspace HEAD is `3935be99bffd64cea555364dda547c12537c7910`.

The frozen research dataset manifest still hashes to `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`. The recovery policy still hashes to `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.

The environment has LangGraph 1.2.25, LangChain Core 1.9.1, Pydantic 2.14.4, LangChain OpenAI 1.8.7 and OpenAI SDK 3.65.0. The resolved Python 3.12 dependency set is in `requirements-py312.lock`. Provider structured-output construction was verified locally without making a network request.

## B. LLM architecture

`LangChainNoticeInterpreter` implements the Phase 6.1 `NoticeInterpreter` protocol. It uses LangChain Core's structured-output interface and a single configured OpenAI chat provider. The typed provider result contains partial events, unresolved fields, unsupported conditions, clarification questions, and typed optional recovery preferences. It supports dependency-injected model doubles. The existing mock interpreter remains the default CLI mode.

Configuration uses `AGENT_LLM_PROVIDER`, `AGENT_LLM_MODEL`, `AGENT_LLM_API_KEY_ENV`, `AGENT_LLM_TIMEOUT_SECONDS`, `AGENT_LLM_MAX_OUTPUT_TOKENS`, `AGENT_LLM_TEMPERATURE`, `AGENT_LLM_MAX_RETRIES`, and `AGENT_LLM_MAX_ATTEMPTS`. The provider defaults to OpenAI. Model ID must be explicitly set. Runtime tracing to external services is disabled. Credentials are read by name from the process environment. [.env.example](../.env.example) has empty local-only values.

## C. Structured interpretation schema

The Phase 6.1 partial event schema now holds entity mentions separately from canonical IDs, nullable time fields, optional event duration, explicit delay duration, exact quote evidence and offsets, missing fields, and unsupported conditions. Provider structured output uses those Pydantic event types. Preference extraction has nullable typed fields, which are passed through the existing `RecoveryPreferences.from_mapping` implementation.

The runtime checks required fields independently of the model's own unresolved list. Empty or incomplete extraction cannot reach Phase 3. It treats missing timestamps, operation scope, entity and delay as clarification cases. Contradictory event fields and unsupported conditions fail validation. Valid timestamps are timezone-aware, normalized to UTC, checked for positive half-open interval duration, and only then serialized into the Phase 3 scenario. A stated event duration is added deterministically in Python.

## D. Prompt design

Prompt version: `maritime-notice-interpreter-v1`. Prompt SHA-256: `82e04a44d42261605152027436e3fd0442c6209ebd7ccba59d2028ad696d3c9a`. The prompt defines supported events, explicit closure operations, departure-window service semantics, interval boundaries, evidence quotes, separate delay windows and durations, preference vocabulary, and untrusted notice handling. It directs the model not to invent identifiers or temporal details, execute tool logic, calculate route outcomes, or relax constraints.

## E. Semantic validation

Evidence quotations must be literal notice substrings. Character offsets, when present, must identify the exact quoted range. Per-field evidence is required for LLM-produced event values. Runtime checks also validate event type compatibility, operation scope, exact canonical identity, timezone-awareness, duration, delay range and unsupported conditions. Deterministic values such as an end timestamp derived from an explicit start and duration are calculated in Python.

Quote and offset checks establish source presence, not semantic entailment. Preference values receive deterministic phrase and value checks. General natural-language reasoning errors can still occur and require clarification or fail-closed validation.

## F. Entity and preference resolution

Entity mentions are resolved against repository port and service rows. Matching supports exact canonical IDs and case-insensitive canonical names. An origin/destination mention resolves only when that pair identifies a single service. Multiple matches do not select an arbitrary entity. Phase 3 and 4 retain the same configured repository and dataset identity.

Explicit structured preferences override extracted natural-language preferences only when they do not conflict. A direct conflict produces clarification. Extracted preferences are validated by the existing preference parser and deterministic text checks. Mandatory deadlines and route constraints remain controlled by the deterministic engines.

## G. LangGraph integration

The Phase 6.1 `StateGraph` remains in place. The configured mock or LLM interpreter is injected at graph construction. The interpretation evidence artifact includes the parsed output, observable raw provider response, prompt version and hash, requested and returned model names where present, provider request ID, usage metadata where returned, attempt count, latency and parse failure details. Entity lookup occurs before canonical scenario construction when an event supplies a mention rather than an ID.

Existing routing is preserved. Incomplete input terminates in clarification without Phase 3 or Phase 4. Invalid or unsupported input fails closed. Complete input reuses the same production adapters and evidence store. Final recovery text remains deterministic.

## H. Demonstration runs

The Phase 6.1 fixture demonstrations remain mock runs. Offline provider and graph tests use fake structured responses and do not call a model API.

No live LLM demonstration was run. The environment has no `OPENAI_API_KEY` configured. No real model inference, API cost or token use was generated.

## I. Model telemetry

Fake provider responses verified capture of requested and returned model ID, prompt hash/version, provider request ID, input/output token usage, raw structured response, and latency. Fields absent from a real provider response remain null. External tracing is disabled. The system does not request or persist chain-of-thought.

## J. Tests and regression

The targeted Phase 6.1 and Phase 6.2 suite passes **68 tests**. Coverage includes typed provider output, metadata capture, bounded retries, parser failure, missing credentials, exact entity resolution and ambiguity, evidence quotations, timezone normalization and clarification for naive timestamps, deterministic duration arithmetic, preference evidence, and prompt-injection content. `pip check` reports no broken requirements, and `git diff --check` passes.

The full repository suite reports **199 passed, 7 failed, 11 errors, and 25 subtests passed**. The failures/errors are in existing `evaluation/benchmark_v2` candidate, provenance, frozen-manifest, and artifact-integrity tests; they are consistent with the known baseline pin mismatch, which records commit `9066e1e64f705f1337aa30e94548113f72942912` while HEAD is `3935be99bffd64cea555364dda547c12537c7910`. Existing failures include SC-007 candidate hash/provenance checks and SC-002 frozen-reference hash checks. No benchmark references or manifests were modified to mask these failures. New and Phase 6.1 targeted suites pass.

Live LLM smoke tests remain blocked by absent credentials and an unset usage budget. To run one explicitly configured development smoke test:

```powershell
$env:AGENT_LLM_MODEL = "<model-id-enabled-for-your-OpenAI-project>"
$env:OPENAI_API_KEY = "<local-secret>"
.\.venv\Scripts\python.exe scripts/phase6_agent.py --interpreter llm --notice-file examples/phase6/dev_notice.txt --backend json
```

## K. Preservation verification

Frozen dataset and policy hashes match their required values. No Phase 3 or Phase 4 implementation, policy, benchmark reference, expected behavior, review disposition, historical ground truth or SC-005 diagnostic artifact was modified. The known benchmark pin and staging-manifest inconsistencies remain unresolved and are separate from Phase 6.2.

## L. Known limitations

Live model quality and provider compatibility have not been verified with a real API request. Provider retries are bounded, but no separate semantic repair call is enabled. Date-only and relative-date conventions are not inferred without authorized context. Quote checks do not prove semantic entailment. Entity resolution deliberately avoids approximate matching. Application-level path and import checks do not constitute operating-system isolation.

## M. Files changed

Phase 6.2 changes:

- `requirements.txt`, `requirements-py312.lock`: pin LangChain OpenAI provider and resolved dependencies.
- `.env.example`, `.gitignore`: empty local configuration template and runtime artifact exclusion.
- `src/maritime/agent/llm.py`: prompt, typed provider schema, OpenAI LangChain interpreter, configuration and telemetry.
- `src/maritime/agent/interpretation.py`, `src/maritime/agent/models.py`, `src/maritime/agent/workflow.py`: partial interpretation, evidence checks, entity/preference resolution, timezone clarification, and persisted model-call metadata.
- `scripts/phase6_agent.py`: explicit mock/LLM modes and natural-language notice input.
- `examples/phase6/dev_notice.txt`: independent development notice.
- `tests/test_phase6_llm.py`, `tests/test_phase6_agent.py`: offline LLM and routing coverage, including timezone clarification.
- `docs/phase6_architecture.md`, this report.

The untracked Phase 6.1 implementation, fixtures, architecture and implementation report were already present in the working tree before Phase 6.2. They remain uncommitted and preserved.

## N. Git status

Branch: `phase6-agent-dev`. HEAD: `3935be99bffd64cea555364dda547c12537c7910`. Changes remain uncommitted.

## O. Milestone decision

**PARTIAL — SPECIFIC INTERPRETATION OR INTEGRATION BLOCKERS REMAIN**

The implementation and offline provider path are available. A real LLM run is unverified because no API credential or authorized call budget is configured. Existing benchmark provenance and manifest blockers remain outstanding.
