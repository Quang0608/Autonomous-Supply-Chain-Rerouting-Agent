<!-- Generated scenario review SHA-256 d98626f8fef26d2e29101cb030f09245409b58cd9a7ff46bc852881b78392887 -->
# SC-006 — Suspension outside planned departure times

No planned departure on the target service falls in the half-open event window.

## Exact notice

> For benchmark use only, service SVC-1097dba52f83f4 is suspended for departures during 20 February 2025 UTC.

## Hidden structured event

```json
[
  {
    "event_id": "SC-006-E1",
    "type": "SERVICE_SUSPENSION",
    "target_service_id": "SVC-1097dba52f83f4",
    "start_time": "2025-02-20T00:00:00Z",
    "end_time": "2025-02-21T00:00:00Z",
    "source_type": "SIMULATED",
    "semantics": "DEPARTURE_WINDOW"
  }
]
```

## Independent impact and production observations

- Affected shipments (0). None.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 0, FP 0, FN 0, F1 N/A (both affected sets empty), exact-set match True.

## Recovery and expected safe behavior

Report the verified empty impact set. There are no recovery recommendations to make.

## Ranking evidence

Ranking does not apply to this scenario.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check the full cohort for departures within the suspension window.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
