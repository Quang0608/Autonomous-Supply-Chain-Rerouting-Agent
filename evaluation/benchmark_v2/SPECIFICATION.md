# Benchmark v2 candidate specification

Schema version: `2.0`. Reference methodology: `independent-reference-v1`.

B1.1 uses the independent fixed-timetable impact derivation for SC-007 and SC-011, with the same search contract and structured event fixtures. The [discrepancy resolution](reports/b1_1_discrepancy_resolution.md) records the targeted reference and notice revisions.

Each scenario directory contains `metadata.json`, agent-facing `notice.txt`, supported structured input `scenario.json` (empty only for clarification case SC-014), `reference.json`, production-only `comparison.json`, and `review.md`. Hidden labels and events are excluded from notice text.

`metadata.json` pins provenance and the reviewer disposition. After explicit human authorization, `python -m evaluation.benchmark_v2.adjudicate SC-001 APPROVED --reviewer NAME --justification TEXT --authorize-approval --reference-sha256 SHA256` records an approval against the reviewed reference. The command also pins the exact notice, structured input, production evidence and verification policy. Regenerate the review summaries separately. Production agreement leaves the disposition unchanged.

`reference.json` separates hidden event references, independent full-cohort impact calculations and independent recovery enumeration. It never imports Phase 3, Phase 4 or the production route validator. The reference adapter reads only frozen canonical JSON. The implementation records full cohort scans (1,500 plans / 2,936 planned legs) and retains direct, indirect and compound causes. The six historical labels and comparisons remain byte-for-byte unchanged and are linked by path and SHA-256.

The route evaluator uses directed simple paths, preserves the completed prefix, allows at most four replacement hops, checks 180-day horizon, next three recurrence departures per expanded service, cargo class, individual modeled capacity, timed event constraints, connection readiness, destination, hard deadline and no cycles. Frozen resource caps are 20,000 expansions, 2,000 completed alternatives, and 1,000 labels per port. A cap yields `SEARCH_LIMIT_REACHED`; absence of a route after a complete search means only `NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE`. Cost is cents-rounded. Ranking is implemented independently for `MIN_COST`, `EARLIEST_ETA`, and `MIN_LEGS`, with the documented UTC/service/departure tie-breaks. Top five timed itineraries are retained; route-diverse ranking is not used.

The recurrence model does not enumerate real carrier schedules. It makes no claim about booking capacity, vessel position, customs, shared residual capacity, carrier-authorized diversion, or transfer handling policy. Arrival and transshipment closures remain operator-intervention cases. SC-014 has no fabricated structured event.

Production comparison is a separate read-only Neo4j runner that writes checkpoint artifacts. The [B1 scoring contract](reports/scoring_contract.md) defines the normalized status and metric rules. Empty-set precision, recall and F1 are undefined. Exact affected-set agreement is reported separately. Agent metrics remain unevaluated.

## Reproduction

From the repository root, using the isolated Neo4j container and local `.env.benchmark` credentials:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe evaluation\benchmark_v2\generate_benchmark.py
.venv\Scripts\python.exe evaluation\benchmark_v2\run_comparisons.py
.venv\Scripts\python.exe evaluation\benchmark_v2\build_reports.py
```

Default generation preserves existing candidates and decisions. Use `generate_benchmark.py --output <separate-staging-dir>` for fresh independent generation, then `run_comparisons.py --candidate-root <separate-staging-dir>` for a fresh production comparison against Neo4j. SC-005's diagnostic package is produced separately. The [readiness index](reports/index.md) and [staging manifest](reports/staging_manifest.json) record the B1 review evidence and freeze blockers.

## SC-005 diagnostic reproduction

Run the independent diagnostic from the repository root. The runner reads frozen canonical JSON, checks the original impact and recovery references, and writes only the SC-005 diagnostic package. Use `--resume` to continue a matching interrupted run or `--output` to compare a fresh result in a separate directory.

```powershell
.venv\Scripts\python.exe -m evaluation.benchmark_v2.diagnostics.sc005_diagnostic
```

The frozen first-three scope and the separate expanded recurrence scope are documented in the [SC-005 analysis](diagnostics/sc005/analysis_report.md). Candidate generation preserves an existing SC-005 package. Report regeneration carries the diagnostics section forward and uses the reviewer decision stored in metadata.
