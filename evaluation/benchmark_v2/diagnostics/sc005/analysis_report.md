# SC-005 deadline and departure diagnosis

The suspension of `SVC-f8a52a68d2dcd5` on INDMQ → SGSIN covers [`2025-08-27T00:00:00Z`, `2025-11-25T00:00:00Z`). The independent scan identifies 12 shipments.

## Search scopes

- A uses the frozen policy. B removes only the hard deadline. C expands recurrence with and without the deadline.
- C examines up to 181 recurrence departures per service expansion, within the same 180-day horizon.
- C budgets 50,000 expansions, 100,000 completed candidates and 25,000 labels per port per shipment and mode.
- The C reachability bound skips branches with no compatible directed walk to the destination in the remaining hops. The independent timed search checks simple paths, cargo, individual capacity, transfer readiness and the half-open suspension.
- Model times use UTC at microsecond precision. Canonical original ETA and deadline are converted from decimal days using half-even microsecond rounding. Diagnostic hour differences use integer microseconds and Decimal, serialized to 12 decimal places and displayed to two. Deadline acceptance is inclusive.
- Every original fixed itinerary has a suspended departure and no final ETA after disruption. Revised ETA is populated for an on-time baseline recovery. Late otherwise-valid ETAs are labeled by mode.

## Timing comparison

| Shipment | Original ETA | Hard deadline | A earliest on-time | B earliest observed | C hard earliest observed | C relaxed earliest observed | Delay (h) | Slack (h) | Diagnostic classifications |
|---|---|---|---|---|---|---|---:|---:|---|
| SHIP-000224 | 2025-11-18T02:58:24.960000Z | 2025-12-03T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-09T02:58:24.960000Z | 504.00 (C_relaxed) | -146.97 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000450 | 2025-09-10T19:23:05.280000Z | 2025-09-25T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-10T19:23:05.280000Z | 2184.00 (C_relaxed) | -1843.38 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000475 | 2025-10-28T20:55:49.440000Z | 2025-11-05T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-09T20:55:49.440000Z | 1008.00 (C_relaxed) | -836.93 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000487 | 2025-09-17T19:23:05.280000Z | 2025-09-25T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-10T19:23:05.280000Z | 2016.00 (C_relaxed) | -1843.38 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000556 | 2025-09-26T06:28:56.640000Z | 2025-10-11T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-26T06:28:56.640000Z | 2184.00 (C_relaxed) | -1830.48 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000557 | 2025-10-17T11:15:47.520000Z | 2025-11-01T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-05T11:15:47.520000Z | 1176.00 (C_relaxed) | -827.26 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000589 | 2025-11-26T19:23:05.280000Z | 2025-12-11T00:00:00.000000Z | 2025-12-10T19:23:05.280000Z | 2025-12-10T19:23:05.280000Z | 2025-12-10T19:23:05.280000Z | 2025-12-10T19:23:05.280000Z | 336.00 (A) | 4.62 (A) | FEASIBLE_WITHIN_BASE_POLICY |
| SHIP-000590 | 2025-09-24T19:23:05.280000Z | 2025-10-02T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-10T19:23:05.280000Z | 1848.00 (C_relaxed) | -1675.38 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000656 | 2025-10-01T19:23:05.280000Z | 2025-10-09T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-10T19:23:05.280000Z | 1680.00 (C_relaxed) | -1507.38 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-000739 | 2025-11-11T20:55:49.440000Z | 2025-11-26T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-09T20:55:49.440000Z | 672.00 (C_relaxed) | -332.93 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-EXP-000094 | 2025-09-21T22:58:13.440000Z | 2025-09-29T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-21T22:58:13.440000Z | 2184.00 (C_relaxed) | -2014.97 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |
| SHIP-EXP-000162 | 2025-11-16T22:58:13.440000Z | 2025-12-01T00:00:00.000000Z | N/A | N/A | N/A | 2025-12-21T22:58:13.440000Z | 840.00 (C_relaxed) | -502.97 (C_relaxed) | DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE, DEPARTURE_WINDOW_BLOCKED, EXCLUDED_BY_RECURRENCE_LOOKAHEAD |

