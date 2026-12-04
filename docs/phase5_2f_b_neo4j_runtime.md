# Phase 5.2f-B — Unified Neo4j-backed Phase 3/4 runtime

## Runtime architecture

`src/maritime/repository.py` defines the shared repository used by both engines. `JsonMaritimeRepository` remains the default offline adapter. `Neo4jMaritimeRepository` is a read-only adapter over the isolated Phase 5.2f-A2 benchmark graph. Phase 3's core analyzer accepts a repository; Phase 4 passes the same repository into Phase 3 and uses it for shipment/plan/service records and directed outgoing-service lookup. Existing Python entry points and default JSON CLI behavior remain available.

Neo4j records are normalized from the exact `canonical_json` snapshot stored on each graph node. This preserves canonical key names, absent versus null values, Python scalar types, nested cargo/provenance values, and numeric precision. Query-critical native properties are checked by the A2 parity audit before runtime use. Route-plan legs are read through `HAS_LEG`, sorted by `sequence`, required to have contiguous sequence numbers, and compared to the embedded canonical itinerary. Outgoing services traverse `DEPARTS_FROM`, are explicitly ordered by service ID, and retain separate parallel service IDs.

## Query responsibilities

- Full-cohort reads load the canonical ports, 122 services, 1,500 shipments and 1,500 plans. Phase 3's existing deterministic algorithm still evaluates the full shipment cohort and preserves its output population and summary semantics.
- Targeted Phase 3 investigation asks Cypher for plans using event-targeted services or incident to event-targeted ports, then loads full ordered itineraries for those candidate plans. The filter is deliberately broad in time and operation to retain compound and downstream event causes. The complete-cohort result remains the regression oracle in this milestone; missed IDs or any output difference selects that complete result.
- Phase 4 asks Neo4j for the outgoing directed services at each expanded port. The existing periodic-departure search, transfer readiness, event checks, capacity/cargo constraints, cost-first choice, and independent validation remain unchanged.
- Query results have explicit ordering wherever order can affect the deterministic engine. There are no graph writes or schema mutations in runtime code.
- Read caches are scoped to one repository/CLI run after preflight has verified the frozen snapshot. They are discarded when that repository closes; no persistent cache survives across runs.

## Target guard and configuration

Neo4j mode uses `NEO4J_BENCHMARK_URI` (default `bolt://127.0.0.1:7688`), `NEO4J_DATABASE` (default `neo4j`), `NEO4J_USERNAME` (default `neo4j`), and the required `NEO4J_BENCHMARK_PASSWORD`. The password is never stored in source or command history. Both CLIs also accept `--neo4j-uri`, `--neo4j-database`, and `--parity-report`.

Before a scenario is processed, the adapter rejects non-local or development ports, checks the A2 parity report's task/importer identity, isolated Compose/container/volume identity and canonical/upstream hashes, verifies the database is online and the Neo4j version matches, then runs a live exhaustive read-only graph parity audit. The supplier CSV used to validate shipment source edges and supplier relationships is a required upstream input; an absent or changed source blocks preflight rather than causing relationships or values to be fabricated. Connection, identity, property, scope or parity errors are fatal; there is no JSON fallback. Development Neo4j uses the existing Compose configuration/volume and port 7687. Runtime commands here target only the benchmark Compose project/container/volume on port 7688 (HTTP 7475).

## Canonical schema normalization

Canonical IDs such as `service_id`, `shipment_id`, `route_plan_id`, and `port_id` are exposed unchanged from `canonical_json`; graph lookup uses Neo4j's native `id` property. Canonical `delivery_deadline`, `release_day`/`release_time`, `cargo_class`, `cargo_teu`, `ordered_legs`, service frequency, transit, cost, capacity, cargo classes, and transfer-hour fields are passed through without renaming or numeric coercion. Day offsets are interpreted by the existing Phase 3/4 UTC epoch (`2025-01-01T00:00:00Z`) and day unit (24 hours). A missing required record or missing canonical payload fails closed; explicit canonical null remains null.

## Regression results

