"""Bounded live Phase 6.3-B follow-up checks against the isolated benchmark graph."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env", override=False)
load_dotenv(ROOT / ".env.benchmark", override=True)

from maritime.agent.interpretation import MockNoticeInterpreter
from maritime.agent.llm import interpreter_from_environment
from maritime.agent.models import NoticeInterpretation
from maritime.agent.workflow import AgentConfig, MaritimeAgent


class BoundedCalls:
    def __init__(self, limit: int):
        self.limit = limit
        self.initial_calls = 0
        self.followup_calls = 0

    def take(self, kind: str):
        if self.initial_calls + self.followup_calls >= self.limit:
            raise RuntimeError("Live provider-call allocation exhausted.")
        if kind == "initial":
            self.initial_calls += 1
        else:
            self.followup_calls += 1


class BoundedNotice:
    def __init__(self, delegate, budget: BoundedCalls):
        self.delegate = delegate
        self.budget = budget
        self.config = delegate.config
        self.identity = delegate.identity
        self.mode = delegate.mode

    @property
    def last_call(self):
        return self.delegate.last_call

    def interpret(self, request):
        self.budget.take("initial")
        return self.delegate.interpret(request)


class BoundedFollowup:
    def __init__(self, delegate, budget: BoundedCalls):
        self.delegate = delegate
        self.budget = budget
        self.config = delegate.config
        self.identity = delegate.identity
        self.max_attempts = delegate.config.max_attempts

    def interpret_followup(self, context):
        self.budget.take("followup")
        return self.delegate.interpret_followup(context)


def cases() -> list[dict[str, Any]]:
    return [
        {
            "id": "one_reply_closure",
            "notice": "An active port closure is confirmed at Singapore for three days. Its start time and affected port operations are not yet known.",
            "interpretation": {"events": [{"type": "PORT_CLOSURE", "duration_value": 3,
                                             "duration_unit": "DAYS"}]},
            "replies": ["Confirmed active closure at SGSIN, departures only.", "It starts October 1, 2025 at 00:00 UTC."],
            "expected": {"port": "SGSIN", "end_time": "2025-10-04T00:00:00Z",
                         "operations": ["DEPARTURE"], "validated": True, "affected": True},
            "reference_interpretation": {"events": [{
                "type": "PORT_CLOSURE", "target_port_id": "SGSIN",
                "start_time": "2025-10-01T00:00:00Z", "end_time": "2025-10-04T00:00:00Z",
                "affected_operations": ["DEPARTURE"], "operation_scope_status": "EXPLICIT",
            }]},
        },
        {
            "id": "delay_units_and_interval",
            "notice": "Confirmed: service SVC-c3c15085c46051 is currently delayed by an unknown amount during an unknown time interval.",
            "interpretation": {"events": [{"type": "SERVICE_DELAY", "target_service_id": "SVC-c3c15085c46051",
                                             "semantics": "DEPARTURE_WINDOW"}]},
            "replies": ["Confirmed active delay: 45 minutes, from October 2, 2025 00:00 UTC until October 2, 2025 06:00 UTC."],
            "expected": {"delay_hours": 0.75, "start_time": "2025-10-02T00:00:00Z", "validated": True},
        },
        {
            "id": "two_round_context",
            "notice": "Confirmed active port closure: port code SGSIN is closed for two days; the start time and affected operation scope need clarification.",
            "interpretation": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN",
                                             "duration_value": 2, "duration_unit": "DAYS"}]},
            "replies": ["SGSIN; October 3, 2025 at 00:00 UTC.", "Arrivals and departures only."],
            "expected": {"port": "SGSIN", "end_time": "2025-10-05T00:00:00Z",
                         "operations": ["ARRIVAL", "DEPARTURE"], "start_time": "2025-10-03T00:00:00Z",
                         "validated": True},
        },
        {
            "id": "presented_candidate_confirmation",
            "notice": "A closure affects La Paz; which port is intended?",
            "interpretation": {"events": [{"type": "PORT_CLOSURE", "target_port_text": "La Paz"}]},
            "replies": ["MXLAP"],
            "expected": {"port": "MXLAP"},
        },
        {
            "id": "unsupported_followup",
            "notice": "Singapore has a closure with an unknown start and scope.",
            "interpretation": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN"}]},
            "replies": ["Also arrange an armed coast guard escort for every vessel."],
            "expected": {"stop_reason": "UNSUPPORTED_FOLLOWUP_CONDITION"},
        },
        {
            "id": "negated_disruption",
            "notice": "The operations report is inconclusive.",
            "interpretation": {"events": []},
            "replies": ["There was no active disruption."],
            "expected": {"stop_reason": "NO_AFFIRMATIVE_DISRUPTION"},
        },
        {
            "id": "known_affected_recovery",
            "notice": "Singapore departures are closed from 00:00 through 01:00 UTC on October 1, 2025.",
            "interpretation": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN",
                                             "start_time": "2025-10-01T00:00:00Z",
                                             "end_time": "2025-10-01T01:00:00Z",
                                             "affected_operations": ["DEPARTURE"]}]},
            "replies": [],
            "expected": {"port": "SGSIN", "operations": ["DEPARTURE"], "affected": True,
                         "validated": True},
        },
        {
            "id": "preference_clarification",
            "notice": "Singapore departures are closed from 00:00 to 01:00 UTC on October 4, 2025. The recovery objectives MIN_COST and EARLIEST_ETA conflict; ask which should take priority.",
            "interpretation": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN",
                                             "start_time": "2025-10-04T00:00:00Z",
                                             "end_time": "2025-10-04T01:00:00Z",
                                             "affected_operations": ["DEPARTURE"]}],
                               "ambiguous_information": [{"field": "preferences.objective",
                                   "code": "CONFLICTING_OBJECTIVES",
                                   "question": "Which recovery objective should take priority?",
                                   "candidates": [{"objective": "MIN_COST"},
                                                  {"objective": "EARLIEST_ETA"}]}]},
            "replies": ["Prioritize earliest arrival."],
            "expected": {"objective": "EARLIEST_ETA", "validated": True},
        },
    ]


def event_rows(checkpoint: dict) -> list[dict]:
    scenario = checkpoint.get("validated_scenario")
    if scenario:
        return scenario.get("events", [])
    interpretation = checkpoint.get("interpretation") or {}
    return interpretation.get("events", [])


def check_expected(case: dict, session) -> tuple[bool, list[str]]:
    expected = case["expected"]
    checkpoint = session.checkpoint or {}
    errors = []
    events = event_rows(checkpoint)
    if expected.get("validated") and not checkpoint.get("validated_scenario"):
        errors.append("accumulated request did not pass event and KG validation")
    if "stop_reason" in expected and session.stop_reason != expected["stop_reason"]:
        errors.append(f"stop reason {session.stop_reason!r} != {expected['stop_reason']!r}")
    if "port" in expected and not any(
        row.get("target_port_id") == expected["port"] for row in events
    ):
        errors.append(f"expected canonical port {expected['port']}")
    if "operations" in expected and not any(
        sorted(row.get("affected_operations") or []) == sorted(expected["operations"]) for row in events
    ):
        errors.append(f"expected operation scope {expected['operations']}")
    if "duration_hours" in expected and not any(
        row.get("duration_hours") == expected["duration_hours"]
        or (row.get("duration_value") is not None and row.get("duration_unit") == "DAYS"
            and row.get("duration_value") * 24 == expected["duration_hours"])
        for row in events
    ):
        errors.append("expected retained duration")
    if "delay_hours" in expected and not any(
        row.get("delay_hours") == expected["delay_hours"]
        or (row.get("delay_value") is not None and row.get("delay_unit") == "MINUTES"
            and row.get("delay_value") / 60 == expected["delay_hours"])
        for row in events
    ):
        errors.append(f"expected delay_hours={expected['delay_hours']}")
    if "start_time" in expected and not any(row.get("start_time") == expected["start_time"] for row in events):
        errors.append(f"expected start_time={expected['start_time']}")
    if "end_time" in expected and not any(row.get("end_time") == expected["end_time"] for row in events):
        errors.append(f"expected end_time={expected['end_time']}")
    preferences = checkpoint.get("preferences") or {}
    if hasattr(preferences, "as_dict"):
        preferences = preferences.as_dict()
    elif hasattr(preferences, "model_dump"):
        preferences = preferences.model_dump(mode="json")
    if "objective" in expected and preferences.get("objective") != expected["objective"]:
        errors.append(f"expected objective={expected['objective']}")
    if "affected" in expected:
        response = checkpoint.get("final_response") or {}
        if not response.get("affected_shipment_ids"):
            errors.append("expected at least one affected shipment")
        if not response.get("recovery"):
            errors.append("expected Phase 4 recovery records")
    return not errors, errors


def direct_reference(config: AgentConfig, case: dict, session) -> dict | None:
    """Replay reviewed canonical expectations through the frozen JSON Phase 3/4 path."""
    if not case["expected"].get("affected"):
        return None
    reference_config = AgentConfig(
        dataset_dir=config.dataset_dir, policy_path=config.policy_path,
        artifact_root=config.artifact_root / "direct_reference", backend="json",
        expected_dataset_sha256=config.expected_dataset_sha256,
        expected_policy_sha256=config.expected_policy_sha256,
    )
    expected_interpretation = NoticeInterpretation.model_validate(
        case.get("reference_interpretation", case["interpretation"])
    )
    reference = MaritimeAgent(reference_config,
        MockNoticeInterpreter(expected_interpretation)).run({"notice": case["notice"]})
    checkpoint = session.checkpoint or {}
    actual = checkpoint.get("final_response") or {}
    actual_affected = sorted(actual.get("affected_shipment_ids") or [])
    reference_affected = sorted(reference.affected_shipment_ids or [])
    actual_recovery = {row.get("shipment_id"): row.get("recovery_status")
                       for row in actual.get("recovery", [])}
    reference_recovery = {row.shipment_id: row.recovery_status for row in reference.recovery}
    return {
        "reference_status": reference.status,
        "affected_ids_match": actual_affected == reference_affected,
        "recovery_statuses_match": actual_recovery == reference_recovery,
        "actual_affected_count": len(actual_affected),
        "reference_affected_count": len(reference_affected),
        "agreement": actual_affected == reference_affected and actual_recovery == reference_recovery,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Explicitly opt in to the bounded live run")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "data/agent-runs" /
                        f"phase6_3B_live_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
    parser.add_argument("--call-budget", type=int, default=20,
                        help="Total initial plus follow-up provider-call allocation; default 20")
    args = parser.parse_args()
    if not args.execute:
        parser.error("Pass --execute to run the live LLM and Neo4j checks.")
    matrix = cases()
    expected_max_calls = 17  # 8 initial interpretations plus at most 9 planned follow-up replies.
    if len(matrix) != 8 or not expected_max_calls <= args.call_budget <= 20:
        parser.error("The matrix requires exactly eight cases and a predeclared total call budget from 17 to 20.")
    uri = os.getenv("NEO4J_BENCHMARK_URI", "bolt://127.0.0.1:7688")
    database = os.getenv("NEO4J_DATABASE", "neo4j")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    allocation = {
        "suite": "phase6_3B_live_llm_initial_and_followup_v2",
        "declared_total_provider_calls": args.call_budget,
        "planned_initial_calls_max": 8,
        "planned_followup_calls_max": 9,
        "provider_attempts_per_call": 1,
        "planned_max": expected_max_calls,
        "backend": "isolated Neo4j benchmark",
        "scenario_count": len(matrix),
        "recorded_before_execution": True,
    }
    (output / "allocation.json").write_text(json.dumps(allocation, indent=2) + "\n", encoding="utf-8")
    model = interpreter_from_environment(max_retries=0, max_attempts=1)
    budget = BoundedCalls(args.call_budget)
    notice = BoundedNotice(model, budget)
    followup = BoundedFollowup(model, budget)
    results = []
    for case in matrix:
        config = AgentConfig(
            dataset_dir=ROOT / "data/builds/research_1500",
            policy_path=ROOT / "config/recovery_policy.json",
            artifact_root=output / "evidence", backend="neo4j", neo4j_uri=uri,
            neo4j_database=database,
            session_store_path=output / "sessions.sqlite3",
            checkpoint_store_path=output / "checkpoints.sqlite3",
            expected_dataset_sha256="b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46",
            expected_policy_sha256="93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0",
            max_session_turns=5, max_controller_steps=24, max_session_tool_invocations=12,
            max_session_model_attempts=8, max_consecutive_no_progress=2,
        )
        agent = MaritimeAgent(config, notice, followup_interpreter=followup)
        session = agent.start_session({"notice": case["notice"]})
        for reply in case["replies"]:
            if budget.initial_calls + budget.followup_calls >= args.call_budget:
                break
            if session.status != "WAITING_FOR_USER":
                break
            session = agent.resume_session(session.session_id, reply)
        passed, issues = check_expected(case, session)
        reference = direct_reference(config, case, session)
        if reference is not None and not reference["agreement"]:
            passed = False
            issues.append("Neo4j Phase 3/4 results disagree with the direct frozen-data reference")
        checkpoint = session.checkpoint or {}
        response = checkpoint.get("final_response") or {}
        history = checkpoint.get("model_call_history", [])
        preferences = checkpoint.get("preferences") or {}
        if hasattr(preferences, "as_dict"):
            preferences = preferences.as_dict()
        elif hasattr(preferences, "model_dump"):
            preferences = preferences.model_dump(mode="json")
        results.append({
            "case_id": case["id"], "passed": passed, "issues": issues,
            "status": session.status, "stop_reason": session.stop_reason,
            "session_id": session.session_id, "turns": session.counters.get("turns"),
            "controller_steps": session.counters.get("controller_steps"),
            "tool_invocations": session.counters.get("tool_invocations"),
            "model_attempts_reserved": session.counters.get("model_attempts"),
            "events": event_rows(checkpoint), "preferences": preferences.get("objective"),
            "affected_shipment_count": len(response.get("affected_shipment_ids") or []),
            "recovery_record_count": len(response.get("recovery") or []),
            "direct_reference": reference,
            "model_calls": [{key: item.get(key) for key in
                             ("kind", "status", "attempt_count", "usage_metadata", "duration_seconds",
                              "actual_model", "provider_error")}
                            for item in history],
        })
    summary = {
        "suite": "phase6_3B_live_llm_initial_and_followup_v2", "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "backend": "neo4j", "endpoint": uri, "database": database,
        "expected_cases": len(matrix), "passed_cases": sum(bool(row["passed"]) for row in results),
        "failed_cases": sum(not row["passed"] for row in results),
        "initial_provider_calls": budget.initial_calls, "followup_provider_calls": budget.followup_calls,
        "total_provider_calls": budget.initial_calls + budget.followup_calls, "call_budget": args.call_budget,
        "model": model.config.model, "cases": results,
    }
    summary_path = output / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in
                      ("suite", "backend", "database", "expected_cases", "passed_cases", "failed_cases",
                       "initial_provider_calls", "followup_provider_calls", "total_provider_calls",
                       "call_budget", "model")}, indent=2))
    for row in results:
        print(json.dumps({key: row[key] for key in ("case_id", "passed", "status", "stop_reason", "issues")}))
    print(f"summary={summary_path}")
    return 0 if not summary["failed_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
