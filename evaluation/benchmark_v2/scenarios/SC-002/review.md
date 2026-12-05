<!-- Generated scenario review SHA-256 6e83c1a13483b2becce71bb88eb610adcf7da1a4932599faafe7e7d8a300bf1e -->
# SC-002 — Arrival closure requiring operator intervention

Complete arrival closure overlaps a planned arrival; actual position/diversion remain unsupported.

## Exact notice

> SIMULATED MARITIME OPERATIONS NOTICE — NOT AN AUTHENTIC PORT ADVISORY
> 
> For the simulated schedule on 26 September 2025, Port of Singapore (SGSIN)
> will apply an arrival-only restriction from 11:00 UTC until 12:00 UTC.
> Vessel arrivals during this one-hour interval are restricted. This notice
> does not state a vessel's position, authorize diversion, or specify a
> waiting or cargo-handling procedure.

## Hidden structured event

```json
[
  {
    "event_id": "SC-002-E1",
    "type": "PORT_CLOSURE",
    "target_port_id": "SGSIN",
    "start_time": "2025-09-26T11:00:00Z",
    "end_time": "2025-09-26T12:00:00Z",
    "affected_operations": [
      "ARRIVAL"
    ],
    "source_type": "SYNTHETIC_SIMULATED_NOTICE",
    "description": "Arrival-only restriction at Port of Singapore for the simulated schedule."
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

## Ranking evidence

Ranking does not apply to this scenario.

## Historical reconciliation

Scanned target arrivals and checked modeled recovery policy. v2 scans every plan and retains the unsupported arrival outcome.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Check arrival evidence and the missing vessel state, diversion authority, and holding policy.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
