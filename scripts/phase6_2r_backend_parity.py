"""Run one identical mock-interpreter agent case against JSON and Neo4j backends."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maritime.agent.interpretation import MockNoticeInterpreter
from maritime.agent.models import NoticeInterpretation
from maritime.agent.workflow import AgentConfig, MaritimeAgent

DATASET = ROOT / "data/builds/research_1500"
POLICY = ROOT / "config/recovery_policy.json"
DATASET_SHA = "b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46"
POLICY_SHA = "93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0"
ARTIFACT_ROOT = ROOT / "data/agent-runs/phase6_2r_parity"
_RUNTIME_FIELDS = {"event_id", "scenario_id", "run_id", "request_id", "evidence_id", "tool_call_id",
                   "repository_backend", "backend", "repository_transaction"}


def load_local_neo4j_password() -> None:
    """Load only the local Neo4j password without ever echoing it."""
    if os.getenv("NEO4J_BENCHMARK_PASSWORD"):
        return
    env_file = ROOT / ".env.benchmark"
    if not env_file.is_file():
        raise RuntimeError("NEO4J_BENCHMARK_PASSWORD is unset and .env.benchmark is unavailable.")
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("NEO4J_BENCHMARK_PASSWORD="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            if value:
                os.environ["NEO4J_BENCHMARK_PASSWORD"] = value
                return
    raise RuntimeError(".env.benchmark does not define NEO4J_BENCHMARK_PASSWORD.")


def semantic(response):
    summary = summarize(response)
    # Evidence IDs, event IDs, alternative IDs, wall-clock telemetry and the
    # backend-specific Phase 3 investigation strategy are execution metadata.
    # Compare the deterministic operational semantics and returned itineraries.
    summary["impacts"] = [
        {key: value for key, value in row.items() if key != "causes"}
        | {"causes": [{key: value for key, value in cause.items() if key != "event_id"}
                      for cause in row["causes"]]}
        for row in summary["impacts"]
    ]
    summary["recovery"] = [{
        key: value for key, value in row.items()
        if key not in {"ranked_alternatives"}
    } | {"ranked_alternatives": [
        {key: value for key, value in alt.items() if key != "alternative_id"}
        for alt in row["ranked_alternatives"]
    ]} for row in summary["recovery"]]
    return canonicalize({
        "status": response.status,
        "events": summary["events"],
        "affected_shipment_ids": response.affected_shipment_ids,
        "impacts": summary["impacts"],
        "recovery": summary["recovery"],
        "impact_summary": response.impact_summary,
        "recovery_summary": response.recovery_summary,
    })


def canonicalize(value):
    if isinstance(value, dict):
        return {key: canonicalize(item) for key, item in value.items() if key not in _RUNTIME_FIELDS}
    if isinstance(value, list):
        return [canonicalize(item) for item in value]
    return value


def summarize(response):
    return {
        "execution_status": response.status,
        "events": [event.model_dump(mode="json", exclude={"event_id"}) for event in response.events],
        "affected_shipment_ids": response.affected_shipment_ids,
        "impacts": [{
            "shipment_id": item.shipment_id, "plan_id": item.plan_id,
            "directly_affected": item.directly_affected, "indirectly_affected": item.indirectly_affected,
            "direct_leg_ids": item.direct_leg_ids, "indirect_leg_ids": item.indirect_leg_ids,
            "fixed_plan_status": item.fixed_plan_status,
            "causes": canonicalize(item.causes),
        } for item in response.impacts],
        "recovery": [{
            "shipment_id": row.shipment_id, "decision": row.decision,
            "recovery_status": row.recovery_status, "legacy_recovery_status": row.legacy_recovery_status,
            "reason_code": row.reason_code, "reason": row.reason,
            "ranking_objective": row.ranking_objective,
            "effective_request_constraints": canonicalize(row.effective_request_constraints),
            "search_completeness_status": row.search_completeness_status,
            "search_diagnostics": canonicalize(row.search_diagnostics),
            "ranked_alternatives": [{
                key: canonicalize(alt.get(key)) for key in (
                    "rank", "alternative_id", "final_eta", "hard_deadline",
                    "full_revised_modeled_cost_usd", "additional_cost_vs_original_usd",
                    "ordered_service_ids", "ordered_port_sequence", "replacement_leg_count",
                    "replacement_transfer_count", "constraint_validation",
                ) if key in alt
            } for alt in row.ranked_alternatives],
        } for row in response.recovery],
    }


def differences(left, right, prefix=""):
    if isinstance(left, dict) and isinstance(right, dict):
        result = []
        for key in sorted(set(left) | set(right)):
            path = f"{prefix}/{key}"
            if key not in left or key not in right:
                result.append({"path": path, "json": left.get(key), "neo4j": right.get(key)})
            else:
                result.extend(differences(left[key], right[key], path))
        return result
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return [{"path": prefix, "json_count": len(left), "neo4j_count": len(right)}]
        result = []
        for index, (a, b) in enumerate(zip(left, right)):
            result.extend(differences(a, b, f"{prefix}/{index}"))
        return result
    return [] if left == right else [{"path": prefix, "json": left, "neo4j": right}]


def run_backend(backend: str, interpretation: NoticeInterpretation, notice: str, preferences: dict):
    config = AgentConfig(
        dataset_dir=DATASET, policy_path=POLICY,
        artifact_root=ARTIFACT_ROOT / backend, backend=backend,
        expected_dataset_sha256=DATASET_SHA, expected_policy_sha256=POLICY_SHA,
    )
    result = MaritimeAgent(config, MockNoticeInterpreter(interpretation)).run({
        "notice": notice,
        "preferences": preferences,
    })
    evidence = {ref.tool: {"id": ref.evidence_id, "sha256": ref.sha256}
                for ref in result.evidence_refs if ref.tool in {"phase3", "phase4"}}
    return result, evidence


def main() -> int:
    load_local_neo4j_password()
    base_event = {
        "type": "PORT_CLOSURE", "target_port_id": "VNSGN",
        "start_time": "2025-09-23T00:00:00Z", "end_time": "2025-09-25T00:00:00Z",
        "affected_operations": ["DEPARTURE"],
    }
    matrix = [
        {"case_id": "departure_closure_earliest_eta", "events": [base_event],
         "preferences": {"objective": "EARLIEST_ETA", "top_k": 3},
         "notice": "Development parity case: VNSGN port departures are closed from 2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z."},
        {"case_id": "departure_closure_min_cost", "events": [base_event],
         "preferences": {"objective": "MIN_COST", "top_k": 3},
         "notice": "Development parity case: VNSGN port departures are closed from 2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z."},
        {"case_id": "departure_closure_min_legs", "events": [base_event],
         "preferences": {"objective": "MIN_LEGS", "top_k": 3},
         "notice": "Development parity case: VNSGN port departures are closed from 2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z."},
        {"case_id": "verified_zero_impact", "events": [{
            "type": "PORT_CLOSURE", "target_port_id": "AEABU",
            "start_time": "2025-09-23T00:00:00Z", "end_time": "2025-09-25T00:00:00Z",
            "affected_operations": ["ARRIVAL"],
         }], "preferences": {"objective": "EARLIEST_ETA"},
         "notice": "Development parity case: port AEABU arrivals are closed from 2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z."},
        {"case_id": "compound_delay_and_arrival_closure", "events": [
            {"type": "SERVICE_DELAY", "target_service_id": "SVC-c3c15085c46051",
             "start_time": "2025-09-23T00:00:00Z", "end_time": "2025-09-25T00:00:00Z",
             "semantics": "DEPARTURE_WINDOW", "delay_hours": 2.0},
            {"type": "PORT_CLOSURE", "target_port_id": "VNSGN",
             "start_time": "2025-09-26T00:00:00Z", "end_time": "2025-09-27T00:00:00Z",
             "affected_operations": ["ARRIVAL"]},
         ], "preferences": {"objective": "MIN_COST", "top_k": 3},
         "notice": "Development parity case: service SVC-c3c15085c46051 departures are delayed two hours during 2025-09-23T00:00:00Z to 2025-09-25T00:00:00Z, and VNSGN arrivals are closed from 2025-09-26T00:00:00Z until 2025-09-27T00:00:00Z."},
    ]
    rows = []
    for case in matrix:
        interpretation = NoticeInterpretation(events=case["events"])
        json_result, json_evidence = run_backend("json", interpretation, case["notice"], case["preferences"])
        neo4j_result, neo4j_evidence = run_backend("neo4j", interpretation, case["notice"], case["preferences"])
        semantic_diff = differences(semantic(json_result), semantic(neo4j_result))
        rows.append({
            "case_id": case["case_id"], "result": "PASS" if not semantic_diff else "MISMATCH",
            "scenario": {"events": case["events"], "preferences": case["preferences"]},
            "json": {"run_id": json_result.execution.run_id, "status": json_result.status,
                     "evidence": json_evidence, "semantic": summarize(json_result)},
            "neo4j": {"run_id": neo4j_result.execution.run_id, "status": neo4j_result.status,
                      "evidence": neo4j_evidence, "semantic": summarize(neo4j_result)},
            "semantic_diff": semantic_diff,
        })
    report = {
        "result": "PASS" if all(row["result"] == "PASS" for row in rows) else "MISMATCH",
        "dataset_manifest_sha256": DATASET_SHA,
        "recovery_policy_sha256": POLICY_SHA,
        "coverage": {"case_count": len(rows), "objectives": ["EARLIEST_ETA", "MIN_COST", "MIN_LEGS"],
                     "cases": [row["case_id"] for row in rows]},
        "cases": rows,
        "prior_single_case_parity": "Previously verified VNSGN departure closure under EARLIEST_ETA; retained as first matrix case.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    if report["result"] == "PASS":
        (ROOT / "docs/phase6_2_neo4j_json_parity.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
