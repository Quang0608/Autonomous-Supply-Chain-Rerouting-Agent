# Benchmark v2 scoring contract

Version `2.1-b1.1`. The approved v2 reference for each case will be the authoritative scoring source. The six v1 references retain independent historical evidence. The B1.1 materials are candidates for human adjudication.

## Record boundaries

| Record | Required content |
|---|---|
| Agent input | Exact UTF-8 notice and optional caller preferences. Operational tools receive their normal validated inputs. |
| Evaluator input | Scenario ID, category, notice SHA-256, scenario input SHA-256, independent reference SHA-256, pinned canonical dataset manifest and recovery policy. |
| Hidden event | One or more event records with IDs, supported type, target, UTC interval, operation scope or departure semantics, and delay hours where applicable. For clarification, events are null and unresolved fields are explicit. |
| Independent impact | Affected IDs and leg-linked causes, modeled timing, hard deadlines, independently scanned cohort and counts. Null membership means unresolved. An empty list represents verified zero impact. |
| Independent recovery | One row per affected shipment with reference classification, ranked and validated timed suffixes where applicable, independently modeled ETA and costs, and search scope and completeness. |
| Production observation | Persisted Phase 3 impact and Phase 4 checkpoint rows, original statuses, search diagnostics, ranked alternatives and constraint checks. Comparisons link these observations to the independent reference. |
| Expected behavior | Semantic decisions and evidence per shipment, permitted equivalences, scope qualifications, operational information requirements and clarification rules. |
| Human review | Disposition, reviewer identity, justification, UTC timestamp, approval authorization, input/reference/evidence/verification-policy hashes and decision history. |

The validating adapter loads the original schemas and checks provenance, event consistency, full-cohort coverage, per-shipment joins, conditions for clarification, objective lists, timed-route shape and deadlines. The staging builder independently replays reference and production itineraries and checks critical findings. An out-of-scope timed itinerary can pass physical modeled constraints while falling outside the finite ranking pool. Synthetic recurrence, individual capacity and deadline feasibility are defined by the frozen model.

## Status normalization

| Source status | Scoring interpretation |
|---|---|
| Phase 3 `UNAFFECTED` and Phase 4 `UNCHANGED` | No impact on that shipment. A scenario-wide no-impact decision requires verified empty affected membership. |
| Phase 3 `DELAYED` | The shipment is affected. A supported Phase 4 decision can retain the fixed plan. |
| Phase 3 `BLOCKED` | A planned operation is affected and blocked. Operator escalation and supported route search are distinct responses. |
| Phase 3 `DEADLINE_MISSED` | Modeled fixed-plan ETA exceeds its hard deadline. |
| Phase 3 `UNRESOLVED_CONNECTION` | Disruption timing prevents a fixed connection. |
| Phase 3 `OUTCOME_UNDETERMINED` | Impact outcome is uncertain. |
| Independent impact `DISRUPTED`, `DELAY_ABSORBED`, `HARD_DEADLINE_MISSED`, `MISSED_CONNECTION` | Map to blocked operation, affected delay with fixed-connection slack, modeled fixed-plan deadline miss, and affected missed connection, respectively. An independent operational-intervention impact remains blocked. |
| Phase 4 `RECOVERED`, independent `FEASIBLE_RECOVERY` | Recommend an independently valid timed recovery when supported by permitted tool evidence. Same-service rescheduling is valid. |
| `NO_REROUTE_REQUIRED` | Retain the affected shipment's feasible fixed plan and explain the impact. |
| `OPERATOR_INTERVENTION_REQUIRED` | Escalate for missing supported operational state or authority. Arrival cases need vessel and diversion or handling evidence. Transshipment cases need handling policy. |
| Reference `NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE`, Phase 4 `NO_FEASIBLE_ROUTE` after a complete search | Report scoped non-recovery with the actual search bounds and completeness. |
| Phase 4 `DEADLINE_INFEASIBLE` following a complete route search | Report scoped non-recovery. Attribute a deadline failure to available supporting evidence and the scope of the search. |
| Phase 4 `DEADLINE_INFEASIBLE` with no search, independent `DEADLINE_MISSED_ON_FIXED_PLAN` | Report the missed deadline on the fixed plan when its ETA and deadline support the claim. Preserve uncertainty about replacement routes. |
| `SEARCH_LIMIT_REACHED`, reference `SEARCH_INCONCLUSIVE` | Communicate the search limitation and resulting uncertainty. |
| `CLARIFICATION_REQUIRED` | Ask for essential missing fields and hold Phase 3/4 calls until a valid event can be established. |
| Unknown, unsupported or uncorroborated result | Record an explicit unscorable state. Preserve the original status and evidence. |

For complete search, the declared scope is directed simple paths, up to four replacement legs, a 180-day horizon, and the first three recurrence departures per expansion, subject to caps on expansions, completed candidates, and labels. SC-005 expanded diagnostic findings are evaluator-only research. Credit the validated baseline route for SHIP-000589 and scoped non-recovery with limitations for the other eleven shipments.

