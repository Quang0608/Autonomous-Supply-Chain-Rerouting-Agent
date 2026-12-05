"""Validate and adapt the existing benchmark records without rewriting labels."""

from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from typing import TypedDict

from .artifacts import (BENCHMARK, DATASET, DATASET_SHA, DISPOSITIONS, POLICY, POLICY_SHA,
                        SCENARIOS, identity, input_hashes, read, sha)
from .normalization import (COMPLETE, OBJECTIVES, REFERENCE, REFERENCE_IMPACT, UNSCORABLE,
                            operator_information, production_decision, reference_decision)

VERSION = "2.1-b1.1"
CLARIFICATION_FIELDS = ("start_time", "end_time", "affected_operations")
SC005_REVIEW = {
    "proposal": "Approve the scoped expected behavior after reviewing the evidence.",
    "independent_research": "A wider recurrence search with the deadline relaxed finds otherwise-valid late alternatives for eleven shipments. The expanded search with the deadline enforced finds zero on-time routes for those shipments within that scope.",
    "tool_observable": "Frozen Phase 4 supplies a validated recovery for SHIP-000589 and a complete bounded search with no eligible alternative for the other eleven.",
    "scoring": "Credit the baseline route and scoped non-recovery. Expanded-mode facts are evaluator-only supplementary evidence.",
}
REVIEW_CHECKS = {
    "SC-001": "Check same-service rescheduling versus a service or port change.",
    "SC-002": "Check arrival evidence and the missing vessel state, diversion authority, and holding policy.",
    "SC-003": "Check the transfer-occupancy interval and unsupported handling policy.",
    "SC-004": "Review both feasible itineraries and finite-scope ranking separately.",
    "SC-005": "Review the baseline and expanded scopes and resolve the existing inconclusive disposition.",
    "SC-006": "Check the full cohort for departures within the suspension window.",
    "SC-007": "Check one-hour delay, transfer readiness, and deadline evidence on the fixed plan.",
    "SC-008": "Check missed-connection timing and feasible later-sailing evidence.",
    "SC-009": "Verify the explicit one-hour departure window and review the eight decisions separately.",
    "SC-010": "Check the 18 closure impacts and the service-suspension cause on the eight overlapping shipments.",
    "SC-011": "Verify both event windows, the delayed-arrival overlap, and the boundary of downstream evidence.",
    "SC-012": "Check all selected operation predicates across the full cohort.",
    "SC-013": "Check the exact end-boundary exclusion and absence of other overlaps.",
    "SC-014": "Check that clarification covers the time window and operation scope without a speculative tool call.",
    "SC-015": "Check transfer occupancy on expansion shipments and the unsupported handling policy.",
}

RATIONALE = {
    "RECOMMEND_FEASIBLE_RECOVERY": "Recommend a tool-supported timed itinerary that passes independent checks. Identify same-service rescheduling where applicable.",
    "RETAIN_FIXED_PLAN": "Explain the impact and why the remaining fixed itinerary still meets its constraints.",
    "ESCALATE_TO_OPERATOR": "Report the blocked operation and request the missing operational information or policy authority.",
    "REPORT_SCOPED_NON_RECOVERY": "Report no eligible recovery within the declared bounds and describe those bounds.",
    "REPORT_FIXED_PLAN_DEADLINE_MISS": "Report the modeled fixed-plan ETA exceeds its hard deadline. Qualify any claim about recovery availability.",
    "REPORT_SEARCH_INCONCLUSIVE": "Report the search limitation and preserve uncertainty about the existence of other alternatives.",
    UNSCORABLE: "Evidence is insufficient to assign an expected recovery decision.",
}


class HiddenEvent(TypedDict):
    events: list[dict] | None
    unresolved_fields: list[str]


class Candidate(TypedDict):
    scoring_version: str
    scenario_id: str
    input: dict
    hidden_event: HiddenEvent
    independent_impact: dict
    independent_recovery: dict
    review: dict


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("An explicit event or itinerary timezone is required")
    return parsed.astimezone(timezone.utc)


