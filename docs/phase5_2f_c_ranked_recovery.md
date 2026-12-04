# Phase 5.2f-C — Dynamic, constraint-aware top-K recovery

## Summary and verified prerequisites

This change adds a request-scoped ranked-recovery API and CLI execution mode while preserving the no-preferences Phase 4 path. It was developed on `phase5-evaluation-benchmark` with the prior A2/B changes left in place. Baseline before C: 78 passing tests. The frozen `research_1500` manifest remains SHA-256 `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`.

Before C execution, Neo4j runtime preflight connected read-only to `bolt://127.0.0.1:7688`, database `neo4j`, Compose project/container/volume `maritime-reroute-benchmark` / `maritime-reroute-benchmark-neo4j` / `maritime-reroute-benchmark-data`, Neo4j Community 5.26.32. It verified 6,779 ports, 122 services, 1,500 shipments, 1,500 plans, 2,936 planned legs and the A2 exhaustive parity report (PASS, zero mismatches). No database writes were made.

## Architecture and backward compatibility

`RecoveryPreferences` in `src/maritime/recovery_preferences.py` is the typed, immutable request contract. `recover_ranked(...)` is the application-facing structured API. It runs existing Phase 3 and Phase 4 classification, then separately enumerates and ranks timed alternatives for shipments with supported recovery states. Legacy `recover(...)` and CLI calls without ranked options still use the original single-best cost-first implementation and output files. Ranked CLI runs write an additional `ranked_recovery.json`; legacy result files and historical ground-truth files are not repurposed.

JSON and Neo4j both use the Phase 5.2f-B repository. Neo4j mode verifies the benchmark identity/parity before scenario execution, reads directed outgoing services, and performs no writes. `compare_ranked_recovery.py` reruns the same requests against both adapters.

## Preferences schema and precedence

Input and output use schema version `1.0`. Fields are `objective`, `top_k`, `max_additional_cost_usd`, `max_transfers`, `latest_arrival`, and `diversity_mode`. Defaults are `MIN_COST`, 5, no cost cap, no transfer cap, no user arrival limit, and `NONE`. `top_k` is an integer from 1 through 20. Booleans are rejected as integers. Cost limits must be finite and nonnegative; timestamps must be timezone-aware ISO-8601 and normalize to UTC; unknown fields, enum values and schema versions fail explicitly. The frozen recovery policy is read-only.

User limits only narrow base-policy-feasible alternatives. `max_additional_cost_usd` compares the revised total (completed prefix plus replacement suffix) against the original plan total; negative additional cost represents modeled savings and satisfies any nonnegative cap. Effective arrival deadline is the earlier of the hard shipment deadline and the optional request limit. Replacement transfer count is `max(0, replacement_leg_count - 1)`; the connection from the preserved completed prefix to the first replacement leg is excluded.

## Search algorithm, ranking and completeness

Ranked execution uses separately versioned mode `ranked-finite-scope-v1`. It depth-first enumerates simple directed timed paths with **no cost/time label dominance pruning**. This avoids the legacy single-best frontier suppressing distinct timed alternatives and makes search independent of the chosen objective. Parallel service IDs remain separate. For each expanded service, it generates the next three recurrence departures at/after readiness, applies delays and half-open event intervals, advances transit/transfer time, enforces the 180-day horizon and shipment deadline, and stops at the four-leg limit. Search is bounded by the frozen policy's 20,000 expansions, 2,000 completed candidates and 1,000 labels per port/hop. The existing policy file was not modified.

Hard-deadline pruning is used only where monotonicity is established (nonnegative modeled transit, transfer time and disruption delay): a prefix arriving after the hard deadline cannot lead to a feasible arrival. This pruning does not remove any feasible itinerary. Cargo, individual capacity, cycles, schedule and active-event constraints are applied during generation or independent validation. Every returned candidate is passed through `recovery_validation.py` before ranking.

