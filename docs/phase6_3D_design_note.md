# Phase 6.3D design note

## Frozen scope

Initial 6.3D implementation identity: `c4e3432fdd57c19fa7c8e9fa6b9e88357c0832e9`. The authoritative final 6.3C report recommends `READY_FOR_PHASE_6_3D`; its remaining limitation is that proactive material graph-gap behavior was not demonstrated. This remediation keeps deterministic and `kg_grounded` modes available and improves the explicit `adaptive` mode.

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
- The captured original AD04 R01 stop said that expansion lacked a shipment target. This was a model decision error: `EXPAND_SEARCH` is a cohort-wide batch action and intentionally has no shipment target. Python now rejects premature `STOP_INCOMPLETE` when an untried material extension is available, gives bounded corrective feedback, and returns `PLANNER_DECISION_FAILURE` if the repair budget is exhausted.
- The final candidate passed a three-repeat AD04 run (12 attempts, 3/3) and an exact-final-source canary (4 attempts, 1/1). Each live trial selected the evidence-bound expansion and matched the independent extended-profile outcomes. See the report for artifact paths, usage and remaining gates.

## Readiness gate

No engineering readiness claim is made until the real-model + Neo4j matrix, repeated proactive investigation trials, validated adaptive recovery trial, usage ledger, independent references, and session restart checks are complete. A mock-only pass is insufficient.
