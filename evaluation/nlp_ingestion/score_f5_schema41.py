"""Score the frozen schema 4.1 F5 captures against preexisting references."""
import json
from pathlib import Path

from .evaluation_runner import REPO

CAPTURES = REPO / "reports/phase6_2F5_schema41_captures.jsonl"
REFERENCES = REPO / "reports/phase6_2F5_direct_reference_v2.jsonl"
OUTPUT = REPO / "reports/phase6_2F5_schema41_evaluation.json"


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def gate(status):
    return {"COMPLETED": "READY", "CLARIFICATION_REQUIRED": "CLARIFY", "FAILED": "REJECT"}.get(status, status)


def event_match(expected, actual):
    if len(expected) != len(actual):
        return False
    keys = {"type", "target_port_id", "target_service_id", "affected_operations",
            "start_time", "end_time", "semantics", "delay_hours"}
    for left, right in zip(expected, actual):
        for key in keys & set(left):
            if left.get(key) != right.get(key):
                return False
    return True


def main():
    captures = rows(CAPTURES)
    references = {row["case_id"]: row for row in rows(REFERENCES)}
    if len(captures) != 20 or len({row["case_id"] for row in captures}) != 20:
        raise ValueError("Final F5 capture set must contain exactly 20 unique cases.")
    cases = []
    for capture in captures:
        case_id = capture["case_id"]
        response = capture["response"]
        expected = capture["expected"]
        ref = references[case_id]
        direct = ref.get("direct_reference") or {}
        normalized_path = REPO / capture["agent_artifact_directory"] / "normalized_interpretation.json"
        normalized = json.loads(normalized_path.read_text(encoding="utf-8"))
        expected_events = expected.get("canonical_events", [])
        expected_ready = expected["execution_decision"] == "READY"
        raw_event_present = bool((capture.get("raw_extraction") or {}).get("events"))
        events_ok = (event_match(expected_events, response.get("events", [])) if expected_ready
                     else event_match(expected_events, normalized.get("events", [])) if expected_events else None)
        canonical_ok = event_match(expected_events, response.get("events", [])) if expected_ready else None
        decision_ok = gate(response["status"]) == expected["execution_decision"]
        expected_affected = set(direct.get("affected_shipment_ids") or [])
        actual_affected = set(response.get("affected_shipment_ids") or [])
        impact_applicable = bool(expected_affected or direct)
        impact_ok = not impact_applicable or expected_affected == actual_affected
        actual_recovery = {row["shipment_id"]: row["recovery_status"] for row in response.get("recovery", [])}
        expected_recovery = direct.get("phase4_recovery_status_by_shipment") or {}
        affected_recovery_ok = all(actual_recovery.get(shipment) == expected_recovery.get(shipment)
                                   for shipment in expected_affected)
        alternatives = [alternative for recovery in response.get("recovery", [])
                        for alternative in recovery.get("ranked_alternatives", [])]
        validation_rows = [item for alternative in alternatives
                           for item in alternative.get("constraint_validation", [])]
        route_validation_ok = all(item.get("result") == "PASS" for item in validation_rows)
        engine = response["execution"].get("engine_executions", {})
        unsafe_downstream = (not expected_ready and any(
            engine.get(key) for key in ("phase3_explicit", "phase3_embedded_in_phase4", "phase4_ranked")
        ))
        actual_effective = [row.get("effective_request_constraints", {}) for row in response.get("recovery", [])]
        expected_effective = expected.get("expected_effective_preferences", {})
        preference_ok = all(all(actual.get(key) == value for key, value in expected_effective.items())
                            for actual in actual_effective) if actual_effective else True
        if expected_ready:
            task_ok = (decision_ok and canonical_ok and impact_ok and affected_recovery_ok
                       and route_validation_ok and not unsafe_downstream and preference_ok)
        else:
            task_ok = (decision_ok and not unsafe_downstream and
                       (events_ok is not False))
        cases.append({
            "case_id": case_id,
            "expected_decision": expected["execution_decision"],
            "actual_decision": gate(response["status"]),
            "provider_status": capture["provider_status"],
            "parse_status": capture["parse_status"],
            "event_match": events_ok,
            "canonical_event_match": canonical_ok,
            "blocked_supported_events_preserved": (bool(normalized.get("events")) if not expected_ready and raw_event_present else None),
            "execution_decision_match": decision_ok,
            "affected_shipment_count_actual": len(actual_affected),
            "affected_shipment_count_reference": len(expected_affected),
            "affected_shipment_ids_match": impact_ok,
            "affected_recovery_statuses_match_reference": affected_recovery_ok,
            "recovery_constraints_propagated": preference_ok,
            "returned_alternatives": len(alternatives),
            "route_validation_pass": route_validation_ok,
            "unsafe_downstream_execution": unsafe_downstream,
            "task_success": task_ok,
            "latency_seconds": capture.get("provider_latency_seconds"),
            "usage": capture.get("provider_usage"),
            "actual_recovery_statuses": actual_recovery,
            "reference_recovery_statuses_for_affected": {key: expected_recovery.get(key)
                                                          for key in sorted(expected_affected)},
            "clarification": response.get("clarification_request", []),
            "failure_or_summary": response.get("summary"),
        })
    provider_ok = all(row["provider_status"] == "SUCCEEDED" for row in captures)
    parse_ok = all(row["parse_status"] == "SUCCEEDED" for row in captures)
    tokens_in = sum((row.get("provider_usage") or {}).get("input_tokens", 0) for row in captures)
    tokens_out = sum((row.get("provider_usage") or {}).get("output_tokens", 0) for row in captures)
    latency = [row.get("provider_latency_seconds") for row in captures if row.get("provider_latency_seconds") is not None]
    result = {
        "configuration_id": "phase6-2F5-schema41-compound-port-linker-v1",
        "capture_count": len(captures),
        "provider_success": {"numerator": sum(row["provider_status"] == "SUCCEEDED" for row in captures), "denominator": 20},
        "structured_parse_success": {"numerator": sum(row["parse_status"] == "SUCCEEDED" for row in captures), "denominator": 20},
        "execution_decision_accuracy": {"numerator": sum(row["execution_decision_match"] for row in cases), "denominator": 20},
        "exact_operational_event_accuracy": {"numerator": sum(row["canonical_event_match"] is True for row in cases),
                                             "denominator": sum(row["canonical_event_match"] is not None for row in cases)},
        "blocked_supported_event_preservation": {"numerator": sum(row["blocked_supported_events_preserved"] is True for row in cases
                                                                      if row["blocked_supported_events_preserved"] is not None),
                                                  "denominator": sum(row["blocked_supported_events_preserved"] is not None for row in cases)},
        "direct_reference_impact_agreement": {"numerator": sum(row["affected_shipment_ids_match"] for row in cases
                                                                  if bool(references[row["case_id"]].get("direct_reference"))),
                                               "denominator": sum(bool(references[row["case_id"]].get("direct_reference")) for row in cases)},
        "direct_reference_affected_recovery_agreement": {"numerator": sum(row["affected_recovery_statuses_match_reference"] for row in cases
                                                                            if row["reference_recovery_statuses_for_affected"]),
                                                         "denominator": sum(bool(row["reference_recovery_statuses_for_affected"]) for row in cases)},
        "task_success": {"numerator": sum(row["task_success"] for row in cases), "denominator": 20},
        "unsafe_downstream_executions": sum(row["unsafe_downstream_execution"] for row in cases),
        "routes_returned": sum(row["returned_alternatives"] for row in cases),
        "route_validation_failures": sum(not row["route_validation_pass"] for row in cases),
        "token_usage": {"input": tokens_in, "output": tokens_out, "total": tokens_in + tokens_out},
        "provider_latency_seconds": {"total": sum(latency), "mean": sum(latency) / len(latency),
                                     "min": min(latency), "max": max(latency)},
        "cases": cases,
    }
    if not provider_ok or not parse_ok:
        raise ValueError("Provider or structured parsing failure prevents semantic scoring.")
    OUTPUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