## Search completion and itinerary counts

Each cell gives retained or streamed candidate count and traversal status.

| Shipment | A | B | C hard | C relaxed |
|---|---|---|---|---|
| SHIP-000224 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 39146 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000450 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 3312 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000475 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 25100 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000487 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 4400 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000556 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 2301 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000557 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 171 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000589 | 1 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 309 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 1 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 61310 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000590 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 6200 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000656 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 8538 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-000739 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 41421 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-EXP-000094 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 765 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |
| SHIP-EXP-000162 | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 0 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE | 15161 / EXHAUSTIVE_WITHIN_DECLARED_SCOPE |

## Graph and departure evidence

Per-shipment JSON includes complete directed reachability with and without the suspended service, shortest compatible graph paths, readiness, first three recurring departures, blocking event IDs, the first available departure and observed connection feasibility.

## Earliest timed witnesses

The JSON preserves up to five timed alternatives per objective and mode, with costs, constraints and search diagnostics.

- **SHIP-000224 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($373.40) / SVC-c88aa6c1b50312 SGSIN → CNSGH, 2025-12-03T00:00:00.000000Z → 2025-12-09T02:58:24.960000Z ($427.08). Total $800.48, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000450 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($373.40) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($485.27). Total $858.67, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000475 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($373.40) / SVC-ede3a04e1ad245 SGSIN → KRPUS, 2025-12-03T00:00:00.000000Z → 2025-12-09T20:55:49.440000Z ($452.94). Total $826.34, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000487 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($746.80) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($970.54). Total $1717.34, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000556 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($373.40) / SVC-35a7482f2af1d0 SGSIN → NLRTM, 2025-12-03T00:00:00.000000Z → 2025-12-23T09:42:54.720000Z ($920.63) / SVC-ef695c2f893320 NLRTM → GBBPT, 2025-12-24T00:00:00.000000Z → 2025-12-26T06:28:56.640000Z ($293.90). Total $1587.93, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000557 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($1493.60) / SVC-37336995968ed1 SGSIN → VNSGN, 2025-12-03T00:00:00.000000Z → 2025-12-05T11:15:47.520000Z ($1203.12). Total $2696.72, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000589 / A (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($1493.60) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($1941.08). Total $3434.68, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon, hard deadline.
- **SHIP-000589 / B (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($1493.60) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($1941.08). Total $3434.68, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000589 / C_hard (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($1493.60) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($1941.08). Total $3434.68, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon, hard deadline.
- **SHIP-000589 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($1493.60) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($1941.08). Total $3434.68, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000590 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($746.80) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($970.54). Total $1717.34, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000656 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($746.80) / SVC-9487ce0240e2d0 SGSIN → JPYOK, 2025-12-03T00:00:00.000000Z → 2025-12-10T19:23:05.280000Z ($970.54). Total $1717.34, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-000739 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($1120.20) / SVC-ede3a04e1ad245 SGSIN → KRPUS, 2025-12-03T00:00:00.000000Z → 2025-12-09T20:55:49.440000Z ($1358.82). Total $2479.02, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-EXP-000094 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($373.40) / SVC-EXP-9111eb8d6264a7 SGSIN → USLAX, 2025-12-03T00:00:00.000000Z → 2025-12-21T22:58:13.440000Z ($870.60). Total $1244.00, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.
- **SHIP-EXP-000162 / C_relaxed (earliest)**. SVC-f8a52a68d2dcd5 INDMQ → SGSIN, 2025-11-26T00:00:00.000000Z → 2025-11-30T13:41:39.840000Z ($746.80) / SVC-EXP-9111eb8d6264a7 SGSIN → USLAX, 2025-12-03T00:00:00.000000Z → 2025-12-21T22:58:13.440000Z ($1741.20). Total $2488.00, additional $0.00. Checks passed for directed continuity, recurrence departure, transfer readiness, disruption windows, cargo class, individual capacity, no cycle, hop bound, horizon.

## Recommendation

Distinguish first-three-departure unavailability from deadline infeasibility under expanded recurrence, and retain a delayed recovery within the hard deadline.

Preserve the original event and baseline labels. Human approval is pending.