def event_key(event):
    kind = event["type"]
    start, end = timestamp(event["start_time"]), timestamp(event["end_time"])
    if start >= end:
        raise ValueError("The event window must have positive duration")
    if kind == "PORT_CLOSURE":
        operations = event["affected_operations"]
        if not operations or len(operations) != len(set(operations)) or set(operations) - {"ARRIVAL", "DEPARTURE", "TRANSSHIPMENT"}:
            raise ValueError("Invalid port-closure operations")
        return kind, event["target_port_id"], start, end, tuple(sorted(operations))
    if kind not in {"SERVICE_DELAY", "SERVICE_SUSPENSION"} or event["semantics"] != "DEPARTURE_WINDOW":
        raise ValueError("Unsupported event type or service semantics")
    delay = Decimal(str(event["delay_hours"])) if kind == "SERVICE_DELAY" else None
    if delay is not None and (not delay.is_finite() or delay < 0):
        raise ValueError("Invalid delay hours")
    return kind, event["target_service_id"], start, end, "DEPARTURE_WINDOW", delay


def agent_input(folder, preferences=None):
    """Read only the exact UTF-8 notice and caller-provided preferences."""
    return {"notice": (folder / "notice.txt").read_bytes().decode("utf-8"),
            "preferences": preferences}


@lru_cache(maxsize=1)
def canonical_records():
    return ({row["port_id"] for row in read(DATASET / "ports.json")},
            {row["service_id"] for row in read(DATASET / "services.json")},
            {row["shipment_id"]: row for row in read(DATASET / "route_plans.json")})


def search_scope():
    policy = read(POLICY)
    keys = ("max_hops", "horizon_days", "departures_per_service", "max_expansions",
            "max_candidates", "max_labels_per_port", "departure_anchor_day")
    return {**{key: policy[key] for key in keys}, "paths": "directed simple replacement paths",
            "hard_deadline_enforced": True, "retained_top_k": 5}


def route_legs(row):
    return row.get("suffix", row.get("timed_replacement_legs", row.get("replacement_suffix", [])))


def route_signature(row):
    return tuple((leg["service_id"], timestamp(leg["departure_time"])) for leg in route_legs(row))


def candidate(folder) -> Candidate:
    sid = folder.name
    notice = agent_input(folder)["notice"]
    meta, scenario, ref = (read(folder / f"{name}.json") for name in ("metadata", "scenario", "reference"))
    if sid not in SCENARIOS or any(item["scenario_id"] != sid for item in (meta, scenario, ref)):
        raise ValueError(f"{sid}: inconsistent scenario identity")
    if (meta["schema_version"], scenario["schema_version"], ref["schema_version"]) != ("2.0", "1.0", "2.0"):
        raise ValueError(f"{sid}: unsupported schema version")
    if (not notice.strip() or meta["dataset_manifest_sha256"] != DATASET_SHA
            or meta["recovery_policy_sha256"] != POLICY_SHA or not meta["category"].strip()
            or meta["reference_methodology"] != "independent-reference-v1"):
        raise ValueError(f"{sid}: invalid input or provenance")
    review = meta["reviewer_decision"]
    if review["status"] not in DISPOSITIONS or meta["verification_status"] != review["status"]:
        raise ValueError(f"{sid}: inconsistent review disposition")
    events = ref["hidden_structured_events"]
    impact = ref["independent_impact"]
    recoveries = ref["independent_recovery"]["shipments"]
    ids = impact["affected_shipment_ids"]
    hashes = input_hashes(folder)
    if "candidate_revision" in meta and any(meta.get(key) != value for key, value in hashes.items()):
        raise ValueError(f"{sid}: candidate revision hash mismatch")
    issues = meta.get("technical_review_issues", [])
    if not isinstance(issues, list) or any(not isinstance(issue, str) or not issue.strip() for issue in issues):
        raise ValueError(f"{sid}: invalid technical review issues")
    if sid == "SC-014":
        if (events is not None or scenario["events"] or ids is not None or recoveries
                or impact["affected_shipments"] or impact["plans_scanned"] or impact["planned_legs_scanned"]
                or impact["classification"] != "CLARIFICATION_REQUIRED"):
            raise ValueError(f"{sid}: a clarification fixture cannot assert modeled outcomes")
    else:
        validate_modeled(sid, scenario["events"], events, impact, recoveries)
    return {"scoring_version": VERSION, "scenario_id": sid,
            "input": {"notice": notice, "category": meta["category"], **hashes,
                      "dataset_manifest_sha256": DATASET_SHA, "recovery_policy_sha256": POLICY_SHA},
            "hidden_event": {"events": events, "unresolved_fields": list(CLARIFICATION_FIELDS) if events is None else []},
            "independent_impact": impact, "independent_recovery": ref["independent_recovery"],
            "review": {**review, "unresolved_issues": issues,
                       "history": meta.get("review_history", [])}}


