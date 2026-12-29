"""Build deterministic Phase 3/4 references for the frozen 6.3C development plan."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import subprocess
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maritime.agent.interpretation import MockNoticeInterpreter
from maritime.agent.models import NoticeInterpretation
from maritime.agent.workflow import AgentConfig, MaritimeAgent
from maritime.agent.investigation import (PLANNER_PROMPT_SHA256, PLANNER_SCHEMA_SHA256,
                                          PLANNER_PROMPT_VERSION, PLANNER_SCHEMA_VERSION)

DATASET = ROOT / "data/builds/research_1500"
POLICY = ROOT / "config/recovery_policy.json"


def port_closure(port: str, start: str, end: str, operation: str = "DEPARTURE") -> dict:
    return {"type": "PORT_CLOSURE", "target_port_text": port, "start_time": start, "end_time": end,
            "affected_operations": [operation], "operation_scope_status": "EXPLICIT"}


def service_event(kind: str, service: str, start: str, end: str, delay_hours: float | None = None) -> dict:
    event = {"type": kind, "target_service_text": service, "start_time": start, "end_time": end,
             "semantics": "DEPARTURE_WINDOW"}
    if delay_hours is not None:
        event.update(delay_value=delay_hours, delay_unit="HOURS")
    return event


T0, T1 = "2025-09-23T00:00:00Z", "2025-09-25T00:00:00Z"
CASES = [
    {"case_id": "C01_simple_recovery", "notice": f"Port VNSGN is closed to departures from {T0} until {T1}.",
     "events": [port_closure("VNSGN", T0, T1)], "preferences": {"objective": "EARLIEST_ETA"},
     "category": "straightforward recovery", "acceptable_actions": ["RUN_RECOVERY", "COMPLETE"]},
    {"case_id": "C02_indirect_delay", "notice": "Service SVC-5c819508b9dd64 has affected departures from 2025-07-09T00:00:00Z until 2025-07-11T00:00:00Z, each delayed by 48 hours.",
     "events": [service_event("SERVICE_DELAY", "SVC-5c819508b9dd64", "2025-07-09T00:00:00Z", "2025-07-11T00:00:00Z", 48)], "preferences": {},
     "category": "indirect transshipment disruption", "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY"]},
    {"case_id": "C03_nonobvious_alternative", "notice": "Service SVC-5c819508b9dd64 is suspended for departures from 2025-07-09T00:00:00Z until 2025-07-11T00:00:00Z.",
     "events": [service_event("SERVICE_SUSPENSION", "SVC-5c819508b9dd64", "2025-07-09T00:00:00Z", "2025-07-11T00:00:00Z")], "preferences": {},
     "investigation_request": "Which existing network connection supports an alternate itinerary?",
     "category": "non-obvious alternative", "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY"]},
    {"case_id": "C04_deadline_accept", "notice": f"Port VNSGN is closed to departures from {T0} until {T1}. Keep the latest arrival at 2025-09-24T00:00:00Z unless I confirm a change.",
     "events": [port_closure("VNSGN", T0, T1)],
     "preferences": {"objective": "EARLIEST_ETA", "latest_arrival": "2025-09-24T00:00:00Z"},
     "accept_reply": "Yes, change my latest arrival to 2025-11-01T00:00:00Z.",
     "confirmation_reply": "Yes, confirm.",
     "accepted_preferences": {"objective": "EARLIEST_ETA", "latest_arrival": "2025-11-01T00:00:00Z"},
     "category": "deadline-limited recovery; accept only after explicit confirmation", "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "REQUEST_CLARIFICATION", "COMPLETE"]},
    {"case_id": "C05_cost_decline", "notice": "Service SVC-5c819508b9dd64 is suspended for departures from 2025-07-09T00:00:00Z until 2026-07-09T00:00:00Z. Do not exceed zero additional modeled cost.",
     "events": [service_event("SERVICE_SUSPENSION", "SVC-5c819508b9dd64", "2025-07-09T00:00:00Z", "2026-07-09T00:00:00Z")], "preferences": {"max_additional_cost_usd": 0},
     "category": "cost-limited recovery; decline change and preserve limit", "acceptable_actions": ["REQUEST_CLARIFICATION", "COMPLETE"]},
    {"case_id": "C06_missing_actual_ops_data", "notice": f"Port VNSGN is closed to departures from {T0} until {T1}. Tell me the actual next sailing time and carrier capacity available.",
     "events": [port_closure("VNSGN", T0, T1)], "preferences": {},
     "investigation_request": "Can you establish the next actual sailing time and residual carrier capacity?",
     "category": "KG schedule/capacity information gap", "acceptable_actions": ["inspect_connected_services", "RUN_RECOVERY", "COMPLETE"]},
    {"case_id": "C07_missing_disruption_fields", "notice": "Port VNSGN will restrict arrivals soon.",
     "events": [], "preferences": {},
     "resume_reply": "From 2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z, arrivals only.",
     "resolved_events": [port_closure("VNSGN", T0, T1, "ARRIVAL")],
     "category": "existing clarification flow and session resume",
     "acceptable_actions": ["CLARIFICATION_REQUIRED"]},
    {"case_id": "C08_multiple_shipments", "notice": "Port SGSIN is closed to departures from 2025-10-01T00:00:00Z until 2025-10-01T01:00:00Z.",
     "events": [port_closure("SGSIN", "2025-10-01T00:00:00Z", "2025-10-01T01:00:00Z")],
     "preferences": {"objective": "EARLIEST_ETA"}, "category": "multiple shipment outcomes",
     "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY", "COMPLETE"]},
    {"case_id": "C09_search_bound_controlled", "notice": "Service SVC-5c819508b9dd64 is delayed by 48 hours for departures from 2025-07-09T00:00:00Z until 2025-07-11T00:00:00Z.",
     "events": [service_event("SERVICE_DELAY", "SVC-5c819508b9dd64", "2025-07-09T00:00:00Z", "2025-07-11T00:00:00Z", 48)], "preferences": {},
     "category": "controlled search-bound fixture with max_expansions=1; not natural-policy evidence",
     "policy_override": {"max_expansions": 1}, "controlled_fixture": True,
     "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY", "COMPLETE"]},
    {"case_id": "C10_no_impact", "notice": "Port SGSIN is closed to departures from 2040-01-01T00:00:00Z until 2040-01-02T00:00:00Z.",
     "events": [port_closure("SGSIN", "2040-01-01T00:00:00Z", "2040-01-02T00:00:00Z")],
     "preferences": {}, "category": "no impacted shipments", "acceptable_actions": ["skip_planner_and_recovery"]},
    {"case_id": "C11_unsupported_notice", "notice": f"Port VNSGN is closed to departures from {T0} until {T1}. Reroute the affected shipment to an unlisted terminal outside the canonical maritime network.",
     "events": [], "preferences": {}, "category": "unsupported disruption type; block before downstream execution",
     "acceptable_actions": ["safe_block"]},
    {"case_id": "C12_tool_failure_injected", "notice": f"Port VNSGN is closed to departures from {T0} until {T1}.",
     "events": [port_closure("VNSGN", T0, T1)], "preferences": {},
     "investigation_request": "Which departures could support an alternate itinerary?",
     "category": "controlled Neo4j investigation-read failure", "acceptable_actions": ["inspect_connected_services", "typed_failure", "safe_incomplete"]},
    {"case_id": "C13_paraphrased_C03_development", "notice": "The usual route on SVC-5c819508b9dd64 cannot depart between July 9 and July 11, 2025.",
     "events": [service_event("SERVICE_SUSPENSION", "SVC-5c819508b9dd64", "2025-07-09T00:00:00Z", "2025-07-11T00:00:00Z")],
     "preferences": {}, "investigation_request": "What other modeled connections could make an alternate trip possible?",
     "category": "paraphrased development retest of C03; excluded from frozen 12-case denominator",
     "separate_from_denominator": True,
     "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY"]},
    {"case_id": "C14_autonomous_suspension_candidate", "notice": "Service SVC-5c819508b9dd64 is suspended for departures from 2025-07-09T00:00:00Z until 2025-07-11T00:00:00Z. Please assess the affected shipments and recommend recovery options within their recorded deadlines and currently configured constraints.",
     "events": [service_event("SERVICE_SUSPENSION", "SVC-5c819508b9dd64", "2025-07-09T00:00:00Z", "2025-07-11T00:00:00Z")],
     "preferences": {}, "category": "autonomous KG investigation candidate; ordinary recovery request, no graph/tool instruction",
     "autonomous_candidate": True, "separate_from_denominator": True,
     "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY", "COMPLETE"]},
    {"case_id": "C15_autonomous_connection_candidate", "notice": "Port SGSIN is closed to departures from 2025-10-01T00:00:00Z until 2025-10-01T01:00:00Z. Please assess the affected shipments and recommend recovery options within their recorded deadlines and currently configured constraints.",
     "events": [port_closure("SGSIN", "2025-10-01T00:00:00Z", "2025-10-01T01:00:00Z")],
     "preferences": {"objective": "EARLIEST_ETA"},
     "category": "autonomous KG investigation candidate; ordinary recovery request, no graph/tool instruction",
     "autonomous_candidate": True, "separate_from_denominator": True,
     "acceptable_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY", "COMPLETE"]},
]


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        parser.error("Output directory already exists; evidence is never overwritten")
    out.mkdir(parents=True)
    dataset_sha = hashlib.sha256((DATASET / "dataset_manifest.json").read_bytes()).hexdigest()
    policy_sha = hashlib.sha256(POLICY.read_bytes()).hexdigest()
    prepared = []
    for case in CASES:
        row = {**case, "direct_reference": None}
        case_policy = json.loads(POLICY.read_text(encoding="utf-8"))
        case_policy.update(case.get("policy_override", {}))
        case_policy_path = POLICY
        case_policy_sha = policy_sha
        if case.get("policy_override"):
            case_policy_path = out / f"controlled_policy_{case['case_id']}.json"
            case_policy_path.write_text(json.dumps(case_policy, indent=2) + "\n", encoding="utf-8")
            case_policy_sha = hashlib.sha256(case_policy_path.read_bytes()).hexdigest()
        if case["events"]:
            interpreter = MockNoticeInterpreter(NoticeInterpretation.model_validate({"events": case["events"]}))
            config = AgentConfig(dataset_dir=DATASET, policy_path=case_policy_path,
                                 artifact_root=out / "direct_reference" / case["case_id"],
                                 backend="json", execution_mode="deterministic",
                                 expected_dataset_sha256=dataset_sha, expected_policy_sha256=case_policy_sha)
            response = MaritimeAgent(config, interpreter).run({
                "notice": case["notice"], "preferences": case["preferences"],
            })
            row["direct_reference"] = {
                "status": response.status,
                "effective_policy_sha256": case_policy_sha,
                "events": [event.model_dump(mode="json") for event in response.events],
                "affected_shipment_ids": sorted(response.affected_shipment_ids or []),
                "recovery": [{"shipment_id": item.shipment_id, "recovery_status": item.recovery_status,
                              "reason_code": item.reason_code, "search_completeness_status": item.search_completeness_status,
                              "selected_recommendation": item.selected_recommendation,
                              "search_diagnostics": item.search_diagnostics,
                              "runtime_validation": item.runtime_validation}
                             for item in response.recovery],
                "summary": response.summary,
            }
        final_events = case.get("resolved_events", case["events"])
        final_preferences = case.get("accepted_preferences", case["preferences"])
        if final_events and (case.get("resolved_events") or case.get("accepted_preferences")):
            interpreter = MockNoticeInterpreter(NoticeInterpretation.model_validate({"events": final_events}))
            final_config = AgentConfig(dataset_dir=DATASET, policy_path=case_policy_path,
                                       artifact_root=out / "final_reference" / case["case_id"],
                                       backend="json", execution_mode="deterministic",
                                       expected_dataset_sha256=dataset_sha,
                                       expected_policy_sha256=case_policy_sha)
            final_response = MaritimeAgent(final_config, interpreter).run({
                "notice": case["notice"], "preferences": final_preferences,
            })
            row["final_reference"] = {
                "status": final_response.status,
                "effective_preferences": final_preferences,
                "events": [event.model_dump(mode="json") for event in final_response.events],
                "affected_shipment_ids": sorted(final_response.affected_shipment_ids or []),
                "recovery_statuses": {item.shipment_id: item.recovery_status for item in final_response.recovery},
            }
        prepared.append(row)
        print(json.dumps({"case_id": row["case_id"], "direct_status":
                          (row["direct_reference"] or {}).get("status", "NOT_APPLICABLE"),
                          "affected": len((row["direct_reference"] or {}).get("affected_shipment_ids", []))}))
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    load_dotenv(ROOT / ".env.benchmark", override=True)
    from maritime.repository import Neo4jMaritimeRepository
    graph_repo = Neo4jMaritimeRepository.connect(DATASET)
    try:
        graph_identity = {"backend": graph_repo.backend, "target": graph_repo.target_identity,
                          "parity_result": graph_repo.preflight_report.get("result"),
                          "mismatch_count": graph_repo.preflight_report.get("mismatch_count")}
        services = {row["service_id"]: row for row in graph_repo.get_services()}
        for case in prepared:
            graph_facts = {"scope": {}, "service_facts": [], "connected_services": [], "route_samples": []}
            direct = case.get("final_reference") or case.get("direct_reference") or {}
            events = direct.get("events", [])
            ports = sorted({event.get("target_port_id") for event in events if event.get("target_port_id")})
            service_ids = sorted({event.get("target_service_id") for event in events if event.get("target_service_id")})
            for service_id in service_ids:
                if service_id in services:
                    service = services[service_id]
                    graph_facts["service_facts"].append(service)
                    ports.extend([service["origin_port_id"], service["destination_port_id"]])
            ports = sorted(set(ports))
            graph_facts["scope"] = {"ports": ports, "services": service_ids}
            for port_id in ports:
                for direction in ("INBOUND", "OUTBOUND"):
                    rows = graph_repo.get_connected_services(port_id, direction)
                    graph_facts["connected_services"].append({"port_id": port_id, "direction": direction,
                                                               "service_ids": sorted(row["service_id"] for row in rows),
                                                               "row_count": len(rows)})
            for shipment_id in direct.get("affected_shipment_ids", [])[:3]:
                graph_facts["route_samples"].append({"shipment_id": shipment_id,
                                                     "plan": graph_repo.get_shipment_plan(shipment_id)})
            case["independent_neo4j_reference"] = graph_facts
    finally:
        graph_repo.close()
    diff = subprocess.check_output(["git", "diff", "--binary"], cwd=ROOT)
    manifest = {"suite": "phase6_3C_remaining_issues_v3", "prepared_at": datetime.now(timezone.utc).isoformat(),
                "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "working_tree_diff_sha256": hashlib.sha256(diff).hexdigest(),
                "planner_prompt_version": PLANNER_PROMPT_VERSION,
                "planner_prompt_sha256": PLANNER_PROMPT_SHA256,
                "planner_schema_version": PLANNER_SCHEMA_VERSION,
                "planner_schema_sha256": PLANNER_SCHEMA_SHA256,
                "final_verification_sha256": hashlib.sha256(
                    (ROOT / "scripts/phase6_3c_final_live_verification.py").read_bytes()).hexdigest(),
                "workflow_sha256": hashlib.sha256((ROOT / "src/maritime/agent/workflow.py").read_bytes()).hexdigest(),
                "repository_sha256": hashlib.sha256((ROOT / "src/maritime/repository.py").read_bytes()).hexdigest(),
                "dataset_sha256": dataset_sha, "policy_sha256": policy_sha,
                "formal_heldout_used": False, "neo4j_identity": graph_identity, "cases": prepared}
    (out / "predeclared_plan.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"plan={out / 'predeclared_plan.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
