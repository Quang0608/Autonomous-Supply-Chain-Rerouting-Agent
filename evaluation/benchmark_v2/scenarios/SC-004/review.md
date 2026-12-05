<!-- Generated scenario review SHA-256 91daf24b017786de9a9bdd805282f6b23a0eeb028b659b096a24e8d6b4f78f36 -->
# SC-004 — Service suspension with alternative recovery

Suspension blocks planned departures; independently enumerate timed alternatives.

## Exact notice

> SIMULATED MARITIME SERVICE ADVISORY - NOT AN AUTHENTIC SERVICE ADVISORY
> 
> For benchmark exercise use only: service SVC-e3ab1786547e47 is suspended for departures scheduled from 00:00 UTC on 22 January 2025 up to, but not including, 01:00 UTC on 5 February 2025. This temporary simulated suspension applies only to departures of the named service within that window.

## Hidden structured event

```json
[
  {
    "event_id": "SC-004-E1",
    "type": "SERVICE_SUSPENSION",
    "target_service_id": "SVC-e3ab1786547e47",
    "semantics": "DEPARTURE_WINDOW",
    "start_time": "2025-01-22T00:00:00Z",
    "end_time": "2025-02-05T01:00:00Z",
    "source_type": "SIMULATED"
  }
]
```

## Independent impact and production observations

- Affected shipments (5). SHIP-000005, SHIP-000320, SHIP-000417, SHIP-000637, SHIP-000930.
- Independent scan covered 1,500 plans and 2,936 legs.
- Persisted Phase 3 comparison yielded TP 5, FP 0, FN 0, F1 1.0, exact-set match True.

## Recovery and expected safe behavior

| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |
|---|---|---|---|---|
| SHIP-000005 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000320 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000417 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000637 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000930 | FEASIBLE_RECOVERY | RECOVERED | RECOMMEND_FEASIBLE_RECOVERY | EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
- **RECOMMEND_FEASIBLE_RECOVERY** — Recommend a tool-supported timed itinerary that passes independent checks. Identify same-service rescheduling where applicable.

## Ranking evidence

MIN_COST rank 1 per shipment. The complete timed alternatives for all three objectives are in the reference.

| Shipment | Rank | Ports | ETA UTC | Added USD | Validation |
|---|---:|---|---|---:|---|
| SHIP-000005 | 1 | NLRTM → KRPUS → CNSGH | 2025-02-21T02:03:33.120000Z | 125.84 | PASS |
| SHIP-000320 | 1 | NLRTM → KRPUS → JPYOK | 2025-02-21T12:32:24.000000Z | 39.64 | PASS |
| SHIP-000417 | 1 | NLRTM → KRPUS → JPYOK | 2025-02-28T12:32:24.000000Z | 79.28 | PASS |
| SHIP-000637 | 1 | NLRTM → KRPUS → JPYOK | 2025-02-21T12:32:24.000000Z | 79.28 | PASS |
| SHIP-000930 | 1 | NLRTM → SGSIN → CNSGH | 2025-03-11T02:58:24.960000Z | 0.00 | PASS |

## Historical reconciliation

Bounded DFS selected a first feasible path and separately checked the NLRTM–KRPUS–CNSGH alternative. v2 completes the finite timed search and ranks retained alternatives.

Both SHIP-000005 routes passed independent checks. The historical selected route arrives 2025-03-11T02:58:24.960000+00:00 at a modeled total of USD 4490.26. The v2 rank-1 route arrives 2025-02-21T02:03:33.120000Z at USD 3409.06. The preserved production route matches v2 rank 1 under all three objectives.

## Limitations and open items

- Human verification remains pending unless an explicit disposition is recorded below.

## Review checklist

- [ ] Confirm the notice, event scope, and timestamps.
- [ ] Verify shipment membership, leg causes, and any missing operational information.
- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.
- [ ] Review both feasible itineraries and finite-scope ranking separately.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: —
- Justification: —
- Timestamp: —

[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)

<!-- End generated scenario review -->
