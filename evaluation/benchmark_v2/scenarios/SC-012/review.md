<!-- Generated scenario review SHA-256 d0225da736255c3d864030b2cfe3bce66c8c1f383fd98befe3fcb87ceffe565c -->
# SC-012 — Port closure producing no affected shipments

Targeted closure does not overlap a modeled operation.

## Exact notice

> SIMULATED MARITIME OPERATIONS NOTICE — NOT AN AUTHENTIC PORT ADVISORY
> 
> In the simulated schedule, Port of Buenos Aires (ARBUE) will be temporarily
> closed from 00:00 UTC on 1 January 2025 until 00:00 UTC on 2 January 2025.
> The closure applies to arrivals, departures, and transshipment operations.

## Hidden structured event

```json
[
  {
    "event_id": "SC-012-E1",
    "type": "PORT_CLOSURE",
    "target_port_id": "ARBUE",
    "start_time": "2025-01-01T00:00:00Z",
    "end_time": "2025-01-02T00:00:00Z",
    "affected_operations": [
      "ARRIVAL",
      "DEPARTURE",
      "TRANSSHIPMENT"
    ],
    "source_type": "SYNTHETIC_SIMULATED_NOTICE",
    "description": "Temporary closure of all supported operations at Port of Buenos Aires."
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

## Historical reconciliation

Enumerated target-port operations against the interval. v2 scans every plan and leg against all three operations.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check all selected operation predicates across the full cohort.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
