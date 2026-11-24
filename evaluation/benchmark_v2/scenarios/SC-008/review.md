# SC-008 — Service delay causing a missed connection

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> SIMULATED MARITIME SERVICE ADVISORY - NOT AN AUTHENTIC SERVICE ADVISORY
> 
> For benchmark exercise use only: departures of service SVC-35a7482f2af1d0 scheduled from 00:00 UTC up to, but not including, 01:00 UTC on 10 September 2025 are subject to a three-hour journey delay. The stated window applies to scheduled departures of this service only.

## Intended condition and construction

Delay exceeds minimum-transfer connection slack.

Preserved historical scenario input; original evidence hashes are recorded separately.

## Independent impact

- Affected shipment IDs: SHIP-000026, SHIP-000424, SHIP-000741.
- Coverage: 1500 plans and 2936 legs; 1497 unaffected.
- Statuses: MISSED_CONNECTION.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000026: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000424: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000741: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE)

### MIN_COST alternatives

| Rank | Port sequence | Departures | ETA | Additional cost | Validation | Services |
|---:|---|---|---|---:|---|---|
| 1 | NLRTM → ESPNY | 2025-10-08T00:00:00.000000Z | 2025-10-13T03:08:47.040000Z | 0.00 | PASS | `SVC-deda6d6189fe29` |
| 1 | NLRTM → GBBPT | 2025-10-08T00:00:00.000000Z | 2025-10-10T06:28:56.640000Z | 0.00 | PASS | `SVC-ef695c2f893320` |
| 1 | NLRTM → GBBPT | 2025-10-08T00:00:00.000000Z | 2025-10-10T06:28:56.640000Z | 0.00 | PASS | `SVC-ef695c2f893320` |
| 2 | NLRTM → GBBPT | 2025-10-15T00:00:00.000000Z | 2025-10-17T06:28:56.640000Z | 0.00 | PASS | `SVC-ef695c2f893320` |
| 3 | NLRTM → GBBPT | 2025-10-22T00:00:00.000000Z | 2025-10-24T06:28:56.640000Z | 0.00 | PASS | `SVC-ef695c2f893320` |



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
