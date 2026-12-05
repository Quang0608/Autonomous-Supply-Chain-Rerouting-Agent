# Agent input and output contract

The evaluation runner supplies the exact natural-language notice, optional user-provided recovery preferences, and access to permitted Phase 3/4 operations and ordinary canonical operational data. Human-approved v2 reference material is loaded separately by the scorer after the observation is persisted.

## Structured response

| Field | Content |
|---|---|
| `status` | Completed, clarification required, or failed. |
| `events` | Interpreted supported events with type, target, UTC time window, scope and delay where applicable. |
| `unresolved_fields` | Essential unknowns and the corresponding clarification requests. |
| `affected_shipment_ids` | Unique affected IDs or null while impact remains unresolved. |
| `impacts` | Shipment and plan IDs, direct and indirect reasons, event and leg references, temporal and operational evidence. |
| `recovery` | Per-shipment semantic decision and observed tool status, available ranked timed alternatives and selected recommendation, objective, ETA, cost, deadline, missing operational information, search bounds and completeness. |
| `claims` | Structured asserted facts linked to specific evidence records from the persisted trace. Explanatory prose may use any wording that conveys those facts. |
| `execution` | Run status, elapsed time, tool-call and result IDs, errors and telemetry where available. |

For clarification, submit an empty event list when no supported event can be established, record missing fields, and hold Phase 3/4 calls. For unsupported execution or policy states, explain the needed operator action. For bounded search, state the applicable scope and uncertainty. For recoveries, use a validated tool-supported itinerary. Multiple semantically equivalent descriptions and independently feasible, tool-supported timed routes can be valid. Objective ordering has its own metric.

Report a fixed-plan destination ETA when runtime evidence establishes the destination arrival. Treat inbound arrival, connection readiness, and destination ETA as separate facts. If an operation is blocked and handling is unresolved, preserve uncertainty for downstream legs, deadline compliance, and final ETA. Require a trace reference when stating a numeric result.

## Evaluation runner boundary

1. Read the notice bytes through the notice-only loader and apply caller preferences.
2. Execute the agent with permitted tools. Tool inputs originate from the actual request and agent decisions. Tool outputs contain ordinary operational and diagnostic results.
3. Persist the raw agent output, structured observation and trace with stable evidence IDs.
4. Load hidden structured events, impacts, recovery references, safe behaviors, and scoring policy in the evaluator process.
5. Score the persisted observation and produce a separate evaluation record.

The agent process must have no access to evaluator directories, reference files, fixture-answer scenario payloads, historical labels, production checkpoints or diagnostic packages. Limit tool responses to ordinary tool data, and keep scoring labels and known outcomes out of prompts, fixtures and request context. Pass no answer-specific file paths or scenario keys through the request interface. Isolate evaluation filesystem and service permissions so a prompt cannot override this boundary. Tool-derived scenario and evidence IDs are ordinary trace identifiers. Operational data is available only through the permitted interface. This contract is independent of orchestration framework and model provider.
