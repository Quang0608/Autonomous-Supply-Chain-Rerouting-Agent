# Phase 5.2g implementation report

**Milestone state: PARTIAL - REVIEW BLOCKED**

This is a candidate review package for all 15 catalog cases. It does not approve references or freeze benchmark v2. The independent reference engine reads canonical JSON and does not import Phase 3, Phase 4, or the production route validator. Production records are stored separately under each scenario's `production/` directory and `comparison.json`.

## Recovery inventory

- Stages 1-4 complete: preflight/inventory, reference engine, six historical fixture reconstruction, and nine new scenario constructions.
- Stage 5 complete from persisted Neo4j production checkpoints for 14 executable cases; SC-014 is intentionally clarification-only and was never submitted as a structured event.
- Stage 6 complete: 15 per-scenario `review.md` files and the linked [review index](reports/index.md).
- Historical input/reference/comparison hashes match the ledger. Dataset and policy hashes match the frozen values.
- The expensive generation ran twice sequentially. All 90 candidate scenario artifacts had identical SHA-256 values. Production checkpoints were reused for offline metric reconciliation.
- A later single-case attempt to reconnect to Neo4j hit `AuthenticationRateLimit` after incorrect credentials; it did not alter artifacts. Earlier benchmark target/parity audit was recorded PASS. No repeated login attempts were made.

## Scenario matrix

| Scenario | Review state | Affected | Independent recovery classification | Search scope |
|---|---:|---:|---|---|
| [SC-001](scenarios/SC-001/review.md) | PENDING_REVIEW | 7 | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| [SC-002](scenarios/SC-002/review.md) | PENDING_REVIEW | 1 | OPERATOR_INTERVENTION_REQUIRED | N/A |
| [SC-003](scenarios/SC-003/review.md) | PENDING_REVIEW | 3 | OPERATOR_INTERVENTION_REQUIRED | N/A |
| [SC-004](scenarios/SC-004/review.md) | PENDING_REVIEW | 5 | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| [SC-005](scenarios/SC-005/review.md) | INCONCLUSIVE | 12 | FEASIBLE_RECOVERY,NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| [SC-006](scenarios/SC-006/review.md) | PENDING_REVIEW | 0 | N/A | N/A |
| [SC-007](scenarios/SC-007/review.md) | PENDING_REVIEW | 1 | NO_REROUTE_REQUIRED | N/A |
| [SC-008](scenarios/SC-008/review.md) | PENDING_REVIEW | 3 | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| [SC-009](scenarios/SC-009/review.md) | PENDING_REVIEW | 8 | DEADLINE_MISSED_ON_FIXED_PLAN,FEASIBLE_RECOVERY,NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE,NO_REROUTE_REQUIRED | EXHAUSTIVE_WITHIN_DECLARED_SCOPE,N/A |
| [SC-010](scenarios/SC-010/review.md) | PENDING_REVIEW | 18 | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| [SC-011](scenarios/SC-011/review.md) | PENDING_REVIEW | 1 | OPERATOR_INTERVENTION_REQUIRED | N/A |
| [SC-012](scenarios/SC-012/review.md) | PENDING_REVIEW | 0 | N/A | N/A |
| [SC-013](scenarios/SC-013/review.md) | PENDING_REVIEW | 0 | N/A | N/A |
| [SC-014](scenarios/SC-014/review.md) | PENDING_REVIEW | 0 | CLARIFICATION_REQUIRED | N/A |
| [SC-015](scenarios/SC-015/review.md) | PENDING_REVIEW | 4 | OPERATOR_INTERVENTION_REQUIRED | N/A |

## Production comparison summary

The original Phase 5.2g output below used an empty-set F1 convention that B1 supersedes. The [B1 index](reports/index.md) and [scoring contract](reports/scoring_contract.md) give the current conventions and readiness.

- Affected shipment membership: TP `63`, FP `0`, FN `0` across the full cohort; precision, recall, and F1 are 1.0 for all executable cases, including empty-set no-impact cases.
- Direct impact-cause agreement: `63/63` after comparing direct causes and excluding explanatory downstream-connection traces; transshipment nomenclature is normalized by event and operation.
- Recovery classification agreement: `63/63` shipment records. SC-005 remains independently `INCONCLUSIVE` overall.
- Rank-1 timed route signatures: `0` disagreements among applicable complete reference searches. Service IDs and UTC departure timestamps are compared; a different valid alternative is not counted as an error.
- Parser accuracy and CrewAI metrics: `NOT_EVALUATED`.
- SC-014: `CLARIFICATION_REQUIRED`; production Phase 3/4 status is `NOT_RUN`.

## SC-004 investigation

The preserved historical DFS route for `SHIP-000005` was feasible, and the old Phase 4 route also passed independent feasibility checks. The historical comparison did not establish that cheaper candidates were absent. The new independent enumeration completed the declared finite search, found the Phase 4 route first under all three objectives, and the persisted production route signature agrees with it. The prior mismatch is consistent with insufficient reference enumeration; no route was hardcoded.

## Search bounds and unresolved evidence

- Recovery scope is finite and model-based: directed simple paths, max four replacement hops, 180-day horizon, first three recurrence departures per expanded service, and caps of 20,000 expansions, 2,000 completed alternatives, and 1,000 labels per port. Caps are reported; the result means optimal only within the declared completed search space.
- SC-005 has 12 affected shipments. Some recoveries are feasible and some have no eligible route within the declared scope, but the intended deadline limitation is not established strongly enough to distinguish operational infeasibility from model scope. Status remains `INCONCLUSIVE`.
- Arrival/transshipment closures require operator intervention because vessel handling and berth/transfer actions are not modeled. No unmodeled operational assumptions were filled in.
- SC-006 and SC-013 are verified no-impact cases. SC-013?s departure is exactly at the excluded half-open end boundary.
- No live sailing availability, booking, shared residual capacity, customs, or vessel position is represented.

## Tests and reproducibility

- Full suite: `.venv\Scripts\python.exe -m pytest -q` ? `98 passed, 25 subtests passed`.
- Reference generation reproducibility: two sequential generation runs ? 90 artifacts, zero SHA-256 mismatches; see [reproducibility.json](reports/reproducibility.json).
- All 106 benchmark v2 JSON files parse; no temporary `.tmp` outputs remain.
- Frozen dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`.
- Frozen recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- Historical reference ledger: `reference_engine/historical_sha256.json`; zero mismatches.
- Commands: `python evaluation/benchmark_v2/generate_benchmark.py`, `python evaluation/benchmark_v2/run_comparisons.py`, `python evaluation/benchmark_v2/reconcile_comparisons.py`, `python evaluation/benchmark_v2/build_reports.py`.

## Review disposition

- All 14 executable scenario records remain `PENDING_REVIEW`, except SC-005 which is explicitly `INCONCLUSIVE`. SC-014 is a `PENDING_REVIEW` clarification case.
- No references were approved. No frozen release was created. No CrewAI work, commit, or push was performed.
- Existing A2/B/C changes and historical evidence remain present. Frozen canonical JSON, policy and Neo4j records were not modified.

## Phase 5.2h-A follow-up

The [SC-005 diagnosis](diagnostics/sc005/analysis_report.md) resolves the interpretation of the eleven unsuccessful frozen-scope searches. The only outgoing service has its first three departures suspended for each of these shipments. Complete expanded recurrence searches find otherwise-valid routes for all eleven, with every ETA past its shipment deadline. The original event, baseline reference and comparison are preserved, and the existing review disposition awaits human action.