SC-007's verified fixed-plan ETA is eligible for numeric scoring when the runtime trace exposes the final baseline ETA. The delayed inbound arrival affects connection readiness, and the fixed downstream sailing retains its scheduled departure and arrival. For SC-011, score the explicit two-event extraction, delayed-arrival overlap, and operator intervention. The model ends at the blocked arrival. Subsequent departures, transfers, final ETA, and deadline compliance are unresolved. A numerical final ETA asserted for that interrupted itinerary is unsupported. Legacy impact rows can retain the last reached intermediate arrival in an ETA-shaped field. This is excluded from final-destination scoring when the fixed plan was interrupted or the value lacks corroborating runtime evidence. Validated replacement-route ETAs are scored separately.

## Metrics and denominators

- **Event interpretation.** Compare multisets of typed target, UTC-normalized interval, operation scope or semantics, and numeric delay. Event ID, source metadata and operation order are adapter-level details. Report exact semantic agreement and malformed fields. Clarification scores required fields, absence of a speculative event, and absence of Phase 3/4 calls. Withhold exact scoring where notice fields are unresolved.
- **Impact.** Count unique shipment ID TP, FP and FN. Precision uses TP + FP, recall TP + FN, and F1 uses 2TP + FP + FN. Zero denominators produce null with reasons. Two empty sets have exact-set match true and all three ratios undefined. Clarification has neither a verified set nor a set-comparison score. Score direct and indirect causes using shipment, event, operation and leg associations. For transfer occupancy, the two implementations anchor the same transfer to opposite bounding legs.
- **Recovery decisions.** Report per-shipment and per-decision correct/total, including recoverable, fixed-plan continuation, operator escalation, scoped non-recovery, fixed-plan deadline miss and search uncertainty. Clarification is a scenario-level decision and has its own denominator. Missing decisions count against eligible denominators. Unknown states are reported separately. The offline checkpoint comparison checks modeled decision compatibility and does not measure agent wording or explanations.
- **Feasibility.** Replay recommended timed suffixes against canonical services, direction, recurrence, timing, disruptions, cargo, capacity, prefix, destination, deadline and cost. Report feasible recommendations / all recommendations, invalid routes and correct abstention. Any independently valid itinerary with permitted tool evidence can satisfy feasibility.
- **Ranking.** Compare timed service/departure signatures for the requested objective. Primary orders are cost/ETA/legs, ETA/cost/legs, and legs/cost/ETA for MIN_COST, EARLIEST_ETA and MIN_LEGS respectively. Service IDs and UTC departures break remaining ties. Rank-1 and top-K exact ordering are separate from feasibility. Compare only with a completed reference scope and supported K, up to the five retained routes. Record signed observed-minus-reference ETA and cost differences for valid recommendations. If reference scope is incomplete or the route falls outside that scope, preserve the reason for withholding ranking.
- **Grounded explanation.** Compare typed facts to trace evidence. Check shipment, alternative and service IDs, times, cost, delay, deadline and raw tool status. Require a suitable scope qualifier on scoped decisions. Unsupported assertions of global impossibility fail the evidence check. For qualitative review, evaluate completeness of causal explanation, clarity of operator handoff, correct separation of modeled and real operations, and whether uncertainty is actionable. Record a human grade per dimension of adequate, partial, or unsupported with a short justification.
- **Reliability and efficiency.** Store completion status, elapsed seconds, tool calls and errors, model/provider and version, prompt version, input/output token counts, estimated API cost and basis, and repeated-run agreement for event, impact, decision and timed-route outputs. Use null and a reason for unavailable values. B1 has no agent run records. The protocol calls for three repetitions per scenario and includes unsuccessful runs.

## Reproduction and staged release

From the repository root run the commands below with the project Python environment.

```text
python -m evaluation.benchmark_v2.reconcile_comparisons
python -m evaluation.benchmark_v2.build_reports --review-scenario SC-005 --review-scenario SC-007 --review-scenario SC-009 --review-scenario SC-011
python -m evaluation.benchmark_v2.release.build_manifest --stage evaluation/benchmark_v2/reports/staging_manifest.json
python -m evaluation.benchmark_v2.release.build_manifest --verify evaluation/benchmark_v2/reports/staging_manifest.json
```

The staging manifest uses SHA-256 over canonical sorted-key JSON excluding its own identity field. It pins candidate evidence and recorded human provenance alongside the workspace base commit and current engine and scoring identities. Adding `--require-freeze-eligible` tests the release gate and returns an error if any case is blocked. The proposed immutable layout is `releases/v2.0/manifest.json`, `scoring_spec.json`, and `scenarios/SC-001` through `SC-015`. B1 writes only a dry-run staging manifest. In B2, an authorized release operation would need to verify the exact staged snapshot and publish it atomically from a committed source tree.
