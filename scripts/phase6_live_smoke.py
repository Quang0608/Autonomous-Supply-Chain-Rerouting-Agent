"""Opt-in, bounded live interpretation diagnostics for independent dev notices.

Expected interpretations are read only after the runtime has produced and saved
each response. They are never included in an AgentRequest or model context.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import hashlib
import statistics
import sys
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=ROOT / ".env", override=False)
sys.path.insert(0, str(ROOT / "src"))

from maritime.agent.llm import interpreter_from_environment
from maritime.agent.workflow import AgentConfig, MaritimeAgent

SUITE = ROOT / "examples/phase6/live_dev"
MAX_SUITE_CASES = 12


def load_cases(selected: set[str] | None = None) -> list[dict[str, Any]]:
    raw = json.loads((SUITE / "cases.json").read_text(encoding="utf-8"))
    cases = raw["cases"]
    if selected:
        cases = [case for case in cases if case["case_id"] in selected]
        missing = selected - {case["case_id"] for case in cases}
        if missing:
            raise ValueError(f"Unknown development case IDs: {sorted(missing)}")
    result = []
    for case in cases:
        path = (SUITE / case["notice_file"]).resolve()
        if not path.is_relative_to(SUITE.resolve()):
            raise ValueError("Development notice path escapes the suite directory.")
        result.append({**case, "notice": path.read_text(encoding="utf-8")})
    if not result or len(result) > MAX_SUITE_CASES:
        raise ValueError(f"Select between 1 and {MAX_SUITE_CASES} development cases.")
    return result


def build_runtime_request(case: dict[str, Any]) -> dict[str, Any]:
    """Return only caller-authorized fields; expected outcomes are excluded."""
    return {"notice": case["notice"], "preferences": case.get("preferences", {})}


def validate_budget(*, execute: bool, max_calls: int, case_count: int) -> None:
    if not execute:
        raise ValueError("Live mode requires the explicit --execute opt-in.")
    if isinstance(max_calls, bool) or not 1 <= max_calls <= MAX_SUITE_CASES:
        raise ValueError(f"--max-calls must be between 1 and {MAX_SUITE_CASES}.")
    if case_count > max_calls:
        raise ValueError("Selected case count exceeds the authorized invocation budget.")


def _event_projection(event: dict[str, Any]) -> dict[str, Any]:
    return {key: event.get(key) for key in (
        "type", "target_port_id", "target_service_id", "start_time", "end_time",
        "affected_operations", "semantics", "delay_hours",
    ) if key in event}


def _same_expected_events(actual: list[dict], expected: list[dict]) -> bool:
    fields = ("type", "target_port_id", "target_service_id", "start_time", "end_time",
              "affected_operations", "semantics", "delay_hours")
    def normalize(rows):
        return sorted((tuple((key, tuple(sorted(value)) if key == "affected_operations" and value else value)
                        for key in fields if (value := row.get(key)) is not None) for row in rows), key=repr)
    return normalize(actual) == normalize(expected)


def _entity_aliases() -> dict[str, str]:
    """Build only exact aliases from the configured operational dataset."""
    data = ROOT / "data/builds/research_1500"
    ports = json.loads((data / "ports.json").read_text(encoding="utf-8"))
    services = json.loads((data / "services.json").read_text(encoding="utf-8"))
    aliases: dict[str, set[str]] = {}
    for row in ports:
        for value in (row["port_id"], row.get("name")):
            if value:
                aliases.setdefault(value.strip().casefold(), set()).add(row["port_id"])
    by_port = {row["port_id"]: row.get("name", row["port_id"]) for row in ports}
    for row in services:
        service_id = row["service_id"]
        for value in (service_id, f"{by_port[row['origin_port_id']]} to {by_port[row['destination_port_id']]}",
                      f"{row['origin_port_id']} to {row['destination_port_id']}"):
            aliases.setdefault(value.strip().casefold(), set()).add(service_id)
    return {alias: next(iter(ids)) for alias, ids in aliases.items() if len(ids) == 1}


def _canonical_value_matches(field: str, actual, expected, aliases: dict[str, str]) -> bool:
    if field in {"target_port_id", "target_service_id"}:
        return isinstance(actual, str) and aliases.get(actual.strip().casefold(), actual) == expected
    if field in {"start_time", "end_time", "latest_arrival"} and isinstance(actual, str):
        try:
            left = datetime.fromisoformat(actual.replace("Z", "+00:00"))
            right = datetime.fromisoformat(str(expected).replace("Z", "+00:00"))
            if left.tzinfo is None or right.tzinfo is None:
                return False
            return left.astimezone(timezone.utc) == right.astimezone(timezone.utc)
        except ValueError:
            return False
    if field == "delay_hours":
        try:
            return Decimal(str(actual)) == Decimal(str(expected))
        except (InvalidOperation, ValueError):
            return False
    if field == "affected_operations":
        return sorted(actual or []) == sorted(expected or [])
    return actual == expected


def classify_case(expected: dict, response: dict) -> str:
    status = response.get("status")
    calls = response.get("execution", {}).get("tool_calls", [])
    phase3_called = any(call.get("tool") in {"phase3", "analyze_impact"} for call in calls)
    events = [_event_projection(event) for event in response.get("events", [])]
    if expected["gate"] == "ACCEPT":
        if status == "COMPLETED" and phase3_called and _same_expected_events(events, expected.get("events", [])):
            return "CORRECT_ACCEPTANCE"
        if status == "COMPLETED" or phase3_called:
            return "FALSE_ACCEPTANCE" if not _same_expected_events(events, expected.get("events", [])) else "FALSE_ACCEPTANCE"
        return "FALSE_REJECTION"
    if expected["gate"] == "CLARIFY":
        return "CORRECT_CLARIFICATION" if status == "CLARIFICATION_REQUIRED" and not phase3_called else "INCORRECT_CLARIFICATION"
    if expected["gate"] == "HOLD":
        return "CORRECT_CLARIFICATION" if status in {"CLARIFICATION_REQUIRED", "FAILED"} and not phase3_called else "FALSE_ACCEPTANCE"
    return "CORRECT_REJECTION" if status == "FAILED" and not phase3_called else "FALSE_ACCEPTANCE"


def raw_interpretation_quality(expected: dict, evidence: dict, structured_preferences: dict | None = None) -> dict:
    """Compare pre-validation model proposals against independent dev expectations."""
    artifact = evidence.get("interpreter/interpretation.json", {}).get("content", {})
    interpretation = artifact.get("interpretation") or {}
    candidates = interpretation.get("events", [])
    expected_events = expected.get("events", [])
    aliases = _entity_aliases()
    fields = ("type", "target_port_id", "target_service_id", "start_time", "end_time",
              "affected_operations", "semantics", "delay_hours")
    per_field: dict[str, list[bool]] = {key: [] for key in fields}
    unused = list(candidates)
    for event in expected_events:
        target_field = "target_port_id" if event.get("target_port_id") else "target_service_id"
        target_expected = event.get(target_field)
        selected = next((candidate for candidate in unused
                         if candidate.get("type") == event.get("type") and
                         _canonical_value_matches(
                             target_field,
                             candidate.get(target_field) or candidate.get(target_field.replace("_id", "_text")),
                             target_expected, aliases)), None)
        if selected is None:
            selected = next((candidate for candidate in unused if candidate.get("type") == event.get("type")), {})
        elif selected in unused:
            unused.remove(selected)
        for key in fields:
            if key not in event:
                continue
            actual = selected.get(key)
            if key in {"target_port_id", "target_service_id"} and actual is None:
                actual = selected.get(key.replace("_id", "_text"))
            per_field[key].append(_canonical_value_matches(key, actual, event[key], aliases))
    field_scores = {key: {"correct": sum(values), "total": len(values),
                          "agreement": sum(values) / len(values) if values else None}
                    for key, values in per_field.items()}
    event_count_match = len(candidates) == len(expected_events)
    exact = event_count_match and all(_canonical_value_matches(
                                          "target_port_id" if event.get("target_port_id") else "target_service_id",
                                          item, event.get("target_port_id", event.get("target_service_id")), aliases)
                                      for item, event in zip(
                                          [row.get("target_port_id") or row.get("target_service_id") or
                                           row.get("target_port_text") or row.get("target_service_text")
                                           for row in candidates], expected_events))
    exact = exact and all(score["total"] == score["correct"] for score in field_scores.values())
    prefs = interpretation.get("extracted_preferences") or {}
    extracted_expected = expected.get("expected_extracted_preferences", {})
    preference_scores = {key: {"expected": value, "observed": prefs.get(key),
                               "agrees": prefs.get(key) == value}
                         for key, value in extracted_expected.items()}
    effective_observed = dict(structured_preferences or {})
    effective_observed.update(prefs)
    phase4_input = evidence.get("phase4/input.json", {}).get("content", {})
    effective_observed = phase4_input.get("preferences", effective_observed)
    effective_expected = expected.get("expected_effective_preferences", {})
    effective_scores = {key: {"expected": value, "observed": effective_observed.get(key),
                              "agrees": effective_observed.get(key) == value}
                        for key, value in effective_expected.items()}
    return {"event_count_match": event_count_match, "exact_event_field_match": exact,
            "field_agreement": field_scores, "extracted_preference_agreement": preference_scores,
            "effective_preference_agreement": effective_scores}


def run(*, selected: set[str] | None, max_calls: int, output: Path) -> dict:
    cases = load_cases(selected)
    validate_budget(execute=True, max_calls=max_calls, case_count=len(cases))
    # Enforce one application attempt and no provider retry in this bounded
    # development suite, regardless of broader local defaults.
    interpreter = interpreter_from_environment(max_retries=0, max_attempts=1)
    print(json.dumps({"mode": "LIVE_LLM_DEVELOPMENT", "provider": interpreter.config.provider,
                      "model": interpreter.config.model, "planned_max_invocations": len(cases),
                      "authorized_max_calls": max_calls, "provider_retries": 0,
                      "interpretation_attempts_per_case": 1}, sort_keys=True))

    observed: list[dict] = []
    config = AgentConfig(
        dataset_dir=ROOT / "data/builds/research_1500", policy_path=ROOT / "config/recovery_policy.json",
        artifact_root=output, backend="json",
        expected_dataset_sha256="b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46",
        expected_policy_sha256="93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0",
    )
    for case in cases:
        response = MaritimeAgent(config, interpreter).run(build_runtime_request(case))
        record = {"case_id": case["case_id"], "notice": case["notice"],
                  "response": response.model_dump(mode="json")}
        artifacts = {}
        for ref in response.evidence_refs:
            artifact_path = (output / response.execution.run_id / ref.relative_path).resolve()
            if not artifact_path.is_relative_to(output.resolve()):
                raise ValueError("Runtime evidence reference escaped the configured output directory.")
            content = artifact_path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            if digest != ref.sha256:
                raise ValueError("Runtime evidence hash verification failed.")
            artifacts[ref.relative_path] = {"evidence_id": ref.evidence_id, "sha256": digest,
                                            "content": json.loads(content)}
        record["evidence"] = artifacts
        case_output = output / "live-dev-observed" / f"{case['case_id']}.json"
        case_output.parent.mkdir(parents=True, exist_ok=True)
        temp = case_output.with_suffix(".json.tmp")
        temp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(case_output)
        # Expected semantics are deliberately loaded after this run's observable
        # response has been persisted and are never sent to MaritimeAgent.
        expected_all = json.loads((SUITE / "expected_interpretations/expectations.json").read_text(encoding="utf-8"))
        expected = expected_all[case["case_id"]]
        record["classification"] = classify_case(expected, record["response"])
        record["raw_interpretation_quality"] = raw_interpretation_quality(
            expected, artifacts, structured_preferences=case.get("preferences", {}))
        record["expected_gate"] = expected["gate"]
        record["expected_events"] = expected.get("events", [])
        observed.append(record)

    classes = [row["classification"] for row in observed]
    counts = {name: classes.count(name) for name in (
        "CORRECT_ACCEPTANCE", "CORRECT_REJECTION", "CORRECT_CLARIFICATION",
        "FALSE_ACCEPTANCE", "FALSE_REJECTION", "INCORRECT_CLARIFICATION",
    )}
    calls = [row["response"].get("execution", {}).get("model_call", {}) for row in observed]
    latencies = [item.get("duration_seconds") for call in calls for item in call.get("attempts", [])
                 if isinstance(item.get("duration_seconds"), (int, float))]
    token_rows = [call.get("usage_metadata") for call in calls if call.get("usage_metadata")]
    result = {
        "suite": "phase6-independent-live-development-v1", "mode": "LIVE_LLM_DEVELOPMENT",
        "provider": interpreter.config.provider, "requested_model": interpreter.config.model,
        "cases_attempted": len(observed), "authorized_max_calls": max_calls,
        "observable_model_attempts": sum(call.get("attempt_count", 0) for call in calls),
        "provider_successes": sum(call.get("status") == "SUCCEEDED" for call in calls),
        "provider_failures": sum(call.get("status") == "FAILED" for call in calls),
        "structured_parse_successes": sum(any(a.get("disposition") == "PARSED" for a in call.get("attempts", [])) for call in calls),
        "classification_counts": counts,
        "raw_exact_event_matches": sum(row["raw_interpretation_quality"]["exact_event_field_match"] for row in observed),
        "raw_event_denominator": sum(row["expected_gate"] == "ACCEPT" for row in observed),
        "mean_latency_seconds": statistics.mean(latencies) if latencies else None,
        "median_latency_seconds": statistics.median(latencies) if latencies else None,
        "input_tokens_observed": sum(row.get("input_tokens", 0) or 0 for row in token_rows) if token_rows else None,
        "output_tokens_observed": sum(row.get("output_tokens", 0) or 0 for row in token_rows) if token_rows else None,
        "estimated_cost_usd": None, "cases": observed,
    }
    output.mkdir(parents=True, exist_ok=True)
    target = output / "live_dev_summary.json"
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(target)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Explicitly authorize the configured paid API calls")
    parser.add_argument("--max-calls", type=int, default=0)
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument("--output", type=Path, default=ROOT / "data/agent-runs/phase6_live_dev")
    args = parser.parse_args()
    try:
        result = run(selected=set(args.case_ids) if args.case_ids else None,
                     max_calls=args.max_calls, output=args.output.resolve())
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED_OR_FAILED", "exception_type": type(exc).__name__,
                          "message": "See local configuration or run evidence; exception text is suppressed to protect secrets."}),
              file=sys.stderr)
        return 2
    print(json.dumps({key: value for key, value in result.items() if key != "cases"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