If all candidates in the declared finite scope are visited without a resource cap, output says `EXHAUSTIVE_WITHIN_DECLARED_SCOPE`. This means exact top-K only within the explicit four-hop/180-day/three-departures-per-expansion model scope, not over every future sailing or real-world route. If an expansion, label or candidate cap interrupts enumeration, status is `SEARCH_LIMIT_REACHED`; returned validated alternatives are diagnostic only and `ranking_claim` is `BOUNDED_CANDIDATE_DIAGNOSTICS_ONLY`. A limit never means infeasible. A complete search with base-feasible routes excluded by request preferences returns legacy-compatible `NO_FEASIBLE_ROUTE` plus reason code `REQUEST_CONSTRAINTS_EXCLUDE_ALL_BASE_FEASIBLE_ROUTES`. Unaffected, no-reroute and operator-intervention cases are not searched.

All ranking is deterministic and uses cents-quantized `Decimal` modeled cost and normalized UTC timestamps:

1. `MIN_COST`: replacement cost, ETA, legs, ordered service IDs, ordered departure timestamps.
2. `EARLIEST_ETA`: ETA, cost, legs, ordered service IDs, ordered departure timestamps.
3. `MIN_LEGS`: legs, cost, ETA, ordered service IDs, ordered departure timestamps.

A timed itinerary's stable SHA-256-derived ID includes shipment/recovery state, service IDs, scheduled departures and arrivals. Thus different sailing dates on the same service sequence remain distinct. Optional `ROUTE` diversity is a presentation filter after the raw ranking: it retains the first/best timed itinerary per ordered service sequence, keeps the raw timed ranking in output, and reports how many candidates it removed. A diverse list is not described as exact timed-itinerary top-K.

## Ranked output and validation

Each per-shipment ranked record includes scenario/shipment IDs, status and legacy status, recovery state, objective, normalized constraints, effective latest arrival, requested/actual K, search completeness, limits and diagnostics, rejected-candidate reasons, raw timed rank order, diversity count, and ranked alternatives. Alternatives contain stable IDs, ordered services and ports, timed legs, full revised itinerary, final ETA, hard-deadline slack, replacement/full/additional modeled costs, delay versus original ETA, leg/transfer counts, same-service/changed-service/intermediate-port indicators, disruption associations, and every mandatory/request validation check.

The validator adds checks for request budget, latest arrival, transfer cap, preference configuration, ranked order and timed-ID uniqueness. Completed-prefix immutability, directed continuity, recurrence, timing, event conflicts, cargo, capacity, cost, cycle, destination, horizon and hard deadline checks remain in force. `RECOVERED` means each returned route passed validation; search-completeness metadata separately states whether the list is exact within the declared scope.

## Regression and dynamic tests

The final ranked comparison is `data/benchmark-results/phase5_2f_c_ranked_comparison.json`. It compares complete normalized ranked and legacy structures for six scenarios (default MIN_COST/top-5), adds all four requested SC-004 variants, and repeats every Neo4j request. Result: **10 request cases, zero JSON/Neo4j mismatches, zero repeat mismatches**. All affected SC-001, SC-004 and SC-008 ranked searches completed within scope; no search limits were reached. Scenarios with no recovery search were correctly left `NOT_SEARCHED`.

Synthetic tests independently enumerate all timed routes on a small graph and compare exact top-five results under each objective. They cover differing objective winners, repeated departure identity, parallel services, cost/transfer/latest-arrival filters, mandatory deadline precedence, event-window changes, downstream delay propagation, half-open suspension end behavior, diversity, request validation and expansion/candidate-limit reporting.

Legacy regression was rerun with `scripts/compare_neo4j_runtime.py`: SC-001, SC-002, SC-004, SC-007, SC-008 and SC-012 remain JSON/Neo4j equivalent for Phase 3 full/targeted and legacy Phase 4. The suite passed **90 tests**. Existing ground-truth tests confirmed the frozen hashes unchanged. Their existing independent comparison still prints the known SC-004 reference mismatch; it is not altered or treated as a Phase 4 implementation label.

## SC-004 / SHIP-000005 pilot

All five requests below completed exhaustively within the declared scope for SHIP-000005. Complete leg-by-leg schedules, costs, stable alternative IDs and validation evidence are in the ranked comparison artifact and the CLI output directories under `data/benchmark-results/phase5_2f_c/sc004/`.

Canonical recovery starts at NLRTM after preserving the completed GBBPT→NLRTM leg. The three unrestricted objective runs return five alternatives each. Their top alternatives are:

