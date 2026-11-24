# SC-001 — Port departure closure with recoverable shipment

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> SIMULATED MARITIME OPERATIONS NOTICE - NOT AN AUTHENTIC PORT ADVISORY
> 
> For benchmark exercise use only: Port of Singapore (SGSIN) imposes a temporary restriction on vessel departures from 00:00 UTC through 01:00 UTC on 1 October 2025. Departures are within scope; this simulated notice does not state an arrival restriction.

## Intended condition and construction

Closure intersects a planned departure; recovery must be checked.

Preserved historical scenario input; original evidence hashes are recorded separately.

## Independent impact

- Affected shipment IDs: SHIP-000001, SHIP-000164, SHIP-000212, SHIP-000630, SHIP-000997, SHIP-EXP-000098, SHIP-EXP-000339.
- Coverage: 1500 plans and 2936 legs; 1493 unaffected.
- Statuses: DISRUPTED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000001: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000164: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000212: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000630: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000997: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-EXP-000098: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-EXP-000339: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE)

### MIN_COST alternatives

| Rank | Port sequence | Departures | ETA | Additional cost | Validation | Services |
|---:|---|---|---|---:|---|---|
| 1 | SGSIN → NLRTM → DKAAR | 2025-10-08T00:00:00.000000Z, 2025-10-29T00:00:00.000000Z | 2025-10-31T08:45:44.640000Z | 0.00 | PASS | `SVC-35a7482f2af1d0, SVC-52b237e002da4b` |
| 1 | SGSIN → VNSGN | 2025-10-08T00:00:00.000000Z | 2025-10-10T11:15:47.520000Z | 0.00 | PASS | `SVC-37336995968ed1` |
| 2 | SGSIN → VNSGN | 2025-10-15T00:00:00.000000Z | 2025-10-17T11:15:47.520000Z | 0.00 | PASS | `SVC-37336995968ed1` |
| 1 | SGSIN → JPYOK | 2025-10-08T00:00:00.000000Z | 2025-10-15T19:23:05.280000Z | 0.00 | PASS | `SVC-9487ce0240e2d0` |
| 2 | SGSIN → JPYOK | 2025-10-15T00:00:00.000000Z | 2025-10-22T19:23:05.280000Z | 0.00 | PASS | `SVC-9487ce0240e2d0` |
| 3 | SGSIN → CNSGH → JPYOK | 2025-10-08T00:00:00.000000Z, 2025-10-15T00:00:00.000000Z | 2025-10-18T09:16:50.880000Z | 1097.20 | PASS | `SVC-c88aa6c1b50312, SVC-fa2b9f1f0d9ce3` |
| 1 | SGSIN → FRLEH → DEHAM | 2025-10-08T00:00:00.000000Z, 2025-10-29T00:00:00.000000Z | 2025-10-31T03:46:22.080000Z | 0.00 | PASS | `SVC-5c819508b9dd64, SVC-6652d23b5ce744` |
| 2 | SGSIN → FRLEH → DEHAM | 2025-10-08T00:00:00.000000Z, 2025-11-05T00:00:00.000000Z | 2025-11-07T03:46:22.080000Z | 0.00 | PASS | `SVC-5c819508b9dd64, SVC-6652d23b5ce744` |
| 3 | SGSIN → FRLEH → DEHAM | 2025-10-15T00:00:00.000000Z, 2025-11-05T00:00:00.000000Z | 2025-11-07T03:46:22.080000Z | 0.00 | PASS | `SVC-5c819508b9dd64, SVC-6652d23b5ce744` |
| 4 | SGSIN → NLRTM → DEHAM | 2025-10-08T00:00:00.000000Z, 2025-10-29T00:00:00.000000Z | 2025-10-30T17:21:15.840000Z | 3.03 | PASS | `SVC-35a7482f2af1d0, SVC-534311f36a1cb7` |
| 5 | SGSIN → NLRTM → DEHAM | 2025-10-08T00:00:00.000000Z, 2025-11-05T00:00:00.000000Z | 2025-11-06T17:21:15.840000Z | 3.03 | PASS | `SVC-35a7482f2af1d0, SVC-534311f36a1cb7` |
| 1 | SGSIN → FRLEH | 2025-10-08T00:00:00.000000Z | 2025-10-27T22:35:45.600000Z | 0.00 | PASS | `SVC-5c819508b9dd64` |
| 2 | SGSIN → FRLEH | 2025-10-15T00:00:00.000000Z | 2025-11-03T22:35:45.600000Z | 0.00 | PASS | `SVC-5c819508b9dd64` |
| 3 | SGSIN → NLRTM → FRLEH | 2025-10-08T00:00:00.000000Z, 2025-10-29T00:00:00.000000Z | 2025-10-30T13:47:16.800000Z | 571.72 | PASS | `SVC-35a7482f2af1d0, SVC-84df03a882c74b` |
| 4 | SGSIN → NLRTM → FRLEH | 2025-10-08T00:00:00.000000Z, 2025-11-05T00:00:00.000000Z | 2025-11-06T13:47:16.800000Z | 571.72 | PASS | `SVC-35a7482f2af1d0, SVC-84df03a882c74b` |
| 5 | SGSIN → NLRTM → FRLEH | 2025-10-15T00:00:00.000000Z, 2025-11-05T00:00:00.000000Z | 2025-11-06T13:47:16.800000Z | 571.72 | PASS | `SVC-35a7482f2af1d0, SVC-84df03a882c74b` |
| 1 | SGSIN → THLCH | 2025-10-08T00:00:00.000000Z | 2025-10-10T20:35:22.560000Z | 0.00 | PASS | `SVC-da4bc9ff69bcf4` |
| 1 | SGSIN → CNQIN | 2025-10-08T00:00:00.000000Z | 2025-10-14T17:39:41.760000Z | 0.00 | PASS | `SVC-EXP-0a46814e21d98e` |
| 2 | SGSIN → CNQIN | 2025-10-15T00:00:00.000000Z | 2025-10-21T17:39:41.760000Z | 0.00 | PASS | `SVC-EXP-0a46814e21d98e` |



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
