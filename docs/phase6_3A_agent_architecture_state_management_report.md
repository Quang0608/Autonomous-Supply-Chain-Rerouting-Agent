# Phase 6.3-A verification report: agent architecture and state management

## Implementation summary

Added an opt-in resumable session layer around the existing deterministic F5 LangGraph workflow. Existing `MaritimeAgent.run` and response contracts remain intact. Session start, inspect, and resume use versioned Pydantic JSON in a local SQLite database. Resume requires a complete corrected `AgentRequest` and runs the established interpreter, validation, impact, and recovery path again under a fresh immutable run ID. This preserves the original run and evidence while avoiding stale derived results.

## State model and persistence

`SessionState` stores schema version, session/request/turn IDs, monotonic revision, lifecycle status and stop reason, original request and ordered turns, pending continuation input, last response, persistent counters and budgets, typed action records, dataset identity, policy hash, and evidence references. It contains no clients, credentials, repositories, drivers, or filesystem handles. The session database defaults to a sibling of the evidence root, outside individual run directories. SQLite WAL, `BEGIN IMMEDIATE`, and revision-conditional updates serialize writers and reject stale writes. Existing immutable run evidence stays in its original run directory.

LangGraph's SQLite checkpointer is not present in the pinned dependencies and the current graph is acyclic. The implementation uses Python's built-in SQLite store instead of adding an unverified package; session state and continuation survive process restarts, while the existing graph remains the sole execution path.

## Lifecycle and control

Lifecycle values are `RUNNING`, `WAITING_FOR_USER`, `COMPLETED`, `BLOCKED`, and `FAILED`. Clarification persists the response and waits. Unsupported or invalid requests are blocked; operational errors are failed. Configured finite budgets track turns, graph steps, tool calls, and observable model attempts. Turns, controller steps, and tool calls are checked cumulatively before resume. A complete corrected request is mandatory; automatic patching or merging is not implemented. Dataset or policy identity mismatch stops resume.

## Example start, pause, and resume trace

1. `start_session` persists a `RUNNING` row and initial complete request.
2. The existing graph validates the request, returns `CLARIFICATION_REQUIRED`, and writes a unique run manifest and response. The session is saved as `WAITING_FOR_USER` with the clarification response and evidence IDs.
3. A new agent process loads the session by ID, verifies dataset and policy identities, checks the saved revision and cumulative budgets, and requires a complete corrected request.
4. The corrected request executes through the existing graph under a new run ID. The previous run remains immutable; the session records both action records and finishes as `COMPLETED`, `BLOCKED`, or `FAILED`.

## Changed files

- `src/maritime/agent/sessions.py`: typed persistent state, action and SQLite store.
- `src/maritime/agent/workflow.py`: opt-in lifecycle API, configuration checks, cumulative controls.
- `scripts/phase6_agent.py`: session start, inspection, and resume CLI options.
- `tests/test_phase6_sessions.py`: lifecycle, restart, terminal, unknown-session, and identity mismatch regression cases.
- `docs/phase6_architecture.md`: persistence and session usage documentation.

## Verification and baseline comparison

The checkout is at baseline `619daf87c7fcf4ae8ca2ab8131689070062b37e0` on `phase6-agent-dev`, with no pre-existing working-tree changes. The 6.2-F5 report and prior artifacts were left untouched. No live provider call or Neo4j operation was performed. The local Python environment does not have LangGraph installed (`ModuleNotFoundError`), so the Phase 6 pytest suite and F5 parity/replay cases could not execute in this environment. The new tests are committed as source but their passing status is unverified. No baseline parity result is claimed for this implementation.

## Known limitations

- Resume replays the corrected complete request through the existing workflow; it does not resume at an internal graph node or implement natural-language contextual merge.
- A crash after a tool action and before session publication can leave a `RUNNING` session with a separate immutable run artifact. The system does not claim exactly-once external execution; an operator must inspect and reconcile before retry.
- Model-attempt accounting uses interpreter telemetry; before resume, the controller reserves the interpreter's configured maximum attempts. Existing provider-level retries remain unchanged and are separate from interpretation attempts.
- The CLI resume path uses the currently configured interpreter. Mock mode requires a fixture whose interpretation corresponds to the corrected request.
- Neo4j and full-suite regression coverage remain unavailable until dependencies and any required backend are provisioned.

## Next step

After installing the pinned dependencies, run the focused session tests, existing `tests/test_phase6_agent.py` F5 regressions, and the full repository suite. Resolve any failures before 6.3-B. Contextual clarification merging remains the next implementation stage and is not started here.

**NOT_READY_FOR_PHASE_6_3B** — durable sessions and explicit continuation are implemented, but the required runtime regression evidence is unavailable because pytest and LangGraph are not installed in the active Python environment. Install the pinned dependency set, establish passing focused and full-suite results, and review the interruption reconciliation path before marking this phase ready.
