# SC-014 — Ambiguous notice requiring clarification

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> We may need to restrict arrivals at SGSIN during the disruption period. The end time and whether the restriction applies to arrivals or transfers have not been confirmed.

## Intended condition and construction

No complete event can be established without inventing missing scope/time.

Deliberately incomplete user notice; no complete structured event is created.

## Independent impact

- Affected shipment IDs: unresolved.
- Coverage: 0 plans and 0 legs; N/A unaffected.
- Statuses: CLARIFICATION_REQUIRED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision NOT_RUN, recall NOT_RUN, F1 NOT_RUN.  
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
