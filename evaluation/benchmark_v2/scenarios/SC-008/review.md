<!-- Generated scenario review SHA-256 4f629bb0767d9f563de0dc671025f2c1173004f1c3926ed00b5bd85f187bae0e -->
# SC-008 — Service delay causing a missed connection

Delay exceeds minimum-transfer connection slack.

## Exact notice

> SIMULATED MARITIME SERVICE ADVISORY - NOT AN AUTHENTIC SERVICE ADVISORY
> 
> For benchmark exercise use only: departures of service SVC-35a7482f2af1d0 scheduled from 00:00 UTC up to, but not including, 01:00 UTC on 10 September 2025 are subject to a three-hour journey delay. The stated window applies to scheduled departures of this service only.

## Hidden structured event

```json
[
  {
    "event_id": "SC-008-E1",
    "type": "SERVICE_DELAY",
    "target_service_id": "SVC-35a7482f2af1d0",
    "semantics": "DEPARTURE_WINDOW",
    "start_time": "2025-09-10T00:00:00Z",
    "end_time": "2025-09-10T01:00:00Z",
    "delay_hours": 3,
    "source_type": "SIMULATED"
  }
]
```

## Independent impact and production observations

- Affected shipments (3). SHIP-000026, SHIP-000424, SHIP-000741.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 3, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000026 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000424 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000741 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
- **RECOMMEND_FEASIBLE_RECOVERY** — Recommend a tool-supported timed itinerary that passes independent checks. Identify same-service rescheduling where applicable.

## Ranking evidence

MIN_COST rank 1 per shipment. The complete timed alternatives for all three objectives are in the reference.

| Shipment | Rank | Ports | ETA UTC | Added USD | Validation |
|---|---:|---|---|---:|---|
| SHIP-000026 | 1 | NLRTM → ESPNY | 2025-10-13T03:08:47.040000Z | 0.00 | PASS |
| SHIP-000424 | 1 | NLRTM → GBBPT | 2025-10-10T06:28:56.640000Z | 0.00 | PASS |
| SHIP-000741 | 1 | NLRTM → GBBPT | 2025-10-10T06:28:56.640000Z | 0.00 | PASS |

## Historical reconciliation

Independently rescheduled the original suffix after a missed connection. v2 enumerates and ranks timed alternatives.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check missed-connection timing and feasible later-sailing evidence.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
