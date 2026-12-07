"""Opt-in, bounded live interpretation diagnostics for independent dev notices.

Expected interpretations are read only after the runtime has produced and saved
each response. They are never included in an AgentRequest or model context.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import hashlib
import statistics
import sys
from itertools import permutations
from uuid import uuid4
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=ROOT / ".env", override=False)
sys.path.insert(0, str(ROOT / "src"))

from maritime.agent.llm import interpreter_from_environment
from maritime.agent.evidence import Artifact
from maritime.agent.workflow import AgentConfig, MaritimeAgent

SUITE = ROOT / "examples/phase6/live_dev"
MAX_SUITE_CASES = 12
MAX_CUMULATIVE_CALLS = 32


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
    if len(actual) != len(expected):
        return False
    def matches(left, right):
        return all(
            _canonical_value_matches(key, left.get(key), right.get(key), _entity_aliases())
            for key in fields if key in right
        )
    # The suite is deliberately small. Permutation matching is exact, order independent,
    # and guarantees every candidate is consumed at most once.
    return any(all(matches(actual[i], expected[j]) for i, j in enumerate(order))
               for order in permutations(range(len(expected))))


def _entity_aliases() -> dict[str, str]:
    """Build only exact aliases from the configured operational dataset."""
    data = ROOT / "data/builds/research_1500"
    ports = json.loads((data / "ports.json").read_text(encoding="utf-8"))
    services = json.loads((data / "services.json").read_text(encoding="utf-8"))
    aliases: dict[str, set[str]] = {}
    for row in ports:
        for value in (row["port_id"], row.get("name"), f"Port {row['port_id']}",
                      f"Port {row.get('name', '')}"):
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
    errors = response.get("errors", [])
    telemetry = response.get("execution", {}).get("model_call", {})
    if telemetry.get("status") == "FAILED":
        if telemetry.get("provider_error"):
            return "PROVIDER_ERROR"
        attempts = telemetry.get("attempts", [])
        if any(a.get("parsing_error") or a.get("disposition") in {"FAILED", "SCHEMA_INVALID"} for a in attempts):
            return "PARSING_FAILURE"
    if errors:
        return "DOWNSTREAM_EXECUTION_FAILURE" if phase3_called or any(
            error.get("stage") in {"analyze_impact", "compute_recovery", "finalize_response"}
            for error in errors
        ) else "SEMANTIC_REJECTION"
    if expected["gate"] == "ACCEPT":
        if status == "COMPLETED" and phase3_called:
            return "CORRECT_ACCEPTANCE" if _same_expected_events(events, expected.get("events", [])) else "FALSE_ACCEPTANCE"
        if status == "CLARIFICATION_REQUIRED":
            return "FALSE_REJECTION"
        return "FALSE_REJECTION"
    if expected["gate"] == "CLARIFY":
        return "CORRECT_CLARIFICATION" if status == "CLARIFICATION_REQUIRED" and not phase3_called else "INCORRECT_CLARIFICATION"
    if expected["gate"] == "HOLD":
        return "CORRECT_CLARIFICATION" if status == "CLARIFICATION_REQUIRED" and not phase3_called else "FALSE_ACCEPTANCE"
    return "CORRECT_REJECTION" if status == "FAILED" and not phase3_called else "FALSE_ACCEPTANCE"


def raw_interpretation_quality(expected: dict, evidence: dict, structured_preferences: dict | None = None) -> dict:
    """Compare pre-validation model proposals against independent dev expectations."""
    artifact = evidence.get(Artifact.INTERPRETATION.value[1], {}).get("content", {})
    interpretation = artifact.get("interpretation") or {}
    candidates = interpretation.get("events", [])
    expected_events = expected.get("events", [])
    aliases = _entity_aliases()
    fields = ("type", "target_port_id", "target_service_id", "start_time", "end_time",
              "affected_operations", "semantics", "delay_hours")
    per_field: dict[str, list[bool]] = {key: [] for key in fields}
    if len(candidates) == len(expected_events):
        choices = [order for order in permutations(candidates)
                   if all(candidate.get("type") == event.get("type") for candidate, event in zip(order, expected_events))]
        def score(order):
            return sum(_canonical_value_matches(
                key,
                candidate.get(key) if candidate.get(key) is not None else candidate.get(key.replace("_id", "_text")),
                event.get(key), aliases,
            ) for candidate, event in zip(order, expected_events) for key in fields if key in event)
        pairings = max(choices, key=score) if choices else [None] * len(expected_events)
    else:
        pairings = [None] * len(expected_events)
    for event, selected in zip(expected_events, pairings):
        selected = selected or {}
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
    exact = event_count_match and all(
        value["correct"] == value["total"] for value in field_scores.values() if value["total"]
    ) and bool(expected_events)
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
            "exact_event_eligible": bool(expected_events),
            "field_agreement": field_scores, "extracted_preference_agreement": preference_scores,
            "effective_preference_agreement": effective_scores}


def verify_downstream_against_direct(case: dict, expected: dict, response: dict,
                                     evidence: dict) -> dict:
    """Replay independently expected canonical events through Phase 3 and Phase 4."""
    if expected.get("gate") != "ACCEPT" or response.get("status") != "COMPLETED":
        return {"impact": None, "recovery": None, "reason": "case is not an accepted completion"}
    from maritime.phase3 import analyze as phase3_analyze
    from maritime.phase4 import policy_at, recover_ranked
    from maritime.recovery_preferences import RecoveryPreferences

    expected_events = expected.get("events", [])
    actual_events = response.get("events", [])
    if len(expected_events) != len(actual_events):
        return {"impact": False, "recovery": False, "reason": "canonical event count mismatch"}
    aliases = _entity_aliases()
    matchings = []
    for order in permutations(range(len(expected_events))):
        okay = True
        for actual_index, expected_index in enumerate(order):
            actual, wanted = actual_events[actual_index], expected_events[expected_index]
            if any(not _canonical_value_matches(key, actual.get(key), value, aliases)
                   for key, value in wanted.items()):
                okay = False
                break
        if okay:
            matchings.append(order)
    if not matchings:
        return {"impact": False, "recovery": False, "reason": "canonical event mismatch"}

    phase3_input = evidence.get("phase3/input.json", {}).get("content", {})
    scenario_source = phase3_input.get("scenario", {})
    scenario_id = scenario_source.get("scenario_id")
    if not scenario_id:
        return {"impact": False, "recovery": False, "reason": "missing Phase 3 scenario identity"}
    chosen = matchings[0]
    independent_events = []
    for actual_index, expected_index in enumerate(chosen):
        event = dict(expected_events[expected_index])
        event["event_id"] = actual_events[actual_index]["event_id"]
        independent_events.append(event)
    independent_scenario = {"schema_version": "1.0", "scenario_id": scenario_id,
                            "events": independent_events}

    dataset = ROOT / "data/builds/research_1500"
    scenario_result, impacts, no_recovery, report = phase3_analyze(
        dataset, independent_scenario, investigation="full")
    phase3_result = {"scenario": scenario_result, "impacts": impacts,
                     "no_recovery": no_recovery, "report": report}
    phase3_runtime = evidence.get("phase3/output.json", {}).get("content")
    impact_correct = phase3_runtime is not None and phase3_result == phase3_runtime
    if not impacts:
        return {"impact": impact_correct, "recovery": None,
                "reason": "Phase 3 found no affected shipments; Phase 4 was correctly skipped.",
                "phase3_scenario_match": (phase3_runtime or {}).get("scenario") == independent_scenario}
    phase4_input = evidence.get("phase4/input.json", {}).get("content", {})
    expected_preferences = dict(case.get("preferences", {}))
    expected_preferences.update(expected.get("expected_effective_preferences", {}))
    expected_preferences.update(expected.get("expected_extracted_preferences", {}))
    preferences = RecoveryPreferences.from_mapping(expected_preferences)
    phase4_runtime = evidence.get("phase4/output.json", {}).get("content")
    policy = policy_at(ROOT / "config/recovery_policy.json")
    phase4_result = recover_ranked(dataset, independent_scenario, policy, preferences=preferences)
    recovery_correct = (
        phase4_runtime is not None
        and phase4_input.get("scenario") == independent_scenario
        and phase4_input.get("preferences") == preferences.as_dict()
        and phase4_result == phase4_runtime
    )
    return {"impact": impact_correct, "recovery": recovery_correct,
            "direct_expected_preferences": preferences.as_dict(),
            "phase3_scenario_match": (phase3_runtime or {}).get("scenario") == independent_scenario,
            "phase4_preferences_match": phase4_input.get("preferences") == preferences.as_dict()}


def _preflight_backend(backend: str) -> None:
    if backend not in {"json", "neo4j"}:
        raise ValueError("--backend must be json or neo4j.")
    if backend == "neo4j":
        load_dotenv(dotenv_path=ROOT / ".env.benchmark", override=False)
        if not os.getenv("NEO4J_BENCHMARK_PASSWORD"):
            raise ValueError("Neo4j password is not configured in the local environment.")
        from maritime.repository import open_maritime_repository
        repository = open_maritime_repository(
            "neo4j", ROOT / "data/builds/research_1500",
            uri=os.getenv("NEO4J_BENCHMARK_URI"), database=os.getenv("NEO4J_DATABASE"),
            parity_report_path=ROOT / "data/benchmark-results/neo4j_research_1500_parity.json",
        )
        repository.close()


def run(*, selected: set[str] | None, max_calls: int, output: Path,
        backend: str = "json") -> dict:
    cases = load_cases(selected)
    validate_budget(execute=True, max_calls=max_calls, case_count=len(cases))
    _preflight_backend(backend)
    # Enforce one application attempt and no provider retry in this bounded
    # development suite, regardless of broader local defaults.
    # Hard-cap live verification regardless of broader .env defaults.
    os.environ["AGENT_LLM_MAX_OUTPUT_TOKENS"] = "4000"
    os.environ["AGENT_LLM_TRACING"] = "false"
    interpreter = interpreter_from_environment(max_retries=0, max_attempts=1)
    if interpreter.config.max_output_tokens != 4000 or interpreter.config.tracing:
        raise ValueError("Live verification requires 4,000 output tokens and disabled external tracing.")
    ledger_path = output / "live_dev_invocation_budget.json"
    output.mkdir(parents=True, exist_ok=True)
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {"reserved_calls": 0}
    if ledger["reserved_calls"] + len(cases) > MAX_CUMULATIVE_CALLS:
        raise ValueError(f"Cumulative live invocation budget of {MAX_CUMULATIVE_CALLS} would be exceeded.")
    print(json.dumps({"mode": "LIVE_LLM_DEVELOPMENT", "provider": interpreter.config.provider,
                      "model": interpreter.config.model, "planned_max_invocations": len(cases),
                      "authorized_max_calls": max_calls, "provider_retries": 0,
                      "interpretation_attempts_per_case": 1}, sort_keys=True))

    observed: list[dict] = []
    config = AgentConfig(
        dataset_dir=ROOT / "data/builds/research_1500", policy_path=ROOT / "config/recovery_policy.json",
        artifact_root=output, backend=backend,
        expected_dataset_sha256="b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46",
        expected_policy_sha256="93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0",
    )
    for case in cases:
        # Reserve one bounded attempt before entering the model-backed graph.
        ledger["reserved_calls"] += 1
        temp_ledger = ledger_path.with_suffix(".json.tmp")
        temp_ledger.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
        temp_ledger.replace(ledger_path)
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
        run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        case_output = output / "live-dev-observed" / f"{run_stamp}-{uuid4().hex[:8]}-{case['case_id']}.json"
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
        record["correctness"] = {
            "interpretation": record["raw_interpretation_quality"].get("exact_event_field_match"),
            "execution_gate": record["classification"],
            "gate_correct": (
                (expected["gate"] == "ACCEPT" and record["classification"] == "CORRECT_ACCEPTANCE")
                or (expected["gate"] in {"CLARIFY", "HOLD"}
                    and record["classification"] == "CORRECT_CLARIFICATION")
                or (expected["gate"] == "REJECT" and record["classification"] in
                    {"CORRECT_REJECTION", "SEMANTIC_REJECTION"} and record["response"]["status"] == "FAILED")
            ),
            "effective_preferences": all(row["agrees"] for row in record["raw_interpretation_quality"]["effective_preference_agreement"].values()),
            **verify_downstream_against_direct(case, expected, record["response"], artifacts),
        }
        observed.append(record)
        telemetry = record["response"].get("execution", {}).get("model_call", {})
        provider_error = telemetry.get("provider_error") or ""
        provider_error_code = telemetry.get("provider_error_code") or ""
        fatal_provider_error = provider_error + " " + provider_error_code
        status_code = next((a.get("provider_error_code") for a in telemetry.get("attempts", [])
                            if isinstance(a.get("provider_error_code"), int)), None)
        if ((fatal_provider_error and any(token in fatal_provider_error.casefold() for token in
                ("authentication", "permission", "notfound", "modelnotfound", "unsupported")))
                or status_code in {401, 403, 404}):
            print(json.dumps({"status": "EARLY_STOP", "case_id": case["case_id"],
                              "reason": "authentication, permission, or unsupported-model provider error"}))
            break

    classes = [row["classification"] for row in observed]
    counts = {name: classes.count(name) for name in (
        "CORRECT_ACCEPTANCE", "CORRECT_REJECTION", "CORRECT_CLARIFICATION",
        "FALSE_ACCEPTANCE", "FALSE_REJECTION", "INCORRECT_CLARIFICATION", "PROVIDER_ERROR",
        "PARSING_FAILURE", "SEMANTIC_REJECTION", "DOWNSTREAM_EXECUTION_FAILURE",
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
        "provider_successes": sum(any(a.get("raw_response") is not None and not a.get("provider_error")
                                       for a in call.get("attempts", [])) for call in calls),
        "provider_failures": sum(any(a.get("provider_error") for a in call.get("attempts", [])) for call in calls),
        "structured_parse_successes": sum(any(a.get("disposition") == "PARSED" for a in call.get("attempts", [])) for call in calls),
        "classification_counts": counts,
        "raw_exact_event_matches": sum(bool(row["raw_interpretation_quality"]["exact_event_field_match"]) for row in observed if row["raw_interpretation_quality"]["exact_event_eligible"]),
        "raw_event_denominator": sum(row["raw_interpretation_quality"]["exact_event_eligible"] for row in observed),
        "clarification_accuracy": {"correct": sum(row["classification"] == "CORRECT_CLARIFICATION" for row in observed if row["expected_gate"] in {"CLARIFY", "HOLD"}), "total": sum(row["expected_gate"] in {"CLARIFY", "HOLD"} for row in observed)},
        "rejection_accuracy": {"correct": sum(row["correctness"]["gate_correct"] for row in observed if row["expected_gate"] == "REJECT"), "total": sum(row["expected_gate"] == "REJECT" for row in observed)},
        "acceptance_accuracy": {"correct": sum(row["correctness"]["gate_correct"] for row in observed if row["expected_gate"] == "ACCEPT"), "total": sum(row["expected_gate"] == "ACCEPT" for row in observed)},
        "false_acceptances": sum(row["classification"] == "FALSE_ACCEPTANCE" for row in observed),
        "false_rejections": sum(row["expected_gate"] == "ACCEPT" and not row["correctness"]["gate_correct"] for row in observed),
        "mean_latency_seconds": statistics.mean(latencies) if latencies else None,
        "median_latency_seconds": statistics.median(latencies) if latencies else None,
        "input_tokens_observed": sum(row.get("input_tokens", 0) or 0 for row in token_rows) if token_rows else None,
        "output_tokens_observed": sum(row.get("output_tokens", 0) or 0 for row in token_rows) if token_rows else None,
        "estimated_cost_usd": None, "cases": observed,
    }
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"live_dev_summary-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4().hex[:8]}.json"
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(target)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Explicitly authorize the configured paid API calls")
    parser.add_argument("--max-calls", type=int, default=0)
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument("--backend", choices=("json", "neo4j"), default="json")
    parser.add_argument("--output", type=Path, default=ROOT / "data/agent-runs/phase6_live_dev")
    args = parser.parse_args()
    try:
        result = run(selected=set(args.case_ids) if args.case_ids else None,
                     max_calls=args.max_calls, output=args.output.resolve(), backend=args.backend)
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED_OR_FAILED", "exception_type": type(exc).__name__,
                          "message": "See local configuration or run evidence; exception text is suppressed to protect secrets."}),
              file=sys.stderr)
        return 2
    print(json.dumps({key: value for key, value in result.items() if key != "cases"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
