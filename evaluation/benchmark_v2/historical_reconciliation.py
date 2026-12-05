"""Compare v1 independent evidence against the v2 candidates."""

from decimal import Decimal

from .artifacts import HISTORICAL, ROOT, read, sha
from .normalization import production_decision, reference_decision, operator_information
from .scoring_contract import event_key, route_signature, timestamp

METHOD = {
    "SC-001": "Independently rescheduled the supplied original suffix. v2 enumerates and ranks timed alternatives.",
    "SC-002": "Scanned target arrivals and checked modeled recovery policy. v2 scans every plan and retains the unsupported arrival outcome.",
    "SC-004": "Bounded DFS selected a first feasible path and separately checked the NLRTM–KRPUS–CNSGH alternative. v2 completes the finite timed search and ranks retained alternatives.",
    "SC-007": "Reconstructed fixed departures from canonical legs. The one-hour inbound delay leaves 4,625.28 seconds of transfer slack. The corrected v2 final ETA matches v1 at 2025-10-24T08:45:44.640000Z.",
    "SC-008": "Independently rescheduled the original suffix after a missed connection. v2 enumerates and ranks timed alternatives.",
    "SC-012": "Enumerated target-port operations against the interval. v2 scans every plan and leg against all three operations.",
}


def route_evidence(old, new, impact, prior):
    routes = []
    ranks = new.get("routes_by_objective", {})
    best = {obj: rows[0] for obj, rows in ranks.items() if rows}
    for route in old["reference_routes"]:
        current = best["MIN_COST"]
        old_eta, current_eta = timestamp(route["modeled_final_eta"]), timestamp(current["eta"])
        old_total = Decimal(route["cost_calculation"]["modeled_total_cost_usd"])
        routes.append({
            "historical_selected": {"timed_suffix": route["replacement_suffix"],
                                    "eta": old_eta.isoformat(), "total_cost_usd": str(old_total),
                                    "additional_cost_usd": route["cost_calculation"]["additional_modeled_cost_usd"],
                                    "deadline": route["deadline"], "deadline_met": route["deadline_met"],
                                    "independently_feasible": all(check["result"] == "PASS" for check in route["independent_constraint_checks"])},
            "v2_rank1_by_objective": {obj: {key: row[key] for key in ("suffix", "eta", "total_cost_usd", "additional_cost_usd", "validation")}
                                      for obj, row in best.items()},
            "v2_deadline": impact["hard_deadline"],
            "deadlines_agree": timestamp(route["deadline"]) == timestamp(impact["hard_deadline"]),
            "same_timed_suffix_as_v2_min_cost": route_signature(route) == route_signature(current),
            "v2_minus_v1_eta_seconds": (current_eta - old_eta).total_seconds(),
            "v2_minus_v1_total_cost_usd": str(Decimal(current["total_cost_usd"]) - old_total),
            "historical_route_in_retained_v2_objectives": [obj for obj, pool in ranks.items()
                                                         if any(route_signature(row) == route_signature(route) for row in pool)],
            "prior_production_route_independently_feasible": prior.get("observed_route_independently_feasible"),
            "prior_production_timed_suffix": prior.get("observed_suffix_signature"),
            "prior_production_matches_v2_rank1": {obj: tuple((leg[0], timestamp(leg[3]))
                                                           for leg in prior.get("observed_suffix_signature", ())) == route_signature(row)
                                                 for obj, row in best.items()},
        })
    return routes


