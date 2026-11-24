# SC-002 — Arrival closure requiring operator intervention

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> SIMULATED MARITIME OPERATIONS NOTICE — NOT AN AUTHENTIC PORT ADVISORY
> 
> For the simulated schedule on 26 September 2025, Port of Singapore (SGSIN)
> will apply an arrival-only restriction from 11:00 UTC until 12:00 UTC.
> Vessel arrivals during this one-hour interval are restricted. This notice
> does not state a vessel's position, authorize diversion, or specify a
> waiting or cargo-handling procedure.

## Intended condition and construction

Complete arrival closure overlaps a planned arrival; actual position/diversion remain unsupported.

Preserved historical scenario input; original evidence hashes are recorded separately.

## Independent impact

- Affected shipment IDs: SHIP-000001.
- Coverage: 1500 plans and 2936 legs; 1499 unaffected.
- Statuses: OPERATOR_INTERVENTION_REQUIRED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000001: OPERATOR_INTERVENTION_REQUIRED (not searched)

### MIN_COST alternatives

N/A — no feasible ranked route established or ranking not applicable.



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
