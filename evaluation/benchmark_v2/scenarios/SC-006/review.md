# SC-006 — Suspension outside planned departure times

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> For benchmark use only, service SVC-1097dba52f83f4 is suspended for departures during 20 February 2025 UTC.

## Intended condition and construction

No planned departure on the target service falls in the half-open event window.

Inventory candidate between observed 12 February and 12 March 2025 departures; full cohort scan verifies the final interval.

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