def reconcile(folder, model):
    sid = model["scenario_id"]
    historical = ROOT / "evaluation/ground_truth" / f"{sid}.json"
    comparison = ROOT / "evaluation/comparisons" / f"{sid}.json"
    old, prior = read(historical), read(comparison)
    old_events = [dict(event, affected_operations=event["operations"]) if "operations" in event else event
                  for event in old["hidden_reference_event"]["events"]]
    v2_events = model["hidden_event"]["events"]
    equivalent = {
        "structured_event": sorted(map(event_key, old_events)) == sorted(map(event_key, v2_events)),
        "affected_membership": set(old["expected_impact"]["affected_shipment_ids"]) == set(model["independent_impact"]["affected_shipment_ids"]),
    }
    impact = {row["shipment_id"]: row for row in model["independent_impact"]["affected_shipments"]}
    recovery = {row["shipment_id"]: row for row in model["independent_recovery"]["shipments"]}
    old_recovery = {row["shipment_id"]: row for row in old["expected_recovery"]}
    prior_routes = {row["shipment_id"]: row for row in prior.get("independent_recovery_comparison", {}).get("route_sequence_and_quantitative_results", [])}
    rows = []
    for x in old["expected_impact"]["affected_shipments"]:
        ship = x["shipment_id"]
        if ship not in impact or ship not in recovery or ship not in old_recovery:
            continue
        a, b = old_recovery[ship], recovery[ship]
        causes = impact[ship]["causes"]
        direct = sorted({c["leg_id"] for c in causes if c["operation"] != "DOWNSTREAM_CONNECTION"})
        indirect = sorted({c["leg_id"] for c in causes if c["operation"] == "DOWNSTREAM_CONNECTION"})
        old_direct = sorted(x.get("direct_leg_ids", x.get("leg_ids", [])))
        old_indirect = sorted(x.get("indirect_leg_ids", []))
        reasons = sorted({c["reason_code"] for c in causes})
        old_reasons = sorted(x["reason_codes"])
        completeness = b.get("search", {}).get("search_completeness", b.get("search_completeness"))
        old_decision = production_decision(a["expected_recovery_status"], None)
        new_decision = reference_decision(b["classification"], completeness)
        rows.append({"shipment_id": ship,
                     "direct_legs": {"v1": old_direct, "v2": direct, "equivalent": old_direct == direct},
                     "indirect_legs": {"v1": old_indirect, "v2": indirect, "equivalent": old_indirect == indirect},
                     "reason_codes": {"v1": old_reasons, "v2": reasons, "equivalent": old_reasons == reasons},
                     "v1_recovery_status": a["expected_recovery_status"],
                     "v1_independent_feasibility": a["independent_feasibility"],
                     "v2_independent_classification": b["classification"],
                     "equivalent_decision": new_decision if old_decision == new_decision else None,
                     "v1_search_scope": a.get("route_search_scope"),
                     "v2_search_completeness": completeness,
                     "routes": route_evidence(a, b, impact[ship], prior_routes.get(ship, {}))})
    missing = sorted({key for row in impact.values()
                      for key in operator_information({c["operation"] for c in row["causes"]})})
    differences = [{"type": "REFERENCE_COVERAGE_AND_SEARCH_SCOPE", "detail": METHOD[sid]}]
    unresolved = []
    if not all(equivalent.values()) or len(rows) != len(old_recovery) or any(
        not row["equivalent_decision"] or any(not row[key]["equivalent"] for key in ("direct_legs", "indirect_legs", "reason_codes"))
        or any(not item["deadlines_agree"] or not item["historical_selected"]["independently_feasible"]
               for item in row["routes"]) for row in rows):
        unresolved.append("Event, impact reasons, recovery decisions, route feasibility or deadlines differ.")
    if sid == "SC-004":
        differences.append({"type": "FEASIBLE_ROUTE_SELECTION", "detail": "v1 and v2 both preserve feasible routes. For SHIP-000005 the older selected suffix differs in ETA and cost from the independently ranked v2 route. Historical production independently passed, and its suffix matches v2 rank 1 under all three objectives."})
    if sid == "SC-007":
        trace = old["independent_calculation"]["propagation_and_deadline_calculations"][0]
        v2_impact = impact[trace["shipment_id"]]
        old_eta = timestamp(trace["modeled_final_eta"])
        new_eta = timestamp(v2_impact["final_eta_if_fixed_plan_completes"])
        differences.append({"type": "FIXED_PLAN_TIMELINE", "shipment_id": trace["shipment_id"],
                            "detail": "The prior v2 timeline carried the inbound delay onto the unchanged downstream departure. B1.1 applies delay on the directly affected leg and recomputes the downstream connection against its fixed departure.",
                            "v1_eta": old_eta.isoformat(), "v2_eta": new_eta.isoformat(),
                            "v1_deadline": trace["delivery_deadline"], "v2_deadline": v2_impact["hard_deadline"],
                            "v1_deadline_met": trace["deadline_met"],
                            "v2_deadline_met": v2_impact["hard_deadline_met_if_fixed_plan_completes"],
                            "v2_minus_v1_seconds": (new_eta - old_eta).total_seconds(),
                            "deadline_slack_seconds": v2_impact["fixed_plan_timing"]["deadline_slack_seconds"]})
        if old_eta != new_eta:
            unresolved.append("The v2 final ETA differs from the independently reconstructed historical fixed-plan ETA.")
    if bool(old["expected_missing_information"]) != bool(missing) or (
            sid == "SC-002" and len(old["expected_missing_information"]) != len(missing)):
        unresolved.append("Missing operational information requirements differ.")
    equivalent["missing_information"] = not any("Missing operational" in issue for issue in unresolved)
    return {"scenario_id": sid, "historical_reference": historical.relative_to(ROOT).as_posix(),
            "historical_reference_sha256": sha(historical),
            "benchmark_reference": f"evaluation/benchmark_v2/scenarios/{sid}/reference.json",
            "benchmark_reference_sha256": model["input"]["reference_sha256"],
            "historical_comparison": comparison.relative_to(ROOT).as_posix(),
            "historical_comparison_sha256": sha(comparison),
            "equivalent_fields": equivalent, "differences": differences, "unresolved_issues": unresolved,
            "requires_human_discrepancy_review": bool(unresolved), "shipments": rows,
            "missing_information": {"v1": old["expected_missing_information"], "v2_normalized": missing},
            "methodology": {"v1": old["verification_method"]["method"], "v2": METHOD[sid]},
            "historical_comparison_result": prior["comparison_result"]}


def reconcile_all(scenarios, models):
    return {sid: reconcile(scenarios / sid, models[sid]) for sid in HISTORICAL}
