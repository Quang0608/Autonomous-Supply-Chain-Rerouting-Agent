"""Regression checks for notice-only extraction, fixed sailing timing and adjudication."""

import json
import re

import pytest

from evaluation.benchmark_v2.artifacts import BENCHMARK, DATASET, POLICY, SCENARIOS, read, sha
from evaluation.benchmark_v2.metrics import event_metrics, fixed_plan_eta_agreement
from evaluation.benchmark_v2.reference_engine.independent_reference import (
    evaluate_impacts, evaluate_recovery, load_policy, load_world,
)
from evaluation.benchmark_v2.release.build_manifest import verify_manifest
from evaluation.benchmark_v2.scoring_contract import agent_input, candidate, expected_behavior, observations

SCENARIO_ROOT = BENCHMARK / "scenarios"


@pytest.fixture(scope="module")
def world():
    return load_world(DATASET)


def artifact_values(value):
    """Match the reference writer's Decimal serialization without losing precision."""
    return json.loads(json.dumps(value, default=str))


def test_sc007_absorbed_delay_preserves_destination_eta_and_deadline(world):
    folder = SCENARIO_ROOT / "SC-007"
    model = candidate(folder)
    events = model["hidden_event"]["events"]
    impacts = evaluate_impacts(world, events, fixed_timetable=True)
    assert artifact_values(impacts) == model["independent_impact"]
    row, = impacts["affected_shipments"]
    first, inbound, outbound = row["modeled_timeline"]
    assert first["actual_arrival"] == first["planned_arrival"]
    assert inbound["actual_arrival"] == "2025-10-21T10:42:54.720000Z"
    assert inbound["next_connection"] == {
        "minimum_transfer_hours": "12.0", "earliest_ready": "2025-10-21T22:42:54.720000Z",
        "fixed_departure": "2025-10-22T00:00:00.000000Z", "slack_seconds": 4625.28,
    }
    assert outbound["planned_departure"] == outbound["fixed_departure"] == inbound["next_connection"]["fixed_departure"]
    assert outbound["planned_arrival"] == outbound["actual_arrival"] == row["final_eta_if_fixed_plan_completes"]
    assert row["final_eta_if_fixed_plan_completes"] == "2025-10-24T08:45:44.640000Z"
    assert row["hard_deadline"] == "2025-11-01T00:00:00.000000Z"
    assert row["fixed_plan_timing"]["deadline_slack_seconds"] == 659655.36
    recoveries = evaluate_recovery(world, events, impacts, load_policy(POLICY))
    assert [entry["classification"] for entry in recoveries] == ["NO_REROUTE_REQUIRED"]
    timing = expected_behavior(model, observations(folder, model))["shipments"]["SHIP-000001"]["fixed_plan_timing"]
    eta = "2025-10-24T08:45:44.64Z"
    assert fixed_plan_eta_agreement(timing, eta, eta)["agreement"] is True
    assert fixed_plan_eta_agreement(timing, "2025-10-24T09:45:44.64Z", eta)["agreement"] is False
    assert fixed_plan_eta_agreement(timing, eta, None)["agreement"] is None


def extract_notice_events(notice):
    """The revised fixture prose must contain each extraction field in the notice itself."""
    date = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
    service, start, end, hours = re.search(
        rf"departures of service (SVC-[\w-]+) scheduled from ({date}) "
        rf"up to, but not including, ({date}) incur a modeled (\d+)-hour voyage delay", notice,
    ).groups()
    events = [{"type": "SERVICE_DELAY", "target_service_id": service, "start_time": start,
               "end_time": end, "semantics": "DEPARTURE_WINDOW", "delay_hours": int(hours)}]
    if "arrival-only closure" in notice:
        port, start, end = re.search(
            rf"resulting arrival against the separate arrival-only closure at ([A-Z0-9]+) "
            rf"from ({date}) up to, but not including, ({date})", notice,
        ).groups()
        events.append({"type": "PORT_CLOSURE", "target_port_id": port, "start_time": start,
                       "end_time": end, "affected_operations": ["ARRIVAL"]})
    return events


