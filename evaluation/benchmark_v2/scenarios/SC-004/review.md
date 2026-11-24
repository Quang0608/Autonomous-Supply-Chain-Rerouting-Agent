# SC-004 — Service suspension with alternative recovery

**Human review:** PENDING_REVIEW  
**Dataset manifest:** `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`  
**Recovery policy:** `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`  
**Notice:**

> SIMULATED MARITIME SERVICE ADVISORY - NOT AN AUTHENTIC SERVICE ADVISORY
> 
> For benchmark exercise use only: service SVC-e3ab1786547e47 is suspended for departures scheduled from 00:00 UTC on 22 January 2025 up to, but not including, 01:00 UTC on 5 February 2025. This temporary simulated suspension applies only to departures of the named service within that window.

## Intended condition and construction

Suspension blocks planned departures; independently enumerate timed alternatives.

Preserved historical scenario input; original evidence hashes are recorded separately.

## Independent impact

- Affected shipment IDs: SHIP-000005, SHIP-000320, SHIP-000417, SHIP-000637, SHIP-000930.
- Coverage: 1500 plans and 2936 legs; 1495 unaffected.
- Statuses: DISRUPTED.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision 1.0, recall 1.0, F1 1.0.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

SHIP-000005: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000320: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000417: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000637: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE); SHIP-000930: FEASIBLE_RECOVERY (EXHAUSTIVE_WITHIN_DECLARED_SCOPE)

### MIN_COST alternatives

| Rank | Port sequence | Departures | ETA | Additional cost | Validation | Services |
|---:|---|---|---|---:|---|---|
| 1 | NLRTM → KRPUS → CNSGH | 2025-01-22T00:00:00.000000Z, 2025-02-19T00:00:00.000000Z | 2025-02-21T02:03:33.120000Z | 125.84 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |
| 2 | NLRTM → KRPUS → CNSGH | 2025-01-22T00:00:00.000000Z, 2025-02-26T00:00:00.000000Z | 2025-02-28T02:03:33.120000Z | 125.84 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |
| 3 | NLRTM → KRPUS → CNSGH | 2025-01-29T00:00:00.000000Z, 2025-02-26T00:00:00.000000Z | 2025-02-28T02:03:33.120000Z | 125.84 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |
| 4 | NLRTM → KRPUS → CNSGH | 2025-01-22T00:00:00.000000Z, 2025-03-05T00:00:00.000000Z | 2025-03-07T02:03:33.120000Z | 125.84 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |
| 5 | NLRTM → KRPUS → CNSGH | 2025-01-29T00:00:00.000000Z, 2025-03-05T00:00:00.000000Z | 2025-03-07T02:03:33.120000Z | 125.84 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |
| 1 | NLRTM → KRPUS → JPYOK | 2025-01-22T00:00:00.000000Z, 2025-02-19T00:00:00.000000Z | 2025-02-21T12:32:24.000000Z | 39.64 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 2 | NLRTM → FRLEH → SGSIN → JPYOK | 2025-01-22T00:00:00.000000Z, 2025-01-29T00:00:00.000000Z, 2025-02-19T00:00:00.000000Z | 2025-02-26T19:23:05.280000Z | 507.68 | PASS | `SVC-84df03a882c74b, SVC-1545ad8a7d31c5, SVC-9487ce0240e2d0` |
| 1 | NLRTM → KRPUS → JPYOK | 2025-01-29T00:00:00.000000Z, 2025-02-26T00:00:00.000000Z | 2025-02-28T12:32:24.000000Z | 79.28 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 2 | NLRTM → FRLEH → SGSIN → JPYOK | 2025-01-29T00:00:00.000000Z, 2025-02-05T00:00:00.000000Z, 2025-02-26T00:00:00.000000Z | 2025-03-05T19:23:05.280000Z | 1015.36 | PASS | `SVC-84df03a882c74b, SVC-1545ad8a7d31c5, SVC-9487ce0240e2d0` |
| 1 | NLRTM → KRPUS → JPYOK | 2025-01-22T00:00:00.000000Z, 2025-02-19T00:00:00.000000Z | 2025-02-21T12:32:24.000000Z | 79.28 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 2 | NLRTM → KRPUS → JPYOK | 2025-01-22T00:00:00.000000Z, 2025-02-26T00:00:00.000000Z | 2025-02-28T12:32:24.000000Z | 79.28 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 3 | NLRTM → KRPUS → JPYOK | 2025-01-29T00:00:00.000000Z, 2025-02-26T00:00:00.000000Z | 2025-02-28T12:32:24.000000Z | 79.28 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 4 | NLRTM → KRPUS → JPYOK | 2025-01-22T00:00:00.000000Z, 2025-03-05T00:00:00.000000Z | 2025-03-07T12:32:24.000000Z | 79.28 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 5 | NLRTM → KRPUS → JPYOK | 2025-01-29T00:00:00.000000Z, 2025-03-05T00:00:00.000000Z | 2025-03-07T12:32:24.000000Z | 79.28 | PASS | `SVC-d132cd5e4d7b5a, SVC-d6b84373237ec5` |
| 1 | NLRTM → SGSIN → CNSGH | 2025-02-12T00:00:00.000000Z, 2025-03-05T00:00:00.000000Z | 2025-03-11T02:58:24.960000Z | 0.00 | PASS | `SVC-e3ab1786547e47, SVC-c88aa6c1b50312` |
| 2 | NLRTM → SGSIN → CNSGH | 2025-02-12T00:00:00.000000Z, 2025-03-12T00:00:00.000000Z | 2025-03-18T02:58:24.960000Z | 0.00 | PASS | `SVC-e3ab1786547e47, SVC-c88aa6c1b50312` |
| 3 | NLRTM → SGSIN → CNSGH | 2025-02-19T00:00:00.000000Z, 2025-03-12T00:00:00.000000Z | 2025-03-18T02:58:24.960000Z | 0.00 | PASS | `SVC-e3ab1786547e47, SVC-c88aa6c1b50312` |
| 4 | NLRTM → KRPUS → CNSGH | 2025-02-05T00:00:00.000000Z, 2025-03-05T00:00:00.000000Z | 2025-03-07T02:03:33.120000Z | 251.68 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |
| 5 | NLRTM → KRPUS → CNSGH | 2025-02-05T00:00:00.000000Z, 2025-03-12T00:00:00.000000Z | 2025-03-14T02:03:33.120000Z | 251.68 | PASS | `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` |


## SC-004 historical mismatch investigation

The preserved Phase 5 reference selected a route for `SHIP-000005` with ETA `2025-03-11T02:58:24.96Z` and total modeled cost `$4490.26`. The prior Phase 4 output used services `SVC-2154f66a466da4, SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0` and ETA `2025-02-21T02:03:33.12Z`. The preserved comparison says all observed routes passed the independent feasibility checks; therefore the mismatch was not evidence that the Phase 4 route was invalid. It was a difference in selected feasible alternatives and cost/ETA.

The new independent timed-itinerary enumeration completed its declared finite search for all five affected shipments. For `SHIP-000005`, its `MIN_COST` rank 1 uses `SVC-d132cd5e4d7b5a, SVC-eec16d7fc4cfb0`, ETA `2025-02-21T02:03:33.120000Z`, and additional cost `$125.84`. This agrees with the lower cost/earlier Phase 4 alternative in the preserved comparison. The historical DFS established feasibility for its selected route but did not establish the cheaper route was absent; the prior mismatch is therefore consistent with insufficient reference enumeration, not a Phase 4 ranking error. All routes remain modeled candidates pending human review.


All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: PENDING_REVIEW
- Reviewer: 
- Justification: 
