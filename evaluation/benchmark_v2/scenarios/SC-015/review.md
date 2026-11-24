# SC-015 — Transshipment case requiring evidence-based operator intervention

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> For benchmark use only, port SGSIN will be closed to transshipment handling from 2025-12-23T16:10:27Z to 2025-12-23T22:10:27Z UTC.

## Intended condition and construction

Evidence of transfer overlap requires intervention due to unsupported handling policy.

SHIP-EXP-000087 L1→L2 is the separate canonical transfer anchor; an evidence-based intervention decision follows from unsupported handling policy.

## Independent impact

- Affected shipment IDs: SHIP-000456, SHIP-EXP-000005, SHIP-EXP-000087, SHIP-EXP-000270.
- Coverage: 1500 plans and 2936 legs; 1496 unaffected.
- Statuses: OPERATOR_INTERVENTION_REQUIRED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000456: OPERATOR_INTERVENTION_REQUIRED (not searched); SHIP-EXP-000005: OPERATOR_INTERVENTION_REQUIRED (not searched); SHIP-EXP-000087: OPERATOR_INTERVENTION_REQUIRED (not searched); SHIP-EXP-000270: OPERATOR_INTERVENTION_REQUIRED (not searched)

### MIN_COST alternatives

N/A — no feasible ranked route established or ranking not applicable.



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
