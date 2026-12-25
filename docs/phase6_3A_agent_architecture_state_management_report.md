# Phase 6.3-A verification report: native LangGraph refinement

## Implementation summary

Replaced the custom authoritative session snapshot with native LangGraph SQLite checkpoints. `SqliteSaver` stores graph `AgentState` by `thread_id=session_id`; LangGraph `interrupt` and `Command(resume=...)` implement clarification pause and continuation. The application SQLite registry now stores only execution ownership, lifecycle metadata, configuration identity, cumulative budgets, counters, and the last input fingerprint. Existing `MaritimeAgent.run` behavior and its response schema remain compatible.

## Previous custom store and revised architecture

| Concern | Previous implementation | Revised implementation |
|---|---|---|
| Graph state | Application serialized a parallel `SessionState` snapshot | LangGraph checkpoint is authoritative |
| Pause/resume | Ended the graph and reran the complete request | Native `interrupt` and `Command(resume=...)` continue the saved thread |
| SQLite | One custom session database held graph-derived state | `SqliteSaver` checkpoint DB plus a metadata-only registry DB |
| Concurrency | Revision checked after work, allowing duplicate side effects | Registry atomically claims ownership before `graph.invoke` |
| Interruption uncertainty | A stuck RUNNING row required manual file inspection | Inspect checkpoint and explicitly mark abandoned execution `UNCERTAIN`; never auto retry |

The old `agent-sessions.sqlite3` file is not deleted, migrated, or interpreted. New defaults are `agent-checkpoints-v1.sqlite3` and `agent-session-registry-v2.sqlite3`, beside the evidence root and outside operational data. `SqliteSaver`'s connection remains open for the compiled graph's full operation. The typed checkpoint serializer allows only the agent Pydantic models and `RecoveryPreferences` classes needed by the state.

## State, lifecycle, and configuration

LangGraph state persists session/turn/request IDs, ordered complete user turns, raw and normalized interpretation, canonical scenarios, unresolved fields, effective preferences, impacts/recovery, control fields, final response, and immutable evidence references. Clients, repositories, drivers, credentials, and handles stay in trusted `_Run` invocation context. Clarification evidence is committed before interrupt; the interrupt node itself has no side effects before it suspends. A complete corrected `AgentRequest` resumes through `Command`, then interpretation and validation run again. 6.3-B contextual natural-language merging is not implemented.

The registry enforces single active ownership with `BEGIN IMMEDIATE` and an owner token before external work. Competing resumes are rejected before calling the interpreter or maritime tools. Counters and budgets are persistent: turn count is reserved on resume, controller steps on node entry, interpreter attempts before invoking the model, and tool invocations before tool input/effect. Phase 3 and Phase 4 are separate tool invocations; failed reservations remain consumed. Graph recursion limit 32 is only a secondary safeguard.

Resume compares dataset manifest and canonical file hashes, policy hash, backend, port metadata hash, interpreter identity, model generation settings, prompt and extraction schema identities, and workflow/model implementation hashes. An incompatible waiting session is marked blocked. A crash can leave ownership as `RUNNING`; operators can inspect and explicitly mark it uncertain using an expected revision. That operation never retries possibly completed actions.

## Example lifecycle

1. Start creates an owner token and an independent LangGraph thread, then executes interpretation and validation.
2. Missing or ambiguous input produces an immutable clarification response and evidence manifest. LangGraph suspends at `interrupt`; inspection reads that thread and pending interrupt without an LLM call.
3. A new process loads the same checkpoint. The caller supplies a complete corrected request; an atomic registry claim reserves its turn before `Command(resume=...)` continues the existing thread.
4. Interpretation/validation run on the corrected complete request; valid state continues through Phase 3 and 4. Previous clarification evidence remains referenced, while new evidence uses a fresh run ID.

## Changed files

- `requirements.txt`, `requirements-py312.lock`: pinned `langgraph-checkpoint-sqlite==3.2.0` and its resolved dependencies.
- `src/maritime/agent/workflow.py`: native checkpoint lifetime, thread APIs, interrupt/resume graph, budgets, identity and ownership checks.
- `src/maritime/agent/models.py`: session/turn/evidence fields in the persistent graph state.
- `src/maritime/agent/sessions.py`: metadata-only registry and atomic ownership/budget operations.
- `scripts/phase6_agent.py`: start, inspect, resume, and explicit mark-uncertain actions.
- `tests/test_phase6_sessions.py`: native pause/resume, process restart, thread separation, configuration, budgets, and concurrency.
- `docs/phase6_architecture.md`: native checkpoint and session operations.

## Verification

- Pinned dependency installation: passed in `.venv`.
- `pip check`: passed after installing `langgraph-checkpoint-sqlite==3.2.0`.
- Focused native session tests: **8 passed**, including a separate-process CLI inspection and concurrent claim race.
- Focused native session tests: **8 passed**.
- Focused Phase 6 regression selection (agent, LLM, entity linking, final edges, ingestion optimization, and sessions): **201 passed** after the clarification node was made side-effect-free before `interrupt`.
- Full repository suite on the final implementation: **383 passed, 25 subtests passed**.
- No live provider/API request, Neo4j integration run, or formal benchmark was performed. Existing structured mocks and offline tests cover this architecture change; no paid API invocation was needed.

## Remaining limitations and readiness

The corrected request is complete notice input; natural-language merge into prior fields is deferred. A process crash during an external call remains uncertain; explicit operator marking closes the thread without retry. Native checkpoint continuation can replay the interrupted clarification node, which is deliberately side-effect-free before `interrupt`. Configuration identity is intentionally strict: workflow or model schema changes require a new session. JSON backend regression is covered by tests; a verified Neo4j integration was not run.

**READY_FOR_PHASE_6_3B** — the complete suite and focused Phase 6 regressions passed. Neo4j/live-provider and formal benchmark runs were outside this architecture change and were not required. No 6.3-B work or formal benchmark has started.
