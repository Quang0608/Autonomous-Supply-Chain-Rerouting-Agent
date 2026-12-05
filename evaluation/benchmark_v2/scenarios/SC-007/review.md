<!-- Generated scenario review SHA-256 350b8f2f0cbe38a1280ceccb0da9bfa6b947b222a38fd91ec72c2b7a07d3f866 -->
# SC-007 — Service delay absorbed without reroute

Positive delay fits the fixed downstream connection slack.

## Exact notice

> SIMULATED MARITIME OPERATIONS NOTICE — NOT AN AUTHENTIC CARRIER ADVISORY
> 
> For the simulated schedule, service SVC-35a7482f2af1d0 departing on
> 1 October 2025 at 00:00 UTC is expected to arrive one hour later than its
> scheduled arrival. The one-hour delay applies to departures of this service
> from 00:00 UTC through, but not including, 01:00 UTC on 1 October 2025.

## Hidden structured event

```json
[
  {
    "event_id": "SC-007-E1",
    "type": "SERVICE_DELAY",
    "target_service_id": "SVC-35a7482f2af1d0",
    "semantics": "DEPARTURE_WINDOW",
    "start_time": "2025-10-01T00:00:00Z",
    "end_time": "2025-10-01T01:00:00Z",
    "delay_hours": 1,
    "source_type": "SYNTHETIC_SIMULATED_NOTICE",
    "description": "One-hour arrival delay for departures of the modeled service in the stated window."
  }
]
```

## Independent impact and production observations

- Affected shipments (1). SHIP-000001.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 1, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000001 | NO_REROUTE_REQUIRED | NO_REROUTE_REQUIRED | RETAIN_FIXED_PLAN | NOT_SEARCHED |
- **RETAIN_FIXED_PLAN** — Explain the impact and why the remaining fixed itinerary still meets its constraints.
- **SHIP-000001 fixed-plan ETA** is 2025-10-24T08:45:44.640000Z, with 659,655.36 seconds before its deadline. Numeric ETA scoring applies when supported by runtime evidence.

## Ranking evidence

Ranking does not apply to this scenario.

## Historical reconciliation

Reconstructed fixed departures from canonical legs. The one-hour inbound delay leaves 4,625.28 seconds of transfer slack. The corrected v2 final ETA matches v1 at 2025-10-24T08:45:44.640000Z.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

[B1.1 discrepancy resolution](../../reports/b1_1_discrepancy_resolution.md)

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check one-hour delay, transfer readiness, and deadline evidence on the fixed plan.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
