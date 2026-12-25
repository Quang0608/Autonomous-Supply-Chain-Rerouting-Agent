# Phase 6 agent architecture

Phase 6.1 established the deterministic LangGraph foundation; Phase 6.2 added a configurable LangChain structured-output interpreter. The public request consists of a notice and optional recovery preferences. Canonical maritime data, repository selection, recovery policy, and artifact locations come from trusted runtime configuration. Phase 6.2-F hardens semantic execution gates and verifies JSON/Neo4j parity. A real provider request remains opt-in and was not run in this environment because no paid-call budget was authorized.

## Setup and development CLI

Use the resolved Python 3.12 package set in [requirements-py312.lock](../requirements-py312.lock). The lock includes the tested OpenAI LangChain provider, its SDK, and pytest. LangSmith tracing is disabled for agent runs. [LangGraph](https://pypi.org/project/langgraph/1.2.25/) · [LangChain OpenAI provider](https://pypi.org/project/langchain-openai/1.8.7/)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-py312.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest tests/test_phase6_agent.py -q
```

Run the independent synthetic development cases from the repository root. Each invocation prints a structured response and writes a separate run directory.

```powershell
foreach ($fixture in 'departure_closure','no_impact','clarification','operator_intervention') {
  .\.venv\Scripts\python.exe scripts/phase6_agent.py --fixture "tests/fixtures/phase6/$fixture.json" --dataset tests/fixtures/phase4/minimal
}
```

The fixture has two fields, `request` and `interpretation`. Only `request` reaches the agent's public request boundary. The CLI uses the other field to configure `MockNoticeInterpreter`. Supplying `--preferences` with a JSON object replaces the fixture's preferences. `--output` sets the evidence root and `--max-request-bytes` adjusts the UTF-8 JSON size bound.

The CLI loads only the repository-root `.env` using `python-dotenv` with `override=False`; existing process environment variables take precedence. `.env` is ignored by Git and `.env.example` is tracked without credentials. Select the real interpreter explicitly and provide an independently authored notice. The configured development model is `gpt-5.4-mini`; use the model enabled for the local OpenAI project.

```powershell
$env:AGENT_LLM_MODEL = "<model-id-enabled-for-your-OpenAI-project>"
$env:OPENAI_API_KEY = "<local-secret>"
.\.venv\Scripts\python.exe scripts/phase6_agent.py --interpreter llm --notice-file examples/phase6/dev_notice.txt --backend json
```

`--interpreter llm` accepts `--notice` or `--notice-file` and does not load a structured event fixture. Provider, requested model, timeout, output cap, temperature and bounded retry settings use `AGENT_LLM_*` environment variables. `OPENAI_API_KEY` is the default credential variable. The provider is built with LangChain JSON Schema structured output (`include_raw=True`). For GPT-5.4 models the configured generation parameters are temperature 0 and `reasoning_effort=none`; the 4,000-token limit is passed as Chat Completions `max_completion_tokens` by the installed provider. The factory configuration and Pydantic schema chain are verified offline; actual account access and live provider compatibility require the opt-in smoke run. The CLI does not switch provider or model on error.

An independently authored 12-case live development suite lives under `examples/phase6/live_dev/`. Its runner is inert without `--execute`, caps the requested call budget at 12, forces one interpretation attempt and zero provider retries, writes each actual response before consulting the separate expected-semantics file, and emits a machine-readable summary. It was not executed because the configured credential did not come with an authorized request budget. From the repository root, after authorizing a maximum of 12 calls:

```powershell
.\.venv\Scripts\python.exe scripts/phase6_live_smoke.py --execute --max-calls 12
```

```powershell
.\.venv\Scripts\python.exe scripts/phase6_agent.py --fixture tests/fixtures/phase6/departure_closure.json --dataset tests/fixtures/phase4/minimal --policy config/recovery_policy.json --output data/agent-runs --preferences '{"objective":"EARLIEST_ETA","top_k":3}'
```

`--backend json` is the default. For Neo4j use `--backend neo4j` with the operational `research_1500` dataset and the existing isolated graph configuration. `--neo4j-uri`, `--neo4j-database`, and `--parity-report` select the verified endpoint and operational preflight attestation. The production repository reads credentials from the environment and performs live read-only preflight. The Phase 6 CLI exits with code 2 on failure and code 0 on a completed analysis or clarification. [Neo4j setup and parity preflight](phase5_2f_a2_neo4j_benchmark.md)

### Resumable sessions (Phase 6.3-A)

Sessions are opt-in through `MaritimeAgent.start_session`, `inspect_session`, and `resume_session`, or `scripts/phase6_agent.py --session-action start|inspect|resume`. LangGraph `SqliteSaver` checkpoints use a thread ID equal to the session ID. The database is `agent-checkpoints-v1.sqlite3` beside the configured evidence directory. `--session-id` selects an existing thread. Resume requires `--resume-request` containing a complete JSON request with `notice` and optional `preferences`; a fragment or follow-up sentence is interpreted as a new complete notice. Contextual natural-language merging is reserved for 6.3-B.

LangGraph checkpoints are the authoritative source for interpretation, canonical validation, unresolved fields, impact/recovery state, user turns and evidence references. A separate small registry at `agent-session-registry-v2.sqlite3` stores only lifecycle metadata, configuration identity, ownership, budgets and counters. The previous `agent-sessions.sqlite3` file is preserved and never loaded as a new checkpoint or silently migrated. `SqliteSaver` and the compiled graph share one connection lifetime per operation. Runtime clients and filesystem handles remain in trusted invocation context. The session checkpoint serializer allowlists the project's typed Pydantic state models and recovery preferences.

Missing or ambiguous input writes an immutable clarification response, then invokes LangGraph `interrupt` with the pending questions. `Command(resume=...)` continues the saved thread at that point and then re-enters interpretation/validation for the complete corrected request. It does not repeat the earlier clarification interpretation. The original evidence refs stay in checkpoint state; each turn writes a separate immutable run namespace. The registry atomically claims the session before graph execution; concurrent resumes are rejected before model or tool invocation. Controller, interpreter attempt, and tool-call budgets are reserved before the relevant node action; failed reservations remain consumed. Phase 3 and Phase 4 count as separate tool invocations. Completed and blocked threads reject continuation. A process crash leaves the registry owned/running; inspect it and explicitly mark it uncertain with the expected revision before closure. This action never retries a possibly completed tool call. No exactly-once claim is made.

```powershell
# Start using the existing mock fixture, then copy the session_id from output.
python scripts/phase6_agent.py --fixture tests/fixtures/phase6/clarification.json --dataset tests/fixtures/phase4/minimal --session-action start
python scripts/phase6_agent.py --fixture tests/fixtures/phase6/clarification.json --dataset tests/fixtures/phase4/minimal --session-action inspect --session-id <session-id>
# Resume with a complete corrected request; the active interpreter is configured as usual.
python scripts/phase6_agent.py --fixture tests/fixtures/phase6/departure_closure.json --dataset tests/fixtures/phase4/minimal --session-action resume --session-id <session-id> --resume-request '{"notice":"Complete corrected notice"}'
# After inspecting an abandoned RUNNING thread, close it as uncertain without retrying.
python scripts/phase6_agent.py --fixture tests/fixtures/phase6/clarification.json --dataset tests/fixtures/phase4/minimal --session-action mark-uncertain --session-id <session-id> --expected-revision <revision>
```

## Runtime modules and dependencies

| Module | Responsibility |
| --- | --- |
| [models.py](../src/maritime/agent/models.py) | Pydantic request, interpretation, canonical event, scenario, evidence, and response models. TypedDict state describes data exchanged between nodes. |
| [interpretation.py](../src/maritime/agent/interpretation.py) | Interpreter protocol and mock, partial-event checks, canonical entity resolution, evidence checks, and validation through Phase 3. |
| [semantic.py](../src/maritime/agent/semantic.py) | Bounded field-specific verification for event types, operation scopes, temporal expressions, numerical values, service semantics, and preference evidence. |
| [llm.py](../src/maritime/agent/llm.py) | LangChain structured output, OpenAI provider setup, versioned prompt, bounded invocation attempts, and per-attempt observable telemetry. |
| [workflow.py](../src/maritime/agent/workflow.py) | Trusted configuration, StateGraph, conditional edges, request and run IDs, per-run dependencies, and response assembly. |
| [tools.py](../src/maritime/agent/tools.py) | Read-only Phase 3 and 4 adapters, canonical identity checks, full-cohort consistency, and evidence-backed projections. |
| [evidence.py](../src/maritime/agent/evidence.py) | Run directories, atomic JSON publication, SHA-256 references, and credential redaction. |
| [phase6_agent.py](../scripts/phase6_agent.py) | Local mock-mode entry point. |

The dependency flow is CLI → graph → interpreter interface, repository, engine adapters, and evidence store. The LLM only returns typed extraction fields. The runtime checks evidence and resolves mentions using exact canonical IDs, case-insensitive names, or a unique service endpoint pair. Ambiguous matches ask for clarification. The adapters reuse the operational `maritime.phase3`, `maritime.phase4`, `maritime.repository`, `RecoveryPreferences`, and the engines' existing route and constraint checks. The runtime has no evaluator imports. The existing Neo4j repository uses its operational parity attestation and canonical audit code.

## LangGraph workflow

```mermaid
flowchart TD
    S([START]) --> I[interpret_notice]
    I --> V[validate_event]
    V -->|Essential fields missing| SC[save clarification evidence]
    SC --> C[interrupt with pending questions]
    C -->|Command resume: complete corrected request| I
    V -->|Invalid or failed| F[handle_failure]
    V -->|Validated scenario| A[analyze_impact]
    A -->|Failed| F
    A -->|Verified zero impact| R[finalize_response]
    A -->|Affected shipments| P[compute_recovery]
    P -->|Failed| F
    P -->|Analytical result| R
    F --> E
    R --> E
```

- `interpret_notice` invokes the injected mock or LangChain interpreter and persists its input, typed output, raw provider response, model metadata, prompt hash and observable usage.
- `validate_event` checks structure, timestamps, duration, notice offset bounds, explicit operation scope, service semantics, and delay values. It resolves complete events against canonical ports and services and reuses `validate_scenario`.
- `request_clarification` returns the unresolved field list and questions. Incomplete compound input stays in interpretation evidence until a complete scenario can be validated.
- `analyze_impact` runs full-cohort Phase 3, persists all rows, verifies membership and cohort integrity, and projects affected shipment IDs and causes.
- `compute_recovery` runs ranked Phase 4 on the same scenario and repository, verifies its embedded Phase 3 evidence, and projects affected-shipment recovery decisions.
- `finalize_response` preserves per-shipment outcomes and builds deterministic text and claims. `handle_failure` returns a typed failure and includes any previously verified impact.

The graph has no cycles. Conditional functions check structured errors before using membership or recovery results. A rank-limited search, bounded non-recovery, or operator escalation can be part of a completed run.

## Schemas and semantics

| Representation | Semantics |
| --- | --- |
| `AgentRequest` | Strict nonblank notice and preferences parsed by `RecoveryPreferences.from_mapping`. Extra fields are rejected. The default size bound is 32,768 bytes on a UTF-8 JSON representation of the request. |
| `NoticeInterpretation` and `PartialEvent` | Candidate fields can be null. Essential unknowns, notice spans as character offsets, and structured interpreter errors have separate fields. |
| `CanonicalEvent` and `ValidatedScenario` | UTC half-open windows and Phase 3 schema version 1.0. UUIDs identify the run and request. The scenario ID and ordered event IDs derive from that request ID. |
| `AgentState` | Request, interpretation, validation, affected membership, lossless impact causes, affected-only recovery projections, evidence IDs, errors, and final response. Runtime dependencies and the trace ledger live in per-invocation context. |
| `AgentResponse` | `COMPLETED`, `CLARIFICATION_REQUIRED`, or `FAILED`. Null membership represents unresolved impact. An empty list represents verified zero impact. Recovery includes raw status and semantic decision separately. |

Entity lookup accepts exact IDs or unique case-insensitive canonical names. Service names can resolve from an origin and destination only when that pair selects one service. Duplicate or multiple matches produce clarification or a typed validation error. A complete port closure names all three operations explicitly. Service suspensions and delays require explicit `DEPARTURE_WINDOW` semantics, and delays require finite nonnegative hours. Missing values produce clarification. Unsupported values produce a validation error. The model cannot supply route results or call tools.

The system prompt is versioned as `maritime-notice-interpreter-v2r-semantic-evidence` and hashed at runtime. It marks notice text as untrusted content, asks for exact source quotations and optional character offsets, prohibits invented timestamps and identifiers, and distinguishes the affected departure interval from delay duration. The `semantic.py` verifier uses one clause segmenter for event association, negation scope and compound completeness. Its bounded grammar rejects or clarifies negated operations, contradictory or role-mismatched durations, unsupported calendar intervals, omitted explicit supported preferences and detectable omitted compound clauses. It does not prove arbitrary natural-language entailment; unsupported or ambiguous expressions stop for clarification or validation failure. Timestamp arithmetic for explicitly stated durations uses Python. Preference evidence is field-specific and unrelated numbers do not establish preference values.

The supported verification grammar is conservative and has not been evaluated against a live model yet. Natural-language interpretation quality and real-provider false-acceptance/false-rejection rates are unavailable. A model quotation matching the notice is not by itself semantic proof. Import and request-boundary checks are application safeguards, not OS-level filesystem isolation.

Recovery keeps the ranked status, legacy status, reasons, effective request constraints, rank order, timed alternatives, preserved search diagnostics, and evidence about model bounds. The selected recommendation is the engine's first validated alternative for a completed `RECOVERED` search. A limited search retains its returned alternatives as diagnostics. Fixed-plan destination ETA is projected only for resolved delayed or deadline-missed arrivals. Interrupted plans keep destination ETA unknown. Structured claims identify an evidence artifact and JSON pointer for each asserted fact. These rules follow the existing output and scoring vocabulary. [Agent output contract](../evaluation/benchmark_v2/AGENT_OUTPUT_CONTRACT.md) · [Scoring contract](../evaluation/benchmark_v2/reports/scoring_contract.md)

## Engine integration and evidence

```python
scenario, impacts, no_recovery, report = phase3.analyze(
    dataset_dir, scenario_raw, repository=repository, investigation="full"
)
result = phase4.recover_ranked(
    dataset_dir, scenario_raw, policy, preferences=preferences, repository=repository
)
```

Phase 4's existing `recover_ranked` invokes `recover`, which calls Phase 3 again. The JSON backend uses full mode for both calls. On Neo4j the embedded call requests the existing targeted mode, which internally checks the full-cohort oracle and can fall back to it. The graph traces one explicit Phase 3 tool call and one Phase 4 tool call and separately records the embedded execution. The adapters use the same repository object and verify the dataset path, manifest, canonical file hashes, backend, and scenario hash. A digest comparison covers normalized scenario, impact causes, full no-recovery rows, and the Phase 3 report. A mismatch yields a failed response and retains both raw outputs and confirmed explicit Phase 3 membership.

```text
data/agent-runs/<run_id>/
  request.json
  interpretation_input.json
  interpretation.json
  validated_scenario.json
  phase3/input.json
  phase3/output.json
  phase4/input.json
  phase4/output.json
  trace.json
  response.json
  manifest.json
```

Only reached stages create artifacts. The manifest indexes artifact IDs, relative paths, hashes, creation times, tools, and run and input identities. It inventories the trace and response. The manifest itself is the terminal index. The response includes the preceding evidence references. Tool calls and claims resolve those IDs through the manifest. The raw Phase 4 artifact retains all legacy route checks, all returned engine rows and ranked diagnostics. The structured response includes the affected-shipment results, relevant ranked checks, and a pointer to full legacy validation evidence.

The store uses an exclusively created UUID directory and fixed relative paths. It writes a temporary file in the destination directory and publishes through an atomic hard link that fails if the path exists. Use a hard-link-capable local filesystem. It redacts configured environment secret values and recognized credential shapes. Raw provider responses are persisted for auditing. Tracing to external services is disabled. No chain-of-thought is requested or stored. Interrupted processes can leave an unfinalized run directory. There is no graph checkpointer.

## Phase 6.2-R hardening

Phase 6.2-R adds field-specific source/value verification, independently resolves a supplied entity name and ID before comparing canonical identities, and routes correctable unknown or ambiguous entities to clarification. Temporal expressions are normalized only for the supported grammar; absent or unsupported timezone context is not inferred. Natural-language preferences are verified and merged field by field with explicit caller preferences, with conflicts clarified. Candidate-local unresolved fields and omitted/duplicate supported disruption clauses prevent execution of a partial compound scenario. Each model attempt carries its own observable telemetry, including failed parsing attempts; unobservable SDK-internal retries remain unavailable rather than being guessed. The current interpreter request flow is synchronous; concurrent sharing of one interpreter instance is not claimed. See the [Phase 6.2-R implementation report](phase6_2R_implementation_report.md) and [JSON/Neo4j parity report](phase6_2_neo4j_json_parity.md).

## Runtime and evaluator boundary

Runtime input path checks reject evaluator and historical fixture directories, and output path checks protect operational datasets, policy, checkpoints, and references. The runtime import test checks source imports and a clean Python process. These checks do not provide OS-level filesystem isolation. Keep evaluator processes and hidden inputs separate from runtime permissions. Mock and LLM runs are labeled separately. No formal benchmark evaluation or release approval is implied. [Phase 6.1 report](phase6_1_implementation_report.md) · [Phase 6.2 report](phase6_2_implementation_report.md)
# Natural-language ingestion notes (Phase 6.2-N)

The notice interpreter produces structured candidate events and preserves original entity mentions. Pydantic validates candidate shape; lightweight checks validate exact quotations, objective numeric/temporal facts and explicit contradictions. The repository resolves names and IDs against canonical data. Missing, ambiguous, or unfamiliar but plausible facts are held as unresolved fields. Only a validated canonical scenario can reach Phase 3 impact analysis and Phase 4 recovery.

The system prompt version and hash are captured with invocation telemetry. Extraction must not calculate impacts, routes, costs, ETAs, shipment membership, or canonical IDs. Embedded procedural text in a notice is untrusted content. See [Phase 6.2-N ingestion optimization report](phase6_2N_ingestion_optimization_report.md) and the replay-only suite in `evaluation/nlp_ingestion/`.
