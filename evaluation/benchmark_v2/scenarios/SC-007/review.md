# SC-007 — Service delay absorbed without reroute

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> SIMULATED MARITIME OPERATIONS NOTICE — NOT AN AUTHENTIC CARRIER ADVISORY
> 
> For the simulated schedule, service SVC-35a7482f2af1d0 departing on
> 1 October 2025 at 00:00 UTC is expected to arrive one hour later than its
> scheduled arrival. The one-hour delay applies to departures of this service
> from 00:00 UTC through, but not including, 01:00 UTC on 1 October 2025.

## Intended condition and construction

Positive delay fits the fixed downstream connection slack.

Preserved historical scenario input; original evidence hashes are recorded separately.

## Independent impact

- Affected shipment IDs: SHIP-000001.
- Coverage: 1500 plans and 2936 legs; 1499 unaffected.
- Statuses: DELAY_ABSORBED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000001: NO_REROUTE_REQUIRED (not searched)

### MIN_COST alternatives

N/A — no feasible ranked route established or ranking not applicable.



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
