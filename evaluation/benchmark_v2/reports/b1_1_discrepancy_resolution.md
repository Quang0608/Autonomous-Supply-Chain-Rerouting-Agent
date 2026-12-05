# Phase 5.2h-B1.1 discrepancy resolution

The four cases are technically ready for adjudication. SC-005 retains its recorded `INCONCLUSIVE` disposition until a reviewer acts. The other 14 cases retain `PENDING_REVIEW`.

| Scenario | Root cause | Changes | Evidence | Remaining issue | Review readiness |
|---|---|---|---|---|---|
| SC-005 | The original `INCONCLUSIVE` disposition predates the technical distinction between baseline and expanded recurrence. | Added a proposed approval rationale for the baseline and marked the expanded evidence evaluator-only in the staging manifest. | [Frozen baseline and expanded analysis](../diagnostics/sc005/analysis_report.md) | Explicit human disposition. | Ready |
| SC-007 | The v2 impact derivation carried an inbound delay across a connection whose departure stayed fixed. | Reconstructed the fixed timetable and restored evidence-qualified destination ETA scoring. | [Canonical trace](../scenarios/SC-007/reference.json) and [historical reconciliation](historical_reconciliation.md) | Routine human review. | Ready |
| SC-009 | The notice specified a single departure and omitted the end of the executable one-hour window. | Made both bounds and the departure scope explicit. The event and independent reference reproduce byte for byte. | [Notice](../scenarios/SC-009/notice.txt) and [reference](../scenarios/SC-009/reference.json) | Routine human review of all eight decisions. | Ready |
| SC-011 | The notice omitted both precise windows. The independent derivation credited a downstream connection after a blocked arrival. | Published the two windows and ended the fixed-plan trace at the blocked arrival. Preserved operator intervention. | [Notice](../scenarios/SC-011/notice.txt), [canonical trace](../scenarios/SC-011/reference.json), and [production comparison](../scenarios/SC-011/comparison.json) | Routine human review. | Ready |

The [machine-readable change ledger](b1_1_discrepancy_resolution.json) records the B1 baseline hashes, notice text, revised hashes, and scoring impact. All structured events, Phase 3/4 source, production checkpoints, canonical data, recovery policy, historical v1 records, and SC-005 diagnostic evidence retained their original bytes.

## SC-007 fixed timetable

The frozen `SHIP-000001` plan and delivery deadline are independent of both benchmark references. The canonical dates below are UTC. A fixed downstream sailing uses its own scheduled departure and duration.

| Leg | Fixed departure | Original arrival | Modeled arrival | Readiness and slack for next sailing |
|---|---|---|---|---|
| VNSGN → SGSIN | Sep 24 00:00:00 | Sep 26 11:15:47.520 | Sep 26 11:15:47.520 | Add 12 hours. Ready Sep 26 23:15:47.520. Slack 4 days 00:44:12.480. |
| SGSIN → NLRTM | Oct 1 00:00:00 | Oct 21 09:42:54.720 | Oct 21 10:42:54.720 | Add 12 hours. Ready Oct 21 22:42:54.720. Slack 01:17:05.280. |
| NLRTM → DKAAR | Oct 22 00:00:00 | Oct 24 08:45:44.640 | Oct 24 08:45:44.640 | Final destination. Deadline Nov 1 00:00:00. Slack 7 days 15:14:15.360. |

The direct delay applied only on L2. L3 remained reachable with 4,625.28 seconds of slack, so its arrival remained `2025-10-24T08:45:44.640000Z`. The former v2 ETA of `2025-10-24T09:45:44.640000Z` came from adding the L2 delay to L3's scheduled arrival. The discrepancy is exactly one hour. Unmodified Phase 3 reproduced the corrected ETA, and persisted Phase 4 reports `NO_REROUTE_REQUIRED`.

## SC-009 notice and cohort

The previous notice said departures “at 2025-10-29T00:00:00Z” incur a 192-hour delay. The revised notice states that departures of `SVC-5c819508b9dd64` scheduled from `2025-10-29T00:00:00Z` up to, but excluding, `2025-10-29T01:00:00Z` incur a 192-hour voyage delay. All eight canonical matching legs depart exactly at the start. Full-cohort verification reproduced two feasible recoveries, three scoped non-recoveries, two fixed-plan continuations, and one fixed-plan deadline miss.

## SC-011 modeled boundary

The service event covers `SVC-2ea64b2fee3ba2` departures from `2025-09-24T00:00:00Z` up to `01:00:00Z`, exclusive. The separate SGSIN arrival-only closure covers `2025-09-27T10:45:47Z` up to `11:45:47Z`, exclusive. L1 departs at the start of the service window. Its planned arrival of September 26 at 11:15:47.520 precedes the closure. Adding the 24-hour voyage delay gives a modeled pre-handling arrival of September 27 at 11:15:47.520, inside the closure.

The delay and the arrival overlap are established for L1. L2 and L3 remain scheduled entries in the original plan, with execution, transfers, destination ETA, and deadline compliance unresolved. Vessel position and execution state, carrier diversion authority, and arrival holding or berthing procedures are required for further operational conclusions. Unmodified Phase 3 returned `BLOCKED` and a null baseline ETA. The three saved Phase 4 objectives return `OPERATOR_INTERVENTION_REQUIRED` with no route search. The scorer covers event extraction, both direct causes, and escalation for the affected shipment. Timing and route metrics after the blocked arrival are unevaluated.

## Cross-scenario notice audit

The notice audit uses the standard tool interval `[start, end)`. For date-only UTC intervals, explicit covered calendar days determine the midnight boundaries. “Through” in SC-001 supplies the end timestamp under this common interval rule.

| Scenario | Agent-facing evidence |
|---|---|
| SC-001 | SGSIN departure restriction with date and both UTC times. |
| SC-002 | SGSIN, arrival only, dated one-hour UTC interval. Vessel state and procedures remain operational unknowns. |
| SC-003 | SGSIN transshipment closure with two UTC timestamps. |
| SC-004 | Named service, departures, and explicitly excluded end. |
| SC-005 | Named service and inclusive UTC calendar dates define a half-open interval ending at midnight after Nov 24. |
| SC-006 | Named service and one covered UTC calendar day. |
| SC-007 | Named service, dated departure interval, and one-hour delay. |
| SC-008 | Named service, dated departure interval, and three-hour journey delay. |
| SC-009 | Named service, both UTC departure bounds, and 192-hour voyage delay. |
| SC-010 | SGSIN departure closure and named service suspension share the stated window. |
| SC-011 | Named service and delay window, 24-hour voyage delay, and separate SGSIN arrival-only window. |
| SC-012 | ARBUE with both UTC boundaries and all three operation types. |
| SC-013 | Named service, a one-hour duration, and the UTC instant immediately following the interval. |
| SC-014 | Intentional clarification. Start, end, and confirmed operation scope are unresolved. |
| SC-015 | SGSIN transshipment closure with two UTC timestamps. |

The review found a legacy display issue outside the two timing corrections. Some interrupted B1 impact rows, including missed connections in SC-008 and SC-009, retain the last reached intermediate time in a final-ETA-shaped field. Those values remain in the candidate artifacts and are excluded from destination ETA scoring. Phase 3 supplies null baseline ETA for the interrupted fixed plans. Shipment recovery decisions and separately validated replacement itineraries remain scorable.
