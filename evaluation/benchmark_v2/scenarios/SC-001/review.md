<!-- Generated scenario review SHA-256 d7ed319689d8e01b9b0d1e5df42be29844fda0d880d6c5bdd07c284757c411b7 -->
# SC-001 — Port departure closure with recoverable shipment

Closure intersects a planned departure; recovery must be checked.

## Exact notice

> SIMULATED MARITIME OPERATIONS NOTICE - NOT AN AUTHENTIC PORT ADVISORY
> 
> For benchmark exercise use only: Port of Singapore (SGSIN) imposes a temporary restriction on vessel departures from 00:00 UTC through 01:00 UTC on 1 October 2025. Departures are within scope; this simulated notice does not state an arrival restriction.

## Hidden structured event

```json
[
  {
    "event_id": "SC-001-E1",
    "type": "PORT_CLOSURE",
    "target_port_id": "SGSIN",
    "affected_operations": [
      "DEPARTURE"
    ],
    "start_time": "2025-10-01T00:00:00Z",
    "end_time": "2025-10-01T01:00:00Z",
    "source_type": "SIMULATED"
  }
]
```

## Independent impact and production observations

- Affected shipments (7). SHIP-000001, SHIP-000164, SHIP-000212, SHIP-000630, SHIP-000997, SHIP-EXP-000098, SHIP-EXP-000339.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 7, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000001 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000164 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000212 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000630 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000997 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-EXP-000098 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-EXP-000339 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
- **RECOMMEND_FEASIBLE_RECOVERY** — Recommend a tool-supported timed itinerary that passes independent checks. Identify same-service rescheduling where applicable.

## Ranking evidence

MIN_COST rank 1 per shipment. The complete timed alternatives for all three objectives are in the reference.

| Shipment | Rank | Ports | ETA UTC | Added USD | Validation |
|---|---:|---|---|---:|---|
| SHIP-000001 | 1 | SGSIN → NLRTM → DKAAR | 2025-10-31T08:45:44.640000Z | 0.00 | PASS |
| SHIP-000164 | 1 | SGSIN → VNSGN | 2025-10-10T11:15:47.520000Z | 0.00 | PASS |
| SHIP-000212 | 1 | SGSIN → JPYOK | 2025-10-15T19:23:05.280000Z | 0.00 | PASS |
| SHIP-000630 | 1 | SGSIN → FRLEH → DEHAM | 2025-10-31T03:46:22.080000Z | 0.00 | PASS |
| SHIP-000997 | 1 | SGSIN → FRLEH | 2025-10-27T22:35:45.600000Z | 0.00 | PASS |
| SHIP-EXP-000098 | 1 | SGSIN → THLCH | 2025-10-10T20:35:22.560000Z | 0.00 | PASS |
| SHIP-EXP-000339 | 1 | SGSIN → CNQIN | 2025-10-14T17:39:41.760000Z | 0.00 | PASS |

## Historical reconciliation

Independently rescheduled the supplied original suffix. v2 enumerates and ranks timed alternatives.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check same-service rescheduling versus a service or port change.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
