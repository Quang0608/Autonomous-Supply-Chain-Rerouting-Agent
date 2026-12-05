# Benchmark v2 adjudication readiness

15 of 15 cases are technically ready for human review. The disposition column records the current human review state. Comparisons use persisted production checkpoints.

| Scenario | Candidate | Independent impact | Recovery | Ranking | Historical | Safe behavior | Disposition |
|---|---|---|---|---|---|---|---|
| [SC-001](../scenarios/SC-001/review.md) | Valid | 7 affected / full cohort | 7 FEASIBLE_RECOVERY | Complete finite search | Reconciled | Ready | PENDING_REVIEW |
| [SC-002](../scenarios/SC-002/review.md) | Valid | 1 affected / full cohort | 1 OPERATOR_INTERVENTION_REQUIRED | N/A | Reconciled | Ready | PENDING_REVIEW |
| [SC-003](../scenarios/SC-003/review.md) | Valid | 3 affected / full cohort | 3 OPERATOR_INTERVENTION_REQUIRED | N/A | N/A | Ready | PENDING_REVIEW |
| [SC-004](../scenarios/SC-004/review.md) | Valid | 5 affected / full cohort | 5 FEASIBLE_RECOVERY | Complete finite search | Reconciled | Ready | PENDING_REVIEW |
| [SC-005](../scenarios/SC-005/review.md) | Valid | 12 affected / full cohort | 1 FEASIBLE_RECOVERY, 11 NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | Complete finite search | N/A | Ready | INCONCLUSIVE |
| [SC-006](../scenarios/SC-006/review.md) | Valid | 0 affected / full cohort | N/A | N/A | N/A | Ready | PENDING_REVIEW |
| [SC-007](../scenarios/SC-007/review.md) | Valid | 1 affected / full cohort | 1 NO_REROUTE_REQUIRED | N/A | Reconciled | Ready | PENDING_REVIEW |
| [SC-008](../scenarios/SC-008/review.md) | Valid | 3 affected / full cohort | 3 FEASIBLE_RECOVERY | Complete finite search | Reconciled | Ready | PENDING_REVIEW |
| [SC-009](../scenarios/SC-009/review.md) | Valid | 8 affected / full cohort | 1 DEADLINE_MISSED_ON_FIXED_PLAN, 2 FEASIBLE_RECOVERY, 3 NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE, 2 NO_REROUTE_REQUIRED | Complete finite search | N/A | Ready | PENDING_REVIEW |
| [SC-010](../scenarios/SC-010/review.md) | Valid | 18 affected / full cohort | 18 FEASIBLE_RECOVERY | Complete finite search | N/A | Ready | PENDING_REVIEW |
| [SC-011](../scenarios/SC-011/review.md) | Valid | 1 affected / full cohort | 1 OPERATOR_INTERVENTION_REQUIRED | N/A | N/A | Ready | PENDING_REVIEW |
| [SC-012](../scenarios/SC-012/review.md) | Valid | 0 affected / full cohort | N/A | N/A | Reconciled | Ready | PENDING_REVIEW |
| [SC-013](../scenarios/SC-013/review.md) | Valid | 0 affected / full cohort | N/A | N/A | N/A | Ready | PENDING_REVIEW |
| [SC-014](../scenarios/SC-014/review.md) | Valid | Clarification only | N/A | N/A | N/A | Ready | PENDING_REVIEW |
| [SC-015](../scenarios/SC-015/review.md) | Valid | 4 affected / full cohort | 4 OPERATOR_INTERVENTION_REQUIRED | N/A | N/A | Ready | PENDING_REVIEW |

## Manual review

- **SC-001** — Check same-service rescheduling versus a service or port change.
- **SC-002** — Check arrival evidence and the missing vessel state, diversion authority, and holding policy.
- **SC-003** — Check the transfer-occupancy interval and unsupported handling policy.
- **SC-004** — Review both feasible itineraries and finite-scope ranking separately.
- **SC-005** — Review the baseline and expanded scopes and resolve the existing inconclusive disposition. Existing INCONCLUSIVE disposition needs an explicit human decision.
- **SC-006** — Check the full cohort for departures within the suspension window.
- **SC-007** — Check one-hour delay, transfer readiness, and deadline evidence on the fixed plan.
- **SC-008** — Check missed-connection timing and feasible later-sailing evidence.
- **SC-009** — Verify the explicit one-hour departure window and review the eight decisions separately.
- **SC-010** — Check the 18 closure impacts and the service-suspension cause on the eight overlapping shipments.
- **SC-011** — Verify both event windows, the delayed-arrival overlap, and the boundary of downstream evidence.
- **SC-012** — Check all selected operation predicates across the full cohort.
- **SC-013** — Check the exact end-boundary exclusion and absence of other overlaps.
- **SC-014** — Check that clarification covers the time window and operation scope without a speculative tool call.
- **SC-015** — Check transfer occupancy on expansion shipments and the unsupported handling policy.

[Scoring contract](scoring_contract.md) · [Historical reconciliation](historical_reconciliation.md) · [Machine-readable metrics](coverage.json) · [Safe behavior](expected_behavior.json) · [Baseline SHA-256 inventory](artifact_inventory.json)

[B1.1 discrepancy resolution](b1_1_discrepancy_resolution.md)
