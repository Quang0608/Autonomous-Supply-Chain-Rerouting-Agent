"""Execute the predeclared F5 case matrix through the production agent on Neo4j."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from .evaluation_runner import REPO
from .final_experiment_runner import _allocation_lock, _append_durable, _write_json_atomic, finish, reserve
from src.maritime.agent.llm import (
    INTERPRETATION_SCHEMA_VERSION, PROVIDER_SCHEMA_SHA256, PROMPT_SHA256,
    PROMPT_VERSION, LLMConfig, LangChainNoticeInterpreter,
)
from src.maritime.agent.workflow import AgentConfig, MaritimeAgent


MANIFEST = REPO / "evaluation/nlp_ingestion/f5_integration_manifest_v2.json"
LEDGER = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_f5_schema41_allocation.json"
CAPTURES = REPO / "reports/phase6_2F5_schema41_captures.jsonl"
ARTIFACT_ROOT = REPO / "data/agent-runs/phase6_f5_schema41"
CONFIG_IDENTITY = REPO / "reports/phase6_2F5_schema41_configuration_identity.json"
MODEL = "gpt-5.4-mini-2026-03-17"
FOCUSED_IDS = ("SC-001", "SC-002", "D06")


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def _raw_extraction(run_dir, evidence_refs):
    ref = next((item for item in evidence_refs if item["relative_path"] == "interpretation.json"), None)
    if not ref:
        return None, None
    artifact = json.loads((run_dir / ref["relative_path"]).read_text(encoding="utf-8"))
    return artifact.get("interpretation"), ref


def _capture(case, ledger, interpreter, config):
    call_number = reserve(ledger, case["case_id"], "f5_production_agent")
    started = utc_now()
    response = None
    run_dir = None
    try:
        response = MaritimeAgent(config, interpreter).run({
            "notice": case["notice"], "preferences": case.get("preferences", {}),
        })
        model_call = response.execution.model_call
        ref_rows = [ref.model_dump(mode="json") for ref in response.evidence_refs]
        run_dir = ARTIFACT_ROOT / response.execution.run_id
        raw, extraction_ref = _raw_extraction(run_dir, ref_rows)
        attempts = model_call.get("attempts") or []
        last_attempt = attempts[-1] if attempts else {}
        provider_failed = bool(model_call.get("provider_error") or last_attempt.get("provider_error"))
        parse_failed = raw is None
        invocation_status = "FAILED" if provider_failed else "SUCCEEDED"
        row = {
            "configuration_id": "phase6-2F5-schema41-compound-port-linker-v1",
            "case_id": case["case_id"], "notice": case["notice"],
            "scenario_groups": case["scenario_groups"], "expected": case["expected"],
            "preferences_input": case.get("preferences", {}),
            "captured_at_utc": started, "call_number": call_number,
            "prompt_version": PROMPT_VERSION, "prompt_sha256": PROMPT_SHA256,
            "schema_version": INTERPRETATION_SCHEMA_VERSION,
            "schema_sha256": PROVIDER_SCHEMA_SHA256,
            "requested_model": interpreter.config.model,
            "actual_model": model_call.get("actual_model"),
            "generation_settings": {
                "temperature": interpreter.config.temperature,
                "max_output_tokens": interpreter.config.max_output_tokens,
                "reasoning_effort": interpreter.config.reasoning_effort,
                "provider_retries": interpreter.config.max_retries,
                "interpretation_attempts": interpreter.config.max_attempts,
                "external_tracing": interpreter.config.tracing,
            },
            "provider_status": "FAILED" if provider_failed else "SUCCEEDED",
            "parse_status": "PROVIDER_FAILED" if provider_failed else ("SUCCEEDED" if raw is not None else "STRUCTURED_PARSE_FAILED"),
            "parsing_error": model_call.get("parsing_error") or last_attempt.get("parsing_error"),
            "raw_extraction": raw,
            "model_call": model_call,
            "provider_usage": model_call.get("usage_metadata"),
            "provider_latency_seconds": model_call.get("duration_seconds"),
            "response": response.model_dump(mode="json"),
            "agent_artifact_directory": str(run_dir.relative_to(REPO)).replace("\\", "/") if run_dir else None,
            "interpretation_artifact": extraction_ref,
            "agent_run_manifest": str((run_dir / "manifest.json").relative_to(REPO)).replace("\\", "/")
                if run_dir and (run_dir / "manifest.json").exists() else None,
            "end_to_end_latency_seconds": response.execution.elapsed_seconds,
        }
        _append_durable(CAPTURES, row)
        finish(ledger, invocation_status, model_call.get("provider_request_id"))
        print(case["case_id"], row["provider_status"], row["parse_status"],
              response.status, flush=True)
        if provider_failed or parse_failed:
            raise RuntimeError(f"F5 case {case['case_id']} had provider/parsing failure; captured and stopped.")
        return row
    except BaseException as exc:
        if response is None:
            row = {
                "configuration_id": "phase6-2F5-schema41-compound-port-linker-v1",
                "case_id": case["case_id"], "notice": case["notice"],
                "scenario_groups": case["scenario_groups"], "expected": case["expected"],
                "preferences_input": case.get("preferences", {}),
                "captured_at_utc": started, "call_number": call_number,
                "prompt_version": PROMPT_VERSION, "prompt_sha256": PROMPT_SHA256,
                "schema_version": INTERPRETATION_SCHEMA_VERSION,
                "schema_sha256": PROVIDER_SCHEMA_SHA256,
                "requested_model": interpreter.config.model, "actual_model": None,
                "generation_settings": {
                    "temperature": interpreter.config.temperature,
                    "max_output_tokens": interpreter.config.max_output_tokens,
                    "reasoning_effort": interpreter.config.reasoning_effort,
                    "provider_retries": interpreter.config.max_retries,
                    "interpretation_attempts": interpreter.config.max_attempts,
                    "external_tracing": interpreter.config.tracing,
                },
                "provider_status": "FAILED", "parse_status": "PROVIDER_FAILED",
                "failure_type": type(exc).__name__, "failure_message": str(exc),
                "response": None, "agent_artifact_directory": None,
            }
            _append_durable(CAPTURES, row)
            finish(ledger, "FAILED", None)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("focused", "remaining"), required=True)
    args = parser.parse_args()
    load_dotenv(REPO / ".env", override=False)
    load_dotenv(REPO / ".env.benchmark", override=False)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    identity = json.loads(CONFIG_IDENTITY.read_text(encoding="utf-8"))
    import hashlib
    implementation_files = {
        "entity_linking.py": REPO / "src/maritime/agent/entity_linking.py",
        "interpretation.py": REPO / "src/maritime/agent/interpretation.py",
        "models.py": REPO / "src/maritime/agent/models.py",
        "llm.py": REPO / "src/maritime/agent/llm.py",
    }
    actual_hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                     for name, path in implementation_files.items()}
    if manifest["planned_live_calls"] != 20 or manifest["model"] != MODEL:
        raise ValueError("F5 manifest or model identity mismatch.")
    if (identity.get("status") != "PINNED_BEFORE_COMPLETE_MATRIX"
            or identity.get("implementation_sha256") != actual_hashes
            or identity.get("prompt", {}).get("sha256") != PROMPT_SHA256
            or identity.get("structured_schema", {}).get("provider_schema_sha256") != PROVIDER_SCHEMA_SHA256
            or identity.get("evaluation_plan", {}).get("matrix_sha256") != hashlib.sha256(MANIFEST.read_bytes()).hexdigest()):
        raise ValueError("Pinned F5 configuration identity changed; no model call was made.")
    key_name = os.getenv("AGENT_LLM_API_KEY_ENV", "OPENAI_API_KEY")
    if not os.getenv(key_name):
        raise RuntimeError(f"Credential availability check failed for {key_name}; no value was read or printed.")
    with _allocation_lock(LEDGER):
        if not LEDGER.exists():
            _write_json_atomic(LEDGER, {
                "schema_version": "phase6-2F5-allocation-v1",
                "experiment_id": "phase6-2F5-schema41-end-to-end",
                "authorized_calls": 20, "reserved_calls": 0, "completed_calls": 0,
                "failed_calls": 0, "in_flight": None, "calls": [],
                "manifest_sha256": __import__("hashlib").sha256(MANIFEST.read_bytes()).hexdigest(),
                "prompt_version": PROMPT_VERSION, "prompt_sha256": PROMPT_SHA256,
                "schema_version_identity": INTERPRETATION_SCHEMA_VERSION,
                "schema_sha256": PROVIDER_SCHEMA_SHA256, "model": MODEL,
                "generation_settings": manifest["generation_settings"],
                "planned_case_ids": [case["case_id"] for case in manifest["cases"]],
            })
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    expected_ids = [case["case_id"] for case in manifest["cases"]]
    if (ledger.get("authorized_calls") != 20 or ledger.get("planned_case_ids") != expected_ids
            or ledger.get("in_flight") or ledger.get("manifest_sha256") != __import__("hashlib").sha256(MANIFEST.read_bytes()).hexdigest()
            or ledger.get("prompt_version") != PROMPT_VERSION or ledger.get("prompt_sha256") != PROMPT_SHA256
            or ledger.get("schema_version_identity") != INTERPRETATION_SCHEMA_VERSION
            or ledger.get("schema_sha256") != PROVIDER_SCHEMA_SHA256 or ledger.get("model") != MODEL
            or ledger.get("reserved_calls", 0) != len(_rows(CAPTURES))):
        raise ValueError("F5 allocation needs review; no model call was made.")
    existing = {row["case_id"] for row in _rows(CAPTURES)}
    if len(existing) != len(_rows(CAPTURES)) or existing - set(expected_ids):
        raise ValueError("F5 capture coverage has duplicates or unknown cases.")
    if args.phase == "focused":
        selected = [case for case in manifest["cases"] if case["case_id"] in FOCUSED_IDS]
        if set(existing) or len(selected) != len(FOCUSED_IDS):
            raise ValueError("F5 focused phase must be the first three calls in a fresh allocation.")
    else:
        if not set(FOCUSED_IDS) <= existing:
            raise ValueError("F5 focused phase must be captured before the remaining cases.")
        selected = [case for case in manifest["cases"] if case["case_id"] not in existing]
    remaining_budget = ledger["authorized_calls"] - ledger.get("reserved_calls", 0)
    if (args.phase == "focused" and remaining_budget < len(selected)) or (
            args.phase == "remaining" and remaining_budget != len(selected)):
        raise ValueError("F5 call budget does not match the selected case plan.")

    dataset = REPO / "data/builds/research_1500"
    policy = REPO / "config/recovery_policy.json"
    import hashlib
    config = AgentConfig(
        dataset_dir=dataset, policy_path=policy, artifact_root=ARTIFACT_ROOT, backend="neo4j",
        expected_dataset_sha256=hashlib.sha256((dataset / "dataset_manifest.json").read_bytes()).hexdigest(),
        expected_policy_sha256=hashlib.sha256(policy.read_bytes()).hexdigest(),
    )
    interpreter = LangChainNoticeInterpreter(LLMConfig(
        model=MODEL, timeout_seconds=60, max_output_tokens=4000, temperature=0,
        reasoning_effort="none", max_retries=0, max_attempts=1, tracing=False,
    ))
    for case in selected:
        _capture(case, LEDGER, interpreter, config)


if __name__ == "__main__":
    main()
