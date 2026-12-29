"""Three-session, call-bounded Phase 6.3C LLM + Neo4j development canary."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env", override=False)
load_dotenv(ROOT / ".env.benchmark", override=True)

from maritime.agent.investigation import PLANNER_PROMPT_SHA256, PLANNER_SCHEMA_SHA256
from maritime.agent.interpretation import MockNoticeInterpreter
from maritime.agent.llm import interpreter_from_environment
from maritime.agent.models import NoticeInterpretation
from maritime.agent.workflow import AgentConfig, MaritimeAgent

DATASET = ROOT / "data/builds/research_1500"
POLICY = ROOT / "config/recovery_policy.json"
DATASET_SHA256 = "b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46"
POLICY_SHA256 = "93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0"


class CallBudget:
    def __init__(self, limit: int, ledger: Path):
        self.limit, self.used, self.ledger = limit, 0, ledger

    def take(self, case_id: str, kind: str):
        if self.used >= self.limit:
            raise RuntimeError("Predeclared Phase 6.3C call allocation exhausted")
        self.used += 1
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"ordinal": self.used, "case_id": case_id, "kind": kind}) + "\n")


class BoundedChain:
    def __init__(self, delegate, budget: CallBudget, case_id: str, kind: str):
        self.delegate, self.budget, self.case_id, self.kind = delegate, budget, case_id, kind

    def invoke(self, *args, **kwargs):
        self.budget.take(self.case_id, self.kind)
        return self.delegate.invoke(*args, **kwargs)


class BoundedModel:
    def __init__(self, delegate, budget: CallBudget, case_id: str):
        self.delegate, self.budget, self.case_id = delegate, budget, case_id

    def with_structured_output(self, *args, **kwargs):
        return BoundedChain(self.delegate.with_structured_output(*args, **kwargs), self.budget,
                            self.case_id, "PLANNER")


CASES = [
    {"id": "requested_route_inspection", "notice":
     "Active disruption: port SGSIN is closed to departures from 00:00 UTC through 01:00 UTC on October 1, 2025.",
     "investigation_request": "Inspect impacted shipments' existing route legs and summarize their graph relationships.",
     "canonical": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN",
       "start_time": "2025-10-01T00:00:00Z", "end_time": "2025-10-01T01:00:00Z",
       "affected_operations": ["DEPARTURE"], "operation_scope_status": "EXPLICIT"}]},
     "preferences": {"latest_arrival": "2025-10-01T00:00:00Z"},
     "expected_affected": True, "expected_tool": "inspect_shipment_route"},
    {"id": "requested_connection_inspection", "notice":
     "Active disruption: port SGSIN is closed to departures from 00:00 UTC through 01:00 UTC on October 1, 2025.",
     "investigation_request": "List the existing modeled outbound service connections at SGSIN.",
     "canonical": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN",
       "start_time": "2025-10-01T00:00:00Z", "end_time": "2025-10-01T01:00:00Z",
       "affected_operations": ["DEPARTURE"], "operation_scope_status": "EXPLICIT"}]},
     "expected_affected": True, "expected_tool": "inspect_connected_services"},
    {"id": "no_impact", "notice":
     "Active disruption: port SGSIN is closed to departures from 00:00 UTC through 01:00 UTC on January 1, 2040.",
     "canonical": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "SGSIN",
       "start_time": "2040-01-01T00:00:00Z", "end_time": "2040-01-01T01:00:00Z",
       "affected_operations": ["DEPARTURE"], "operation_scope_status": "EXPLICIT"}]},
     "expected_affected": False},
]


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--call-budget", type=int, default=21)
    parser.add_argument("--case-id", choices=[case["id"] for case in CASES], action="append")
    parser.add_argument("--output", type=Path, default=ROOT / "data/agent-runs" /
                        f"phase6_3C_canary_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
    args = parser.parse_args()
    if not args.execute:
        parser.error("Pass --execute to run the real LLM and isolated Neo4j canary")
    matrix = [case for case in CASES if not args.case_id or case["id"] in args.case_id]
    if not len(matrix) <= args.call_budget <= 9 * len(matrix):
        parser.error("Each selected session is capped at one extraction plus eight planner calls")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    ledger = output / "invocation_ledger.jsonl"
    budget = CallBudget(args.call_budget, ledger)
    model_config = interpreter_from_environment(max_retries=0, max_attempts=1)
    uri = os.getenv("NEO4J_BENCHMARK_URI", "bolt://127.0.0.1:7688")
    database = os.getenv("NEO4J_DATABASE", "neo4j")
    allocation = {
        "suite": "phase6_3C_live_canary_v1", "recorded_before_execution": True,
        "call_budget": args.call_budget, "planned_max": 9 * len(matrix),
        "sessions": [{"case_id": case["id"], "initial_max": 1, "planner_max": 8} for case in matrix],
        "sdk_retries": 0, "backend": "isolated Neo4j", "model": model_config.config.model,
        "planner_prompt_sha256": PLANNER_PROMPT_SHA256, "planner_schema_sha256": PLANNER_SCHEMA_SHA256,
        "dataset_sha256": DATASET_SHA256, "policy_sha256": POLICY_SHA256,
    }
    (output / "allocation.json").write_text(json.dumps(allocation, indent=2) + "\n", encoding="utf-8")
    results = []
    for case in matrix:
        model = interpreter_from_environment(max_retries=0, max_attempts=1)
        model._chain = BoundedChain(model._chain, budget, case["id"], "INITIAL")
        model._model = BoundedModel(model._model, budget, case["id"])
        config = AgentConfig(
            dataset_dir=DATASET, policy_path=POLICY, artifact_root=output / "evidence" / case["id"],
            backend="neo4j", execution_mode="kg_grounded", neo4j_uri=uri, neo4j_database=database,
            expected_dataset_sha256=DATASET_SHA256, expected_policy_sha256=POLICY_SHA256,
            max_session_model_attempts=8, max_planner_attempts=8, max_kg_investigations=4,
            max_session_tool_invocations=12,
        )
        agent = MaritimeAgent(config, model)
        request = {"notice": case["notice"], "preferences": case.get("preferences", {})}
        if case.get("investigation_request"):
            request["investigation_request"] = case["investigation_request"]
        try:
            session = agent.start_session(request)
        except Exception:
            (output / f"{case['id']}_failure.json").write_text(json.dumps({
                "case_id": case["id"], "traceback": __import__("traceback").format_exc(),
            }, indent=2) + "\n", encoding="utf-8")
            raise
        reference_config = AgentConfig(dataset_dir=DATASET, policy_path=POLICY,
                                       artifact_root=output / "direct_reference" / case["id"], backend="json",
                                       expected_dataset_sha256=DATASET_SHA256,
                                       expected_policy_sha256=POLICY_SHA256)
        reference = MaritimeAgent(reference_config, MockNoticeInterpreter(
            NoticeInterpretation.model_validate(case["canonical"]))).run(request)
        checkpoint = session.checkpoint or {}
        response = checkpoint.get("final_response") or {}
        events = checkpoint.get("validated_scenario")
        if hasattr(events, "model_dump"):
            events = events.model_dump(mode="json")
        affected = len(response.get("affected_shipment_ids") or [])
        actual_ids = sorted(response.get("affected_shipment_ids") or [])
        reference_ids = sorted(reference.affected_shipment_ids or [])
        actual_statuses = {row.get("shipment_id"): row.get("recovery_status") for row in response.get("recovery", [])}
        reference_statuses = {row.shipment_id: row.recovery_status for row in reference.recovery}
        parity = actual_ids == reference_ids and actual_statuses == reference_statuses
        selected_tools = [row.get("tool_name") for row in checkpoint.get("investigation_trace", [])
                          if row.get("action") == "INVESTIGATE_KG"]
        passed = (response.get("status") == "COMPLETED"
                  and bool(events)
                  and bool(affected) == case["expected_affected"] and parity
                  and (case.get("expected_tool") is None or case["expected_tool"] in selected_tools))
        result = {"case_id": case["id"], "passed": passed, "session_status": session.status,
                  "stop_reason": session.stop_reason, "affected_shipment_count": affected,
                  "direct_reference": {"affected_ids_match": actual_ids == reference_ids,
                                       "recovery_statuses_match": actual_statuses == reference_statuses},
                  "selected_investigation_tools": selected_tools,
                  "event": events, "planner_trace": checkpoint.get("investigation_trace", []),
                  "observations": checkpoint.get("investigation_observations", []),
                  "final_response": response, "session_counters": session.counters}
        (output / f"{case['id']}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
        results.append(result)
        print(json.dumps({"case_id": case["id"], "passed": passed, "status": session.status,
                          "affected": affected, "actions": [row.get("action") for row in result["planner_trace"]]}))
    summary = {"suite": "phase6_3C_live_canary_v1", "backend": "neo4j", "database": database,
               "model": model_config.config.model, "call_budget": args.call_budget, "provider_calls": budget.used,
               "passed_cases": sum(row["passed"] for row in results), "total_cases": len(results),
               "cases": [{key: row[key] for key in ("case_id", "passed", "session_status",
                         "affected_shipment_count")} for row in results]}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"summary={output / 'summary.json'}")
    return 0 if summary["passed_cases"] == summary["total_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
