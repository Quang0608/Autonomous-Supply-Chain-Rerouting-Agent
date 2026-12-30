# Phase 6.3D design note

## Frozen scope

Starting source identity: `929557625dca815b3e244255922d202c637ac036` (clean worktree). The 6.3C report's latest state recommends `NOT_READY_FOR_PHASE_6_3D` because its final live C03 planner run did not investigate a material graph question. This phase keeps deterministic and `kg_grounded` modes available and adds an explicit `adaptive` mode.

## Evidence and strategy contract

- Phase 4 `search_completeness_status=SEARCH_LIMIT_REACHED` is the only observation that enables `EXPAND_SEARCH`.
- The controller requires the current Phase 4 evidence ID and rejects unsupported planner arguments. The planner cannot set numeric limits.
- `EXTENDED_BOUNDED` doubles only `max_expansions`, `max_candidates`, and `max_labels_per_port`, capped at 40,000, 4,000, and 2,000. It leaves max hops, time horizon, departures per service, objective, hard requirements, services, and route validation unchanged.
- Expansion reruns the existing batch Phase 4 engine and uses its independent route checks. Current recovery evidence is replaced; the prior run remains in evidence artifacts and the action trace records the profile, input fingerprint, limits, effective policy fingerprint, and result evidence ID.
- A default `kg_grounded` run never receives `EXPAND_SEARCH`; only explicit `adaptive` mode can use it.
- Graph reads remain typed and allowlisted. No service topology observation is treated as schedule feasibility or live capacity.

## Predeclared checks

Offline checks cover strategy availability only after a search-limit diagnosis, distinction between bounded exhaustion and scoped nonfeasibility, closed action arguments, legacy mode behavior, and checkpoint/session regression. The full repository suite is required after the implementation is frozen.

The broader real-model comparison matrix is not yet frozen or executed. Its required groups are deterministic default, preserved 6.3C (`kg_grounded`), and 6.3D (`adaptive`), with identical data and effective inputs. Controlled search-cap cases must also compare the same higher profile under direct Phase 4. Positive proactive KG cases require independently frozen material gaps and independent Neo4j fact queries. No fixture IDs or expected outputs may be placed in the planner prompt.

## Current evidence status

- Offline suite: 437 passed and 25 subtests passed after the final implementation edits.
- Controlled constrained-search live trials: 2 of 3 passed the frozen expansion, outcome-parity, and route-check criteria. The remaining trial stopped safely without expansion.
- Explicit KG-request retest: one scoped observation matched the frozen independent C03 facts; the planner then received only `RUN_RECOVERY`, avoiding a duplicate query. This is not a proactive gap case because the user explicitly requested graph information.
- Natural next-sailing/capacity request: correctly completed without a graph read and disclosed that these values are not represented. This is a no-query control, not a positive investigation result.
- The full 6.3D matrix, two proactive positive cases, and adaptive-specific restart/session gates remain open. See [the implementation and live verification report](phase6_3D_adaptive_recovery_report.md).

## Readiness gate

No engineering readiness claim is made until the real-model + Neo4j matrix, repeated proactive investigation trials, validated adaptive recovery trial, usage ledger, independent references, and session restart checks are complete. A mock-only pass is insufficient.
