# SC-013 — Half-open interval boundary no-impact case

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> For benchmark use only, service SVC-2ea64b2fee3ba2 is suspended for departures during the hour before 00:00 UTC on 29 January 2025.

## Intended condition and construction

Departure exactly at end_time is excluded; no other target departure is in-window.

Boundary candidate from inventory; generator checks every planned departure on the service for exact exclusion and no in-window departure.

## Independent impact

- Affected shipment IDs: none.
- Coverage: 1500 plans and 2936 legs; 1500 unaffected.
- Statuses: NO_IMPACT.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

Not applicable.

### MIN_COST alternatives

N/A — no feasible ranked route established or ranking not applicable.



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
