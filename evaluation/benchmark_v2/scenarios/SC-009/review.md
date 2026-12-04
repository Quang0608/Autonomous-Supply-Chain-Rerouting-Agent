# SC-009 — Service delay producing different shipment-level outcomes

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> For benchmark use only, departures of service SVC-5c819508b9dd64 at 2025-10-29T00:00:00Z UTC incur a modeled 192-hour delay.

## Intended condition and construction

A shared delay is evaluated per shipment and deadline.

Canonical same-time group SVC-5c819508b9dd64 at day offset 301 has three final-leg shipments; 192h arithmetic produces both deadline-met and deadline-missed results.

## Independent impact

- Affected shipment IDs: SHIP-000126, SHIP-000129, SHIP-000243, SHIP-000316, SHIP-000717, SHIP-000758, SHIP-000923, SHIP-000959.
- Coverage: 1500 plans and 2936 legs; 1492 unaffected.
- Statuses: DELAY_ABSORBED, HARD_DEADLINE_MISSED, MISSED_CONNECTION.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000126: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000129: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000243: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000316: DEADLINE_MISSED_ON_FIXED_PLAN (not searched); SHIP-000717: NO_REROUTE_REQUIRED (not searched); SHIP-000758: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000923: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000959: NO_REROUTE_REQUIRED (not searched)

### MIN_COST alternatives

| Rank | Port sequence | Departures | ETA | Additional cost | Validation | Services |
|---:|---|---|---|---:|---|---|
| 1 | FRLEH → DEHAM | 2025-12-03T00:00:00.000000Z | 2025-12-05T03:46:22.080000Z | 0.00 | PASS | `SVC-6652d23b5ce744` |
| 2 | FRLEH → DEHAM | 2025-12-10T00:00:00.000000Z | 2025-12-12T03:46:22.080000Z | 0.00 | PASS | `SVC-6652d23b5ce744` |
| 3 | FRLEH → DEHAM | 2025-12-17T00:00:00.000000Z | 2025-12-19T03:46:22.080000Z | 0.00 | PASS | `SVC-6652d23b5ce744` |
| 4 | FRLEH → NLRTM → DEHAM | 2025-12-03T00:00:00.000000Z, 2025-12-10T00:00:00.000000Z | 2025-12-11T17:21:15.840000Z | 1019.40 | PASS | `SVC-e94d50a21218c5, SVC-534311f36a1cb7` |
| 5 | FRLEH → NLRTM → DEHAM | 2025-12-03T00:00:00.000000Z, 2025-12-17T00:00:00.000000Z | 2025-12-18T17:21:15.840000Z | 1019.40 | PASS | `SVC-e94d50a21218c5, SVC-534311f36a1cb7` |
| 1 | FRLEH → DEHAM | 2025-12-03T00:00:00.000000Z | 2025-12-05T03:46:22.080000Z | 0.00 | PASS | `SVC-6652d23b5ce744` |



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
