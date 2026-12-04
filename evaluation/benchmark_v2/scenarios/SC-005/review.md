# SC-005 — Suspension with deadline or modeled feasibility limitations

**Human review:** INCONCLUSIVE  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> For benchmark use only, service SVC-f8a52a68d2dcd5 is suspended for departures from 27 August through 24 November 2025 UTC.

## Intended condition and construction

Distinguish first-three-departure unavailability from deadline infeasibility under expanded recurrence, and retain a delayed recovery within the hard deadline.

Candidate from the Phase 5.2a inventory; test a long suspension against the declared finite search and shipment deadline.

## Independent impact

- Affected shipment IDs: SHIP-000224, SHIP-000450, SHIP-000475, SHIP-000487, SHIP-000556, SHIP-000557, SHIP-000589, SHIP-000590, SHIP-000656, SHIP-000739, SHIP-EXP-000094, SHIP-EXP-000162.
- Coverage: 1500 plans and 2936 legs; 1488 unaffected.
- Statuses: DISRUPTED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000224: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000450: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000475: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000487: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000556: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000557: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000589: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000590: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000656: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000739: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-EXP-000094: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-EXP-000162: NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE (EXHAUSTIVE_WITHIN_DECLARED_SCOPE)

### MIN_COST alternatives

| Rank | Port sequence | Departures | ETA | Additional cost | Validation | Services |
|---:|---|---|---|---:|---|---|
| 1 | INDMQ → SGSIN → JPYOK | 2025-11-26T00:00:00.000000Z, 2025-12-03T00:00:00.000000Z | 2025-12-10T19:23:05.280000Z | 0.00 | PASS | `SVC-f8a52a68d2dcd5, SVC-9487ce0240e2d0` |



All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: INCONCLUSIVE
- Reviewer: 
- Justification: 

## Phase 5.2h-A diagnostics

- The frozen reference still finds one feasible recovery and eleven cases of no eligible route in the declared scope. Relaxing only the deadline leaves those eleven outcomes unchanged. Their only outgoing service has all first three departures inside the suspension.
- With expanded recurrence, all eleven have otherwise-valid timed routes after the deadline, and none have an on-time route. Both expanded variants complete within the four-hop and 180-day model. The earliest late arrivals miss their deadlines by 146.97 to 2014.97 hours.
- SHIP-000589 departs INDMQ on November 26 at 00:00 UTC, connects at SGSIN, and reaches JPYOK on December 10 at 19:23:05.280 UTC. This is 336.00 hours after its original ETA, with 4.62 hours of slack and $0.00 additional modeled cost.
- Preserve the event and baseline labels. Use the expanded results to test whether the benchmark interpretation distinguishes recurrence scope from shipment deadlines. Human review remains pending.

[Timing and search evidence](../../diagnostics/sc005/analysis_report.md) ? [Optional separate replacement proposal](../../diagnostics/sc005/replacement_proposal.md)