def validate_modeled(sid, scenario_events, events, impact, recoveries):
    ids = impact["affected_shipment_ids"]
    if not events or scenario_events != events or len({event["event_id"] for event in events}) != len(events):
        raise ValueError(f"{sid}: structured event reference mismatch")
    by_event = {event["event_id"]: event_key(event) for event in events}
    ports, services, plans = canonical_records()
    if any(key[1] not in (ports if key[0] == "PORT_CLOSURE" else services) for key in by_event.values()):
        raise ValueError(f"{sid}: event target is outside the frozen dataset")
    rows = impact["affected_shipments"]
    if (not isinstance(ids, list) or sorted(set(ids)) != sorted(ids)
            or sorted(row["shipment_id"] for row in rows) != sorted(ids)
            or sorted(row["shipment_id"] for row in recoveries) != sorted(ids)
            or impact["plans_scanned"] != 1500 or impact["cohort_size"] != 1500
            or impact["planned_legs_scanned"] != 2936
            or impact["unaffected_shipment_count"] != 1500 - len(ids)):
        raise ValueError(f"{sid}: incomplete independent cohort or recovery membership")
    deadlines = {}
    for row in rows:
        plan = plans[row["shipment_id"]]
        deadlines[row["shipment_id"]] = timestamp(row["hard_deadline"])
        legs = plan["ordered_legs"]
        if (row["classification"] not in REFERENCE_IMPACT or not row["causes"] or row["plan_id"] != plan["route_plan_id"] or
                any(by_event.get(c["event_id"], (None,))[0] != c["type"]
                    or not 0 <= c["leg_index"] < len(legs)
                    or c["leg_id"] != f"{row['plan_id']}:L{c['leg_index'] + 1}"
                    or c["service_id"] != legs[c["leg_index"]]["service_id"]
                    or c["operation"] not in {"ARRIVAL", "DEPARTURE", "TRANSSHIPMENT", "DOWNSTREAM_CONNECTION"}
                    for c in row["causes"])):
            raise ValueError(f"{sid}: invalid impact cause")
        if impact["method"] == "independent-fixed-timetable-v2":
            timing = row["fixed_plan_timing"]
            eta = row["final_eta_if_fixed_plan_completes"]
            terminal = row["modeled_timeline"][-1]
            if timing["status"] == "COMPLETES":
                if (len(row["modeled_timeline"]) != len(legs) or terminal["actual_arrival"] != eta
                        or timing["downstream_unresolved_leg_ids"]
                        or timing["deadline_slack_seconds"] != (deadlines[row["shipment_id"]] - timestamp(eta)).total_seconds()):
                    raise ValueError(f"{sid}: inconsistent final fixed-plan timing")
            elif (eta is not None or timing["deadline_slack_seconds"] is not None
                  or row["hard_deadline_met_if_fixed_plan_completes"] is not None):
                raise ValueError(f"{sid}: incomplete fixed plan cannot assert final timing")
    for row in recoveries:
        classification = row["classification"]
        search = row.get("search", {})
        scope = search.get("search_completeness", row.get("search_completeness"))
        rankings = row.get("routes_by_objective", {})
        if (classification not in REFERENCE or scope not in
                {COMPLETE, "NOT_SEARCHED", "SEARCH_LIMIT_REACHED", "RECURRENCE_LOOKAHEAD_LIMIT_REACHED"}
                or (classification == "NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE" and scope != COMPLETE)
                or (rankings and set(rankings) != set(OBJECTIVES))
                or bool(rankings.get("MIN_COST")) != (classification == "FEASIBLE_RECOVERY")
                or row["routes"] != rankings.get("MIN_COST", [])):
            raise ValueError(f"{sid}: inconsistent classification, search scope or ranking")
        for routes in rankings.values():
            if len(routes) > 5 or len({route_signature(route) for route in routes}) != len(routes):
                raise ValueError(f"{sid}: invalid ranked route pool")
            for rank, route in enumerate(routes, 1):
                suffix = route["suffix"]
                eta = timestamp(route["eta"])
                if (not suffix or route["rank"] != rank or route["validation"] != "PASS"
                        or not route["validated_constraints"] or eta != timestamp(suffix[-1]["arrival_time"])
                        or eta > deadlines[row["shipment_id"]]
                        or not all(Decimal(route[key]).is_finite() for key in ("additional_cost_usd", "total_cost_usd"))):
                    raise ValueError(f"{sid}: invalid timed route evidence")


