# Historical ground-truth reconciliation

The six preserved v1 references establish feasibility and impact evidence under their recorded scope. Human-approved v2 will supply the scoring reference.

## SC-001

- Independently rescheduled the supplied original suffix. v2 enumerates and ranks timed alternatives.
- Event, membership and missing-information equivalence. {'structured_event': True, 'affected_membership': True, 'missing_information': True}.
- v1 SHA-256 `daacf7d5ceb71001eb2add04d869c70abd0e204b59269a7d2d82f0c21d160ca7` · v2 SHA-256 `ecee2b4f4157701d825822d09e4a75d8cc4c6ce70842c8841dbfe72af86d63e1`.
- [Historical reference](../../../evaluation/ground_truth/SC-001.json) · [Historical comparison](../../../evaluation/comparisons/SC-001.json) · [v2 review](../scenarios/SC-001/review.md)

## SC-002

- Scanned target arrivals and checked modeled recovery policy. v2 scans every plan and retains the unsupported arrival outcome.
- Event, membership and missing-information equivalence. {'structured_event': True, 'affected_membership': True, 'missing_information': True}.
- v1 SHA-256 `e8268dbc2cfd92b1f22246c2877a703766fe99e177e47d4a8ddee38560472d61` · v2 SHA-256 `dc50dd2c4bca5df83a32213e69fae15fc766d051ca68ca98661e5347e1f2e4fc`.
- [Historical reference](../../../evaluation/ground_truth/SC-002.json) · [Historical comparison](../../../evaluation/comparisons/SC-002.json) · [v2 review](../scenarios/SC-002/review.md)

## SC-004

- Bounded DFS selected a first feasible path and separately checked the NLRTM–KRPUS–CNSGH alternative. v2 completes the finite timed search and ranks retained alternatives.
- Event, membership and missing-information equivalence. {'structured_event': True, 'affected_membership': True, 'missing_information': True}.
- v1 SHA-256 `1558838119ae149d6d571e7c6acae45180e71993f6099ba739e76804f8300310` · v2 SHA-256 `0aaf66dbbad13f84a9ae062b68d50cef5dd5699f03dcc2eb7f051be940162348`.
- v1 and v2 both preserve feasible routes. For SHIP-000005 the older selected suffix differs in ETA and cost from the independently ranked v2 route. Historical production independently passed, and its suffix matches v2 rank 1 under all three objectives.
- [Historical reference](../../../evaluation/ground_truth/SC-004.json) · [Historical comparison](../../../evaluation/comparisons/SC-004.json) · [v2 review](../scenarios/SC-004/review.md)

## SC-007

- Reconstructed fixed departures from canonical legs. The one-hour inbound delay leaves 4,625.28 seconds of transfer slack. The corrected v2 final ETA matches v1 at 2025-10-24T08:45:44.640000Z.
- Event, membership and missing-information equivalence. {'structured_event': True, 'affected_membership': True, 'missing_information': True}.
- v1 SHA-256 `c63a90ca7d370adf9b19e994d422f21f930e6cd413c840fd0d50a5a01a704a1a` · v2 SHA-256 `a4573b55d9925753e4bdf389243669df28749efbfc0fe015c0bd9b19cb66d2be`.
- The prior v2 timeline carried the inbound delay onto the unchanged downstream departure. B1.1 applies delay on the directly affected leg and recomputes the downstream connection against its fixed departure.
- [Historical reference](../../../evaluation/ground_truth/SC-007.json) · [Historical comparison](../../../evaluation/comparisons/SC-007.json) · [v2 review](../scenarios/SC-007/review.md)

## SC-008

- Independently rescheduled the original suffix after a missed connection. v2 enumerates and ranks timed alternatives.
- Event, membership and missing-information equivalence. {'structured_event': True, 'affected_membership': True, 'missing_information': True}.
- v1 SHA-256 `448ea89b129098bb2f21de79636c6f7005d45b35067ac89015e3dcbd829dcf79` · v2 SHA-256 `45cd6e91ef75b2480ded20a55a58ff4b5c504bf12bf5c7ae111263a45e7fb87d`.
- [Historical reference](../../../evaluation/ground_truth/SC-008.json) · [Historical comparison](../../../evaluation/comparisons/SC-008.json) · [v2 review](../scenarios/SC-008/review.md)

## SC-012

- Enumerated target-port operations against the interval. v2 scans every plan and leg against all three operations.
- Event, membership and missing-information equivalence. {'structured_event': True, 'affected_membership': True, 'missing_information': True}.
- v1 SHA-256 `6f442e4dae7ecd194f6616b73f1bf4316f8bd43168e12d958236002b7f5865b6` · v2 SHA-256 `3cee752ddddd8af271d6756b08cdf53c58f47d8e0b3a3e678dde813446e81ffc`.
- [Historical reference](../../../evaluation/ground_truth/SC-012.json) · [Historical comparison](../../../evaluation/comparisons/SC-012.json) · [v2 review](../scenarios/SC-012/review.md)

