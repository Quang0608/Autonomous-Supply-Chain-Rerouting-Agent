<!-- Generated scenario review SHA-256 419a4e89efe0a5701ec1b42cdd0f9991eda8c117a8da39c3062f49fa04bdbee8 -->
# SC-013 — Half-open interval boundary no-impact case

Departure exactly at end_time is excluded; no other target departure is in-window.

## Exact notice

> For benchmark use only, service SVC-2ea64b2fee3ba2 is suspended for departures during the hour before 00:00 UTC on 29 January 2025.

## Hidden structured event

```json
[
  {
    "event_id": "SC-013-E1",
    "type": "SERVICE_SUSPENSION",
    "target_service_id": "SVC-2ea64b2fee3ba2",
    "start_time": "2025-01-28T23:00:00Z",
    "end_time": "2025-01-29T00:00:00Z",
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
- [ ] Check the exact end-boundary exclusion and absence of other overlaps.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