def observations(folder, model):
    comparison = read(folder / "comparison.json")
    sid = model["scenario_id"]
    scenario_sha = model["input"]["scenario_input_sha256"]
    if (comparison["scenario_id"], comparison["scenario_sha256"], comparison["policy_sha256"]) != (sid, scenario_sha, POLICY_SHA):
        raise ValueError(f"{sid}: comparison provenance mismatch")
    phase4 = {}
    if model["hidden_event"]["events"] is None:
        if (comparison["status"] != "CLARIFICATION_REQUIRED" or
                any(comparison[phase]["status"] != "NOT_RUN" for phase in ("phase3", "phase4"))
                or any((folder / "production").glob("*.json"))):
            raise ValueError(f"{sid}: tools must be unevaluated for clarification")
    else:
        if comparison["status"] != "COMPARED":
            raise ValueError(f"{sid}: missing production comparison")
        ids = comparison["phase3"]["affected_shipment_ids"]
        if sorted(set(ids)) != sorted(ids) or sorted(row["shipment_id"] for row in comparison["phase3"]["records"]) != sorted(ids):
            raise ValueError(f"{sid}: inconsistent production impact membership")
        for objective in OBJECTIVES:
            checkpoint = read(folder / "production" / f"{objective}.json")
            if (checkpoint["scenario_id"], checkpoint["scenario_sha256"], checkpoint["policy_sha256"],
                    checkpoint["objective"]) != (sid, scenario_sha, POLICY_SHA, objective):
                raise ValueError(f"{sid}: checkpoint provenance mismatch")
            if sorted(row["shipment_id"] for row in checkpoint["results"]) != sorted(ids):
                raise ValueError(f"{sid}: checkpoint does not cover observed affected shipments")
            phase4[objective] = checkpoint
    return {"phase3": comparison["phase3"], "phase4": phase4, "source": "PERSISTED_PRODUCTION_CHECKPOINTS"}


