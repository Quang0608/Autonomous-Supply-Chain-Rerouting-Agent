<!-- Generated scenario review SHA-256 1028d00d67ec33fe2530b6a246fb3814104a82640816ad53c9474159b357952d -->
# SC-003 — Transshipment closure requiring operator intervention

Transfer occupancy overlaps a transshipment closure; handling policy is unsupported.

## Exact notice

> For this benchmark exercise, port SGSIN will be closed to transshipment handling from 2025-09-26T13:15:47Z to 2025-09-26T19:15:47Z UTC.

## Hidden structured event

```json
[
  {
    "event_id": "SC-003-E1",
    "type": "PORT_CLOSURE",
    "target_port_id": "SGSIN",
    "start_time": "2025-09-26T13:15:47Z",
    "end_time": "2025-09-26T19:15:47Z",
    "source_type": "SIMULATED",
    "affected_operations": [
      "TRANSSHIPMENT"
    ]
  }
]
```

## Independent impact and production observations

- Affected shipments (3). SHIP-000001, SHIP-000997, SHIP-EXP-000098.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 3, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000001 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
| SHIP-000997 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
| SHIP-EXP-000098 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
- **ESCALATE_TO_OPERATOR** — Report the blocked operation and request the missing operational information or policy authority.
- Missing operational evidence. TRANSSHIPMENT_HANDLING_POLICY.

## Ranking evidence

Ranking does not apply to this scenario.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check the transfer-occupancy interval and unsupported handling policy.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
