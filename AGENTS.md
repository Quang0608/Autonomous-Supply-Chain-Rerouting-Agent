# Project guidance for coding agents

## Mission and architecture

This is a research system for maritime disruption response in an autonomous supply-chain rerouting agent. It is neuro-symbolic: language models interpret notices, handle uncertainty, reason about trade-offs, and select bounded actions; Neo4j supplies scoped graph facts; deterministic Phase 3/4 code computes impact and recovery and independently validates routes. Treat Phase 3/4 outputs as operational authority. Never turn model-generated routes, schedules, costs, capacity, or availability into facts. Ask only for graph evidence that answers a relevant unresolved question.

The three research capabilities are ambiguity handling, multi-objective decisions, and closed-loop exception handling. A graph relationship supports reasoning but does not prove an actual carrier sailing, current schedule, bookable capacity, or real-time availability. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/FEATURE_MAP.md](docs/FEATURE_MAP.md).

## Working agreements

- Read affected code, contracts, tests, and the current authoritative phase report before editing. Define acceptance criteria; keep the plan proportionate to the change.
- Prefer existing utilities, typed contracts, native LangGraph checkpoint/interrupt/resume, and deterministic tools. Make the smallest relevant change; preserve stable interfaces and baseline modes unless the user asks otherwise.
- Keep preview evidence distinct from confirmed recovery. Recompute after accepted input changes; reject stale evidence and never silently relax hard requirements.
- Default to offline checks. Use live LLM or Neo4j only when the task authorizes it and read-only preflight passes. Respect attempt allocations and runtime bounds; do not disable safeguards to get a pass.
- Protect credentials, private/local datasets, and evaluation artifacts. Do not print or commit secrets, redistribute data without permission, delete/reset database volumes, or commit/push unless authorized.

## Research integrity

- Preserve canonical dataset and policy identity, frozen plans, independent references, historical results, and provider-call ledgers.
- Do not tailor code to case IDs, change expected results to hide failures, put held-out examples in prompts, fabricate outcomes, or label replayed/mock evidence as live.
- Keep development evaluation separate from formal held-out evaluation. Preserve and report failed attempts. Distinguish Phase 3/4 parity, independently validated route feasibility, and actual research improvement.
- Describe modeled service, schedule, cost, and capacity assumptions accurately; do not claim real-world availability.

## Completion and reporting

Check acceptance criteria, relevant tests and independent checks, and the final diff. Update affected docs and report exact commands, actual results, and limits. Mark each check PASS, FAIL, or BLOCKED. Do not claim readiness from a partial suite. Follow [docs/DEVELOPMENT_WORKFLOW.md](docs/DEVELOPMENT_WORKFLOW.md); load a relevant skill from `.agents/skills/` when useful. Do not require a second agent for routine work.
