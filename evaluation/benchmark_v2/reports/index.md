# Benchmark v2 review index

Candidate generation only. No reference is automatically approved and no frozen release is created.

| Scenario | Input | Independent impact | Recovery classification | Ranking scope | Human review |
|---|---|---|---|---|---|
| [SC-001](scenarios/SC-001/review.md) | Yes | 7 affected; full cohort 1500 plans | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| [SC-002](scenarios/SC-002/review.md) | Yes | 1 affected; full cohort 1500 plans | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| [SC-003](scenarios/SC-003/review.md) | Yes | 3 affected; full cohort 1500 plans | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| [SC-004](scenarios/SC-004/review.md) | Yes | 5 affected; full cohort 1500 plans | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| [SC-005](scenarios/SC-005/review.md) | Yes | 12 affected; full cohort 1500 plans | FEASIBLE_RECOVERY, NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | INCONCLUSIVE |
| [SC-006](scenarios/SC-006/review.md) | Yes | 0 affected; full cohort 1500 plans | N/A | N/A | PENDING_REVIEW |
| [SC-007](scenarios/SC-007/review.md) | Yes | 1 affected; full cohort 1500 plans | NO_REROUTE_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| [SC-008](scenarios/SC-008/review.md) | Yes | 3 affected; full cohort 1500 plans | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| [SC-009](scenarios/SC-009/review.md) | Yes | 8 affected; full cohort 1500 plans | DEADLINE_MISSED_ON_FIXED_PLAN, FEASIBLE_RECOVERY, NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE, NO_REROUTE_REQUIRED | EXHAUSTIVE_WITHIN_DECLARED_SCOPE, NOT_SEARCHED | PENDING_REVIEW |
| [SC-010](scenarios/SC-010/review.md) | Yes | 18 affected; full cohort 1500 plans | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| [SC-011](scenarios/SC-011/review.md) | Yes | 1 affected; full cohort 1500 plans | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| [SC-012](scenarios/SC-012/review.md) | Yes | 0 affected; full cohort 1500 plans | N/A | N/A | PENDING_REVIEW |
| [SC-013](scenarios/SC-013/review.md) | Yes | 0 affected; full cohort 1500 plans | N/A | N/A | PENDING_REVIEW |
| [SC-014](scenarios/SC-014/review.md) | Yes | CLARIFICATION_REQUIRED | N/A | N/A | PENDING_REVIEW |
| [SC-015](scenarios/SC-015/review.md) | Yes | 4 affected; full cohort 1500 plans | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |

## Coverage and readiness matrix

| Scenario | Input constructed | Impact verified | Recovery verified | Ranking reviewed | Human approval |
|---|---|---|---|---|---|
| SC-001 | Yes | YES | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| SC-002 | Yes | YES | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| SC-003 | Yes | YES | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| SC-004 | Yes | YES | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| SC-005 | Yes | YES | FEASIBLE_RECOVERY, NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | INCONCLUSIVE |
| SC-006 | Yes | YES | N/A | N/A | PENDING_REVIEW |
| SC-007 | Yes | YES | NO_REROUTE_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| SC-008 | Yes | YES | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| SC-009 | Yes | YES | DEADLINE_MISSED_ON_FIXED_PLAN, FEASIBLE_RECOVERY, NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE, NO_REROUTE_REQUIRED | EXHAUSTIVE_WITHIN_DECLARED_SCOPE, NOT_SEARCHED | PENDING_REVIEW |
| SC-010 | Yes | YES | FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE | PENDING_REVIEW |
| SC-011 | Yes | YES | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |
| SC-012 | Yes | YES | N/A | N/A | PENDING_REVIEW |
| SC-013 | Yes | YES | N/A | N/A | PENDING_REVIEW |
| SC-014 | Yes | UNRESOLVED | N/A | N/A | PENDING_REVIEW |
| SC-015 | Yes | YES | OPERATOR_INTERVENTION_REQUIRED | NOT_SEARCHED | PENDING_REVIEW |

## Production impact metrics

| Scenario | Precision | Recall | F1 |
|---|---:|---:|---:|
| SC-001 | 1.0 | 1.0 | 1.0 |
| SC-002 | 1.0 | 1.0 | 1.0 |
| SC-003 | 1.0 | 1.0 | 1.0 |
| SC-004 | 1.0 | 1.0 | 1.0 |
| SC-005 | 1.0 | 1.0 | 1.0 |
| SC-006 | 1.0 | 1.0 | 1.0 |
| SC-007 | 1.0 | 1.0 | 1.0 |
| SC-008 | 1.0 | 1.0 | 1.0 |
| SC-009 | 1.0 | 1.0 | 1.0 |
| SC-010 | 1.0 | 1.0 | 1.0 |
| SC-011 | 1.0 | 1.0 | 1.0 |
| SC-012 | 1.0 | 1.0 | 1.0 |
| SC-013 | 1.0 | 1.0 | 1.0 |
| SC-014 | NOT_EVALUATED | NOT_EVALUATED | NOT_EVALUATED |
| SC-015 | 1.0 | 1.0 | 1.0 |
