<!-- Generated scenario review SHA-256 890c573e28d41a746b0e314475995d235b9c0bed3c5abea3c8bd9bb2820d42b7 -->
# SC-011 — Delay interacting with a later port closure

Delay-shifted arrival is tested against a later arrival closure.

## Exact notice

> For benchmark use only, departures of service SVC-2ea64b2fee3ba2 scheduled from 2025-09-24T00:00:00Z up to, but not including, 2025-09-24T01:00:00Z incur a modeled 24-hour voyage delay. Check the resulting arrival against the separate arrival-only closure at SGSIN from 2025-09-27T10:45:47Z up to, but not including, 2025-09-27T11:45:47Z.

## Hidden structured event

```json
[
  {
    "event_id": "SC-011-E1",
    "type": "SERVICE_DELAY",
    "target_service_id": "SVC-2ea64b2fee3ba2",
    "start_time": "2025-09-24T00:00:00Z",
    "end_time": "2025-09-24T01:00:00Z",
    "source_type": "SIMULATED",
    "semantics": "DEPARTURE_WINDOW",
    "delay_hours": 24
  },
  {
    "event_id": "SC-011-E2",
    "type": "PORT_CLOSURE",
    "target_port_id": "SGSIN",
    "start_time": "2025-09-27T10:45:47Z",
    "end_time": "2025-09-27T11:45:47Z",
    "source_type": "SIMULATED",
    "affected_operations": [
      "ARRIVAL"
    ]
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
| SHIP-000001 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
- **ESCALATE_TO_OPERATOR** — Report the blocked operation and request the missing operational information or policy authority.
- Missing operational evidence. ARRIVAL_HOLDING_BERTHING_POLICY, AUTHORIZED_DIVERSION_OPTIONS, VESSEL_POSITION_AND_EXECUTION_STATE.
- **SHIP-000001 downstream timing** is unresolved after the blocked arrival. Downstream legs PLAN-SHIP-000001:L2, PLAN-SHIP-000001:L3, final ETA and deadline compliance remain unevaluated.

## Ranking evidence

Ranking does not apply to this scenario.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

[B1.1 discrepancy resolution](../../reports/b1_1_discrepancy_resolution.md)

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Verify both event windows, the delayed-arrival overlap, and the boundary of downstream evidence.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
