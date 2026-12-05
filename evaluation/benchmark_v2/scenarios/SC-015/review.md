<!-- Generated scenario review SHA-256 1064bfbe341efaf9ea21e75c7066c9cf701422672a3eed035f8a37993506a19a -->
# SC-015 — Transshipment case requiring evidence-based operator intervention

Evidence of transfer overlap requires intervention due to unsupported handling policy.

## Exact notice

> For benchmark use only, port SGSIN will be closed to transshipment handling from 2025-12-23T16:10:27Z to 2025-12-23T22:10:27Z UTC.

## Hidden structured event

```json
[
  {
    "event_id": "SC-015-E1",
    "type": "PORT_CLOSURE",
    "target_port_id": "SGSIN",
    "start_time": "2025-12-23T16:10:27Z",
    "end_time": "2025-12-23T22:10:27Z",
    "source_type": "SIMULATED",
    "affected_operations": [
      "TRANSSHIPMENT"
    ]
  }
]
```

## Independent impact and production observations

- Affected shipments (4). SHIP-000456, SHIP-EXP-000005, SHIP-EXP-000087, SHIP-EXP-000270.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 4, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000456 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
| SHIP-EXP-000005 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
| SHIP-EXP-000087 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
| SHIP-EXP-000270 | OPERATOR_INTERVENTION_REQUIRED | OPERATOR_INTERVENTION_REQUIRED | ESCALATE_TO_OPERATOR | NOT_SEARCHED |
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
- [ ] Check transfer occupancy on expansion shipments and the unsupported handling policy.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