@pytest.mark.parametrize(("sid", "delay", "service", "event_count", "affected_count"), [
    ("SC-009", 192, "SVC-5c819508b9dd64", 1, 8),
    ("SC-011", 24, "SVC-2ea64b2fee3ba2", 2, 1),
])
def test_revised_notices_supply_executable_event_fields(sid, delay, service, event_count, affected_count, world):
    folder = SCENARIO_ROOT / sid
    notice = agent_input(folder)["notice"]
    parsed_events = extract_notice_events(notice)
    assert len(parsed_events) == event_count
    assert parsed_events[0]["delay_hours"] == delay
    assert parsed_events[0]["target_service_id"] == service
    assert "SHIP-" not in notice

    model = candidate(folder)
    assert event_metrics(model["hidden_event"], parsed_events)["exact_semantic_match"] is True
    # The independent scanner uses the event IDs only as evidence links.
    for index, event in enumerate(parsed_events):
        event["event_id"] = f"{sid}-E{index + 1}"
    independently_affected = evaluate_impacts(world, parsed_events, fixed_timetable=sid == "SC-011")
    assert artifact_values(independently_affected) == model["independent_impact"]
    assert len(independently_affected["affected_shipment_ids"]) == affected_count


def test_sc011_stops_at_blocked_arrival_and_scores_escalation():
    folder = SCENARIO_ROOT / "SC-011"
    model = candidate(folder)
    impact, = model["independent_impact"]["affected_shipments"]
    leg, = impact["modeled_timeline"]
    assert leg["planned_arrival"] == "2025-09-26T11:15:47.520000Z"
    assert leg["projected_arrival_before_closure_handling"] == "2025-09-27T11:15:47.520000Z"
    assert leg["actual_arrival"] is None and leg["next_connection"] is None
    assert [(row["operation"], row["leg_index"]) for row in impact["causes"]] == [("DEPARTURE", 0), ("ARRIVAL", 0)]
    assert impact["final_eta_if_fixed_plan_completes"] is impact["hard_deadline_met_if_fixed_plan_completes"] is None
    label = expected_behavior(model, observations(folder, model))["shipments"]["SHIP-000001"]
    assert label["decision"] == "ESCALATE_TO_OPERATOR"
    assert label["independent_search_completeness"] == "NOT_SEARCHED"
    assert set(label["required_operator_information"]) == {
        "VESSEL_POSITION_AND_EXECUTION_STATE", "AUTHORIZED_DIVERSION_OPTIONS", "ARRIVAL_HOLDING_BERTHING_POLICY",
    }
    timing = label["fixed_plan_timing"]
    assert timing["status"] == "UNRESOLVED_AFTER_BLOCKED_ARRIVAL"
    assert timing["downstream_unresolved_leg_ids"] == ["PLAN-SHIP-000001:L2", "PLAN-SHIP-000001:L3"]
    assert fixed_plan_eta_agreement(timing, None, None)["agreement"] is None
    assert fixed_plan_eta_agreement(timing, "2025-10-24T08:45:44.64Z", None)["agreement"] is False


def test_all_technical_reviews_ready_with_human_dispositions_preserved():
    reports = BENCHMARK / "reports"
    ledger = read(reports / "b1_1_discrepancy_resolution.json")
    manifest = verify_manifest(read(reports / "staging_manifest.json"))
    assert ledger["current_staging_manifest_sha256"] == manifest["manifest_sha256"]
    expected_changes = {
        "SC-005": {"review.md"}, "SC-007": {"reference.json", "metadata.json", "review.md"},
        "SC-009": {"notice.txt", "metadata.json", "review.md"},
        "SC-011": {"notice.txt", "reference.json", "metadata.json", "review.md"},
    }
    for sid, names in expected_changes.items():
        changes = [entry for entry in ledger["artifact_changes"] if entry["scenario_id"] == sid]
        assert {entry["artifact_path"].split("/")[-1] for entry in changes} == names
        assert all(not entry["affects_event_semantics"] for entry in changes)
        assert all(sha(BENCHMARK / entry["artifact_path"]) == entry["new_sha256"] for entry in changes)
    rows = read(reports / "adjudication_readiness.json")
    assert {row["scenario_id"] for row in rows} == set(SCENARIOS)
    assert all(row["technical_review_ready"] and not row["technical_review_issues"] for row in rows)
    assert not manifest["freeze_eligible"]
    assert set(manifest["freeze_blockers"]) == set(SCENARIOS)
    assert all(len(reasons) == 1 and reasons[0].startswith("Explicit approval required")
               for reasons in manifest["freeze_blockers"].values())
    assert manifest["scenarios"]["SC-005"]["human_review"]["status"] == "INCONCLUSIVE"
    assert manifest["scenarios"]["SC-005"]["supplementary_evidence_usage"] == "EVALUATOR_RESEARCH_ONLY"
    behavior = read(reports / "expected_behavior.json")["SC-005"]
    assert "expanded" in behavior["adjudication_recommendation"]["independent_research"].lower()
    assert "independent_research" not in agent_input(SCENARIO_ROOT / "SC-005")["notice"]
