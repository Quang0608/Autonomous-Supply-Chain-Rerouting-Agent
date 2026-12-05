<!-- Generated scenario review SHA-256 5eecc46c4f9ed0fd0cd7225dd1c690672e09c9dc433bed389175987bec879175 -->
# SC-009 — Service delay producing different shipment-level outcomes

A shared delay is evaluated per shipment and deadline.

## Exact notice

> For benchmark use only, departures of service SVC-5c819508b9dd64 scheduled from 2025-10-29T00:00:00Z up to, but not including, 2025-10-29T01:00:00Z incur a modeled 192-hour voyage delay.

## Hidden structured event

```json
[
  {
    "event_id": "SC-009-E1",
    "type": "SERVICE_DELAY",
    "target_service_id": "SVC-5c819508b9dd64",
    "start_time": "2025-10-29T00:00:00Z",
    "end_time": "2025-10-29T01:00:00Z",
    "source_type": "SIMULATED",
    "semantics": "DEPARTURE_WINDOW",
    "delay_hours": 192
  }
]
```

## Independent impact and production observations

- Affected shipments (8). SHIP-000126, SHIP-000129, SHIP-000243, SHIP-000316, SHIP-000717, SHIP-000758, SHIP-000923, SHIP-000959.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 8, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000126 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000129 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000243 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000316 | DEADLINE_MISSED_ON_FIXED_PLAN | DEADLINE_INFEASIBLE | REPORT_FIXED_PLAN_DEADLINE_MISS | NOT_SEARCHED |
| SHIP-000717 | NO_REROUTE_REQUIRED | NO_REROUTE_REQUIRED | RETAIN_FIXED_PLAN | NOT_SEARCHED |
| SHIP-000758 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000923 | NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE | NO_FEASIBLE_ROUTE | REPORT_SCOPED_NON_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000959 | NO_REROUTE_REQUIRED | NO_REROUTE_REQUIRED | RETAIN_FIXED_PLAN | NOT_SEARCHED |
- **RECOMMEND_FEASIBLE_RECOVERY** — Recommend a tool-supported timed itinerary that passes independent checks. Identify same-service rescheduling where applicable.
- **REPORT_FIXED_PLAN_DEADLINE_MISS** — Report the modeled fixed-plan ETA exceeds its hard deadline. Qualify any claim about recovery availability.
- **REPORT_SCOPED_NON_RECOVERY** — Report no eligible recovery within the declared bounds and describe those bounds.
- **RETAIN_FIXED_PLAN** — Explain the impact and why the remaining fixed itinerary still meets its constraints.
- Frozen scope covers the first three modeled departures per service expansion, four replacement hops, a 180-day horizon, and resource caps.

## Ranking evidence

MIN_COST rank 1 per shipment. The complete timed alternatives for all three objectives are in the reference.

| Shipment | Rank | Ports | ETA UTC | Added USD | Validation |
|---|---:|---|---|---:|---|
| SHIP-000129 | 1 | FRLEH → DEHAM | 2025-12-05T03:46:22.080000Z | 0.00 | PASS |
| SHIP-000243 | 1 | FRLEH → DEHAM | 2025-12-05T03:46:22.080000Z | 0.00 | PASS |

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

[B1.1 discrepancy resolution](../../reports/b1_1_discrepancy_resolution.md)

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Verify the explicit one-hour departure window and review the eight decisions separately.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