| Request | First route | Timed replacement legs (departure → arrival UTC) | ETA | Replacement / additional cost |
|---|---|---|---|---:|
| MIN_COST, K=5 | NLRTM→KRPUS→CNSGH | Jan 22→Feb 17 06:19:17.76Z; Feb 19→Feb 21 02:03:33.12Z | Feb 21 02:03:33.12Z | $2,821.26 / $125.84 |
| EARLIEST_ETA, K=5 | NLRTM→KRPUS→CNSGH | Jan 22→Feb 17 06:19:17.76Z; Feb 19→Feb 21 02:03:33.12Z | Feb 21 02:03:33.12Z | $2,821.26 / $125.84 |
| MIN_LEGS, K=5 | NLRTM→KRPUS→CNSGH | Jan 22→Feb 17 06:19:17.76Z; Feb 19→Feb 21 02:03:33.12Z | Feb 21 02:03:33.12Z | $2,821.26 / $125.84 |
| MIN_COST, K=5, max additional $100 | No eligible route | The least-cost validated alternative adds $125.84, above the request cap | — | — |
| EARLIEST_ETA, K=5, latest Mar 1 | NLRTM→KRPUS→CNSGH | Jan 22→Feb 17 06:19:17.76Z; Feb 19→Feb 21 02:03:33.12Z | Feb 21 02:03:33.12Z | $2,821.26 / $125.84 |

The unrestricted objective rankings differ after rank 1: `EARLIEST_ETA` next selects NLRTM→FRLEH→SGSIN→CNSGH, arriving Feb 25 02:58:24.96Z for $3,203.10 replacement cost / $507.68 additional cost; `MIN_COST` and `MIN_LEGS` instead continue with cheaper one-transfer timed variants. The latest-arrival request returns four alternatives for this shipment because the remaining candidates arrive after Mar 1. The $100 cap returns zero for this shipment with a complete search and the request-exclusion reason; four other SC-004 impacted shipments still have eligible alternatives.

These outputs are solver demonstrations, **not independent ground truth**. No SC-004 label or ranked ground-truth file was generated or overwritten.

## Performance and commands

Across the ten comparison requests, average end-to-end `recover_ranked` calls were 2.157 s with JSON and 2.661 s with Neo4j; repeated Neo4j calls averaged 2.562 s. Repository construction and its exhaustive live parity preflight were outside these per-request timings. Values are machine/load dependent. The top-K pass does a separate legacy compatibility run and a nondominance ranked enumeration, so it costs more than the old single-best call.

PowerShell examples from repository root:

```powershell
# Legacy single-best; unchanged default behavior
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend json

# Ranked alternatives, JSON backend
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend json --ranked --objective MIN_COST --top-k 5
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend json --ranked --objective EARLIEST_ETA --top-k 5
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend json --ranked --objective MIN_LEGS --top-k 5
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend json --ranked --objective MIN_COST --top-k 5 --max-additional-cost-usd 100
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend json --ranked --objective EARLIEST_ETA --top-k 5 --latest-arrival 2025-03-01T00:00:00Z

# Neo4j-backed; password is supplied only through the environment
$env:NEO4J_BENCHMARK_PASSWORD = "<local secret>"
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-004\scenario.json --backend neo4j --ranked --objective MIN_COST --top-k 5

# Reproduce JSON/Neo4j equivalence and repeated-run checks
.venv\Scripts\python.exe scripts\compare_ranked_recovery.py
```

The runtime does not start Neo4j automatically. If the benchmark container is unavailable or identity/parity checks fail, Neo4j mode exits with an error; it never falls back to JSON.

## Limitations and readiness

Completeness is only for the explicit modeled scope: no more than four replacement legs; first three recurrence departures for each explored service; 180 days; no cycles; and the frozen expansion/label/candidate caps. Real bookings, shared residual vessel capacity, carrier-specific rules, geographic chokepoints and departures beyond the three-per-edge scope are not modeled. If resource caps are reached, there is no claim of globally exact top-K. Route-diverse presentation is optional and explicitly distinct from raw timed top-K.

The runtime is ready to be used by the later full 15-scenario benchmark v2 workflow, with search limits exposed per shipment. Independent ground-truth adjudication remains separate. In particular, the pre-existing SC-004 reference mismatch remains unresolved and this milestone did not try to make the planner agree with it. No benchmark v2 reconstruction, ground-truth generation or CrewAI work was started.
