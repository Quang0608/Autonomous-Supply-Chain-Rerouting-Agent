# Architecture

## Research system

The agent combines language understanding with explicit data and deterministic computation. Its research capabilities are ambiguity handling, multi-objective decisions, and closed-loop exception handling. The language model extracts meaning and may choose among bounded investigation or response actions. Entity linking and typed validators normalize those proposals. Scoped Neo4j reads provide modeled maritime facts. Phase 3 determines disruption impact; Phase 4 searches candidate recovery plans and independently validates selected routes. Model text is not an authority for route feasibility, schedules, costs, or capacity.

## Control flow

```text
Notice / preferences
        ↓
LLM extraction → typed normalization and semantic verification → entity linking
        ↓
Phase 3 impact → scoped KG investigation when useful → Phase 4 recovery + independent route validation
        ↓
observation / clarification / bounded adaptive or what-if loop
        ↓
validated response and evidence artifacts
```

The native LangGraph state machine, conditional transitions, and session boundaries live in `src/maritime/agent/workflow.py`. Typed state and API contracts are in `models.py`; language adapters are in `llm.py` and `interpretation.py`; investigation/tool behavior is in `investigation.py` and `tools.py`; sessions and SQLite checkpoint management are in `sessions.py`. See `docs/FEATURE_MAP.md` for tests and entry points.

## Modes and authority

- `deterministic` is the default agent mode. It runs validated interpretation, Phase 3 impact, and deterministic Phase 4 recovery.
- `kg_grounded` adds bounded, scoped investigation of relevant modeled graph facts. It does not replace Phase 3/4.
- `adaptive` adds bounded search expansion and evidence-backed what-if trade-off previews. A preview is not a committed result; accepted changes go through normal validation and recomputation.

Sessions use native LangGraph SQLite checkpoints and interrupt/resume. Current evidence is revision-scoped; changed inputs must not reuse stale impact or recovery as current. Final responses include persisted evidence artifacts. Live-session and mode details are in the Phase 6.3B, 6.3C, and 6.3D reports linked from `README.md`.

## Data and limits

Canonical JSON is the data authority. Neo4j is a separately imported graph whose use for live agent work depends on an isolated benchmark instance and a passing parity audit against the intended canonical build. Do not silently change backend. Dataset builds, logs, and agent runs may be local and ignored by Git; obtain authorized copies locally and do not redistribute them without permission.

The modeled network does not establish real carrier schedules, bookable services, market prices, shared residual capacity, or real-time availability. Historical AIS movements do not establish commercial service availability. Phase 3/4 guarantee modeled behavior under their declared assumptions, not global or real-world optimality. Current readiness varies by phase and candidate; consult the latest authoritative report rather than inferring it from this stable architecture description.
