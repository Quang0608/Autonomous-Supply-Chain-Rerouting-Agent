# Benchmark v2 candidate specification

Schema version: `2.0`. Reference methodology: `independent-reference-v1`.

Each scenario directory contains `metadata.json`, agent-facing `notice.txt`, supported structured input `scenario.json` (empty only for clarification case SC-014), `reference.json`, production-only `comparison.json`, and `review.md`. Hidden labels and events are excluded from notice text.

`metadata.json` pins the dataset manifest hash, frozen recovery-policy hash, construction evidence, historical-fixture pointer and reviewer disposition. Candidate disposition starts `PENDING_REVIEW`; construction or search failures may be `NEEDS_CORRECTION` or `INCONCLUSIVE`. A production match never changes it. Use `python evaluation/benchmark_v2/adjudicate.py SC-001 APPROVED --reviewer NAME --justification TEXT` only after human review.

`reference.json` separates hidden event references, independent full-cohort impact calculations and independent recovery enumeration. It never imports Phase 3, Phase 4 or the production route validator. The reference adapter reads only frozen canonical JSON. The implementation records full cohort scans (1,500 plans / 2,936 planned legs) and retains direct, indirect and compound causes. The six historical labels and comparisons remain byte-for-byte unchanged and are linked by path and SHA-256.

The route evaluator uses directed simple paths, preserves the completed prefix, allows at most four replacement hops, checks 180-day horizon, next three recurrence departures per expanded service, cargo class, individual modeled capacity, timed event constraints, connection readiness, destination, hard deadline and no cycles. Frozen resource caps are 20,000 expansions, 2,000 completed alternatives, and 1,000 labels per port. A cap yields `SEARCH_LIMIT_REACHED`; absence of a route after a complete search means only `NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE`. Cost is cents-rounded. Ranking is implemented independently for `MIN_COST`, `EARLIEST_ETA`, and `MIN_LEGS`, with the documented UTC/service/departure tie-breaks. Top five timed itineraries are retained; route-diverse ranking is not used.

The recurrence model does not enumerate real carrier schedules. It makes no claim about booking capacity, vessel position, customs, shared residual capacity, carrier-authorized diversion, or transfer handling policy. Arrival and transshipment closures remain operator-intervention cases. SC-014 has no fabricated structured event.

Production comparison is a separate read-only runner against the isolated Neo4j benchmark. It reports full-set precision/recall/F1, reason evidence, recovery status, ranked route signatures, and per-search completeness. Parser and CrewAI metrics remain `NOT_EVALUATED`.

## Reproduction

From the repository root, using the isolated Neo4j container and local `.env.benchmark` credentials:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe evaluation\benchmark_v2\generate_benchmark.py
.venv\Scripts\python.exe evaluation\benchmark_v2\run_comparisons.py
.venv\Scripts\python.exe evaluation\benchmark_v2\build_reports.py
```

Generation validates frozen input hashes and is deterministic. No command in this package freezes a release or commits/pushes changes.

## SC-005 diagnostic reproduction

Run the independent diagnostic from the repository root. The runner reads frozen canonical JSON, checks the original impact and recovery references, and writes only the SC-005 diagnostic package. Use `--resume` to continue a matching interrupted run or `--output` to compare a fresh result in a separate directory.

```powershell
.venv\Scripts\python.exe -m evaluation.benchmark_v2.diagnostics.sc005_diagnostic
```

The frozen first-three scope and the separate expanded recurrence scope are documented in the [SC-005 analysis](diagnostics/sc005/analysis_report.md). Candidate generation preserves an existing SC-005 package. Report regeneration carries the diagnostics section forward and uses the reviewer decision stored in metadata.
