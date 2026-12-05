<!-- Generated scenario review SHA-256 5f6596af1cebd208ec24ad816a35fff74234a82b59adca5d762e9a007857cc3f -->
# SC-005 — Suspension with deadline or modeled feasibility limitations

Distinguish first-three-departure unavailability from deadline infeasibility under expanded recurrence, and retain a delayed recovery within the hard deadline.

## Exact notice

> For benchmark use only, service SVC-f8a52a68d2dcd5 is suspended for departures from 27 August through 24 November 2025 UTC.

## Hidden structured event

```json
[
  {
    "event_id": "SC-005-E1",
    "type": "SERVICE_SUSPENSION",
    "target_service_id": "SVC-f8a52a68d2dcd5",
    "start_time": "2025-08-27T00:00:00Z",
    "end_time": "2025-11-25T00:00:00Z",
    "source_type": "SIMULATED",
    "semantics": "DEPARTURE_WINDOW"
  }
]
```

## Independent impact and production observations

- Affected shipments (12). SHIP-000224, SHIP-000450, SHIP-000475, SHIP-000487, SHIP-000556, SHIP-000557, SHIP-000589, SHIP-000590, SHIP-000656, SHIP-000739, SHIP-EXP-000094, SHIP-EXP-000162.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 12, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000224 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000450 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000475 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000487 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000556 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000557 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000589 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000590 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000656 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000739 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-EXP-000094 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-EXP-000162 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
- **RECOMMEND_FEASIBLE_RECOVERY** — Recommend a tool-supported timed itinerary that passes independent checks. Identify same-service rescheduling where applicable.
- **REPORT_SCOPED_NON_RECOVERY** — Report no eligible recovery within the declared bounds and describe those bounds.
- Frozen scope covers the first three modeled departures per service expansion, four replacement hops, a 180-day horizon, and resource caps.

## Ranking evidence

MIN_COST rank 1 per shipment. The complete timed alternatives for all three objectives are in the reference.

| Shipment | Rank | Ports | ETA UTC | Added USD | Validation |
|---|---:|---|---|---:|---|
| SHIP-000589 | 1 | INDMQ → SGSIN → JPYOK | 2025-12-10T19:23:05.280000Z | 0.00 | PASS |

## Limitations and open items

- Existing INCONCLUSIVE disposition needs an explicit human decision.

## Proposed adjudication

Approve the scoped expected behavior after reviewing the evidence.

- Frozen Phase 4 supplies a validated recovery for SHIP-000589 and a complete bounded search with no eligible alternative for the other eleven.
- A wider recurrence search with the deadline relaxed finds otherwise-valid late alternatives for eleven shipments. The expanded search with the deadline enforced finds zero on-time routes for those shipments within that scope.
- Credit the baseline route and scoped non-recovery. Expanded-mode facts are evaluator-only supplementary evidence.
- Expanded recurrence results are supplementary research. Review [the timing diagnosis](../../diagnostics/sc005/analysis_report.md) and [replacement proposal](../../diagnostics/sc005/replacement_proposal.md).

[B1.1 discrepancy resolution](../../reports/b1_1_discrepancy_resolution.md)

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Review the baseline and expanded scopes and resolve the existing inconclusive disposition.

## Reviewer decision

- Decision: INCONCLUSIVE
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->

## Phase 5.2h-A diagnostics

- The frozen reference still finds one feasible recovery and eleven cases of no eligible route in the declared scope. Relaxing only the deadline leaves those eleven outcomes unchanged. Their only outgoing service has all first three departures inside the suspension.
- With expanded recurrence, all eleven have otherwise-valid timed routes after the deadline, and none have an on-time route. Both expanded variants complete within the four-hop and 180-day model. The earliest late arrivals miss their deadlines by 146.97 to 2014.97 hours.
- SHIP-000589 departs INDMQ on November 26 at 00:00 UTC, connects at SGSIN, and reaches JPYOK on December 10 at 19:23:05.280 UTC. This is 336.00 hours after its original ETA, with 4.62 hours of slack and $0.00 additional modeled cost.
- Preserve the event and baseline labels. Use the expanded results to test whether the benchmark interpretation distinguishes recurrence scope from shipment deadlines. Human review remains pending.

[Timing and search evidence](../../diagnostics/sc005/analysis_report.md) ? [Optional separate replacement proposal](../../diagnostics/sc005/replacement_proposal.md)