The reproducible comparison is `scripts/compare_neo4j_runtime.py`; its machine-readable output is `data/benchmark-results/phase5_2f_b_runtime_comparison.json`. It runs SC-001, SC-002, SC-004, SC-007, SC-008 and SC-012 using the same frozen dataset and recovery policy. It compares full Phase 3 return data, targeted Phase 3 return data, complete Phase 4 result structures (including each shipment's impact reasons, no-recovery state, prefix, selected services, event IDs, validations, timestamps, ETA and modeled costs), then repeats Neo4j Phase 4 and compares again. No timestamps or monetary values are hidden behind tolerances; normalized output values compare exactly.

Results: **0 mismatches**. All six scenarios match for JSON vs Neo4j full-cohort Phase 3, JSON vs Neo4j targeted Phase 3, and JSON vs Neo4j Phase 4. Each repeated Neo4j Phase 4 run is byte-value equivalent in normalized results. Candidate counts were 627, 627, 48, 64, 64 and 12 against 1,500 plans; impacted plans were 7, 1, 5, 1, 3 and 0, with no missed impacted plan and no full-cohort fallback. Search diagnostics also match because service ordering and algorithms are identical.

The runtime target's A2 audit is **PASS, zero mismatches**, on Neo4j Community 5.26.32 with importer `phase5.2f-A2-neo4j-benchmark-1.0.0`, dataset manifest SHA-256 `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`. It verifies 6,779 ports, 122 services, 1,500 shipments, 1,500 plans, 2,936 planned legs, plus 6,222 companies and 96 countries. Relationship counts include 16,640 `suppliesTo`, 122 each `DEPARTS_FROM` and `ARRIVES_AT`, 1,500 each shipment/plan/origin/destination links, and 2,936 each `HAS_LEG` and `USES_SERVICE`.

Measured average scenario-call durations from the final comparison run were JSON Phase 3 0.392 s, Neo4j full-cohort Phase 3 0.632 s, Neo4j targeted Phase 3 0.731 s, JSON Phase 4 0.665 s, and Neo4j Phase 4 0.993 s (0.950 s on its repeat). These are informational and machine/load dependent; they exclude the one-time adapter connection and exhaustive preflight. Targeted investigation still runs the full-cohort oracle, so it is a correctness-validation path and should not be presented as a production speedup. The graph-backed route search also incurs query/cache overhead versus the in-memory JSON adjacency map.

## Tests and operational commands

The existing Phase 3 tests cover half-open boundary behavior, suspension/delay propagation, compound impacts, deduplication, no-impact cohorts and deterministic outputs. Phase 4 tests cover operator intervention, zero-change/no-reroute outcomes, recovery state/prefix, route direction, cargo/capacity, cost-first selection, departure generation, closure boundaries, delay interactions and deterministic outputs. Repository tests cover missing canonical payloads, ordered-leg gaps, directed parallel services, wrong benchmark identity, unavailable Neo4j, and no silent backend fallback. The complete suite passed **78 tests**. Phase 3/4 CLI smoke runs passed with both JSON and Neo4j on SC-001.

PowerShell from the repository root (set the secret in the environment before invoking the commands):

```powershell
$env:NEO4J_BENCHMARK_PASSWORD = "<local secret>"
.venv\Scripts\python.exe scripts\phase3_simulation.py analyze-impact --scenario examples\phase5\SC-001\scenario.json --backend neo4j
.venv\Scripts\python.exe scripts\phase4_recovery.py recover --scenario examples\phase5\SC-001\scenario.json --backend neo4j
```

Use `--backend json` for offline/backward-compatible operation. Start the isolated benchmark service separately with `docker compose -f docker-compose.benchmark.yml up -d`; the runtime does not assume the container is running and exits immediately if verification or connection fails. To rerun all six regressions, set the password in the same shell and execute `.venv\Scripts\python.exe scripts\compare_neo4j_runtime.py`.

## Limitations and Phase 5.2f-C readiness

The milestone establishes production-algorithm equivalence between the JSON and Neo4j data paths; it does not establish ground-truth independence. The Phase 3/4 algorithms remain the same, and the comparison harness is an implementation regression oracle, not an independent evaluation label generator. Targeted query optimization is not yet enabled as an oracle-free execution path. Shared residual vessel capacity, carrier bookings and non-maritime routing remain outside the existing model. No top-K ranking, ranked SC-004 labels, scenario rebuild or CrewAI work is included.

The benchmark graph and runtime are ready to serve as the Neo4j-backed foundation for the next milestone. Phase 5.2f-C should still treat benchmark ground-truth independence and any requested optimization as separate acceptance work.
