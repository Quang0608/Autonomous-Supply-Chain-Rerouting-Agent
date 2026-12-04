# Optional SC-005 replacement proposal

This separate candidate would place the deadline contrast inside the frozen first-three-departure scope. The recommendation is to preserve the existing event. Any replacement requires explicit human approval.

- Shipment `SHIP-000475` and service `SVC-f8a52a68d2dcd5` (INDMQ → SGSIN).
- Proposed `SERVICE_SUSPENSION` with `DEPARTURE_WINDOW` semantics in [`2025-10-15T00:00:00.000000Z`, `2025-10-29T00:00:00.000000Z`).
- Original ETA `2025-10-28T20:55:49.440000Z`, hard deadline `2025-11-05T00:00:00.000000Z`. The cohort scan finds 2 affected shipments.
- Mode A exhausts 500 expansions with zero on-time candidates. Mode B exhausts 500 expansions with 498 candidates. The earliest misses the deadline by 164.93 hours.
- Earliest Mode B timed itinerary. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-10-29T00:00:00.000000Z → 2025-11-02T13:41:39.840000Z ($373.40) / SVC-ede3a04e1ad245 SGSIN → KRPUS, 2025-11-05T00:00:00.000000Z → 2025-11-11T20:55:49.440000Z ($452.94). Total $826.34, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