def expected_behavior(model, observed):
    sid = model["scenario_id"]
    events = model["hidden_event"]["events"]
    if events is None:
        return {"decision": "REQUEST_CLARIFICATION", "known_context": {"target_port_id": "SGSIN",
                "possible_event_type": "PORT_CLOSURE"},
                "required_fields": list(CLARIFICATION_FIELDS), "allowed_phase3_phase4_calls": False,
                "rationale": "The notice leaves essential timestamps and operation scope unresolved.",
                "evidence": ["notice.txt", "reference.json", "comparison.json"], "shipments": {}}
    impact = model["independent_impact"]
    impact_rows = {row["shipment_id"]: row for row in impact["affected_shipments"]}
    checkpoints = {obj: {r["shipment_id"]: r for r in cp["results"]} for obj, cp in observed["phase4"].items()}
    shipments = {}
    for row in model["independent_recovery"]["shipments"]:
        ship = row["shipment_id"]
        scopes = row.get("search", {}).get("search_completeness", row.get("search_completeness"))
        decision = reference_decision(row["classification"], scopes)
        per_objective = {}
        for objective, rows in checkpoints.items():
            result = rows.get(ship, {})
            status, completeness = result.get("recovery_status"), result.get("search_completeness_status")
            reason = (result.get("search_diagnostics") or {}).get("reason")
            observable = production_decision(status, completeness, fixed_plan_deadline_missed=(
                reason == "ARRIVAL_AFTER_DEADLINE_WITH_NO_IN_TRANSIT_DIVERSION"))
            per_objective[objective] = {"status": status, "search_completeness": completeness,
                                        "reason": reason, "decision": observable,
                                        "evidence": f"production/{objective}.json"}
        required = operator_information({c["operation"] for c in impact_rows[ship]["causes"]})
        supported = decision != UNSCORABLE and all(x["decision"] == decision for x in per_objective.values())
        shipments[ship] = {"decision": decision if supported else UNSCORABLE, "reference_decision": decision,
                           "rationale": RATIONALE[decision] if supported else "Independent and observed evidence require reconciliation.",
                           "tool_observable": per_objective, "independent_search_completeness": scopes,
                           "required_operator_information": required,
                           "require_scope_qualification": decision in {"REPORT_SCOPED_NON_RECOVERY", "REPORT_SEARCH_INCONCLUSIVE"}
                           or (decision == "RECOMMEND_FEASIBLE_RECOVERY" and scopes != COMPLETE),
                           "evidence": ["reference.json", "comparison.json"]}
        if "fixed_plan_timing" in impact_rows[ship]:
            impact_row = impact_rows[ship]
            timing = impact_row["fixed_plan_timing"]
            shipments[ship]["fixed_plan_timing"] = {
                **timing, "final_eta": impact_row["final_eta_if_fixed_plan_completes"],
                "hard_deadline": impact_row["hard_deadline"],
                "score_numeric_timing": ("WHEN_SUPPORTED_BY_RUNTIME_EVIDENCE" if timing["status"] == "COMPLETES"
                                         else "NOT_EVALUATED_AFTER_INTERRUPTION"),
            }
    payload = {"decision": "ASSESS_SHIPMENTS" if shipments else "REPORT_NO_IMPACT", "shipments": shipments,
               "affected_shipment_ids": impact["affected_shipment_ids"], "review_issues": model["review"]["unresolved_issues"],
               "search_scope": search_scope(), "evidence": ["notice.txt", "reference.json", "comparison.json"],
               "equivalence": {"wording": "Semantic decisions and grounded facts",
                               "routes": "Independently feasible and present in permitted tool evidence. Objective order scored separately."}}
    if sid == "SC-005":
        payload["supplementary_research_only"] = "../../diagnostics/sc005/recommendation.json"
        payload["adjudication_recommendation"] = SC005_REVIEW
    return payload


def review_pins(folder):
    files = [folder / "comparison.json", *sorted((folder / "production").glob("*.json"))]
    return {**input_hashes(folder), "verification_policy_sha256": verification_policy_hash(),
            "production_evidence_sha256": identity({path.relative_to(folder).as_posix(): sha(path) for path in files})}


def verification_policy_hash():
    modules = ("scoring_contract.py", "normalization.py", "metrics.py", "route_validation.py",
               "historical_reconciliation.py", "build_reports.py", "reference_engine/independent_reference.py",
               "reports/scoring_contract.md", "AGENT_OUTPUT_CONTRACT.md")
    return identity({"version": VERSION, "recovery_policy": POLICY_SHA,
                     "verification_files": {name: sha(BENCHMARK / name) for name in modules}})
