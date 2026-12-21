"""One original/revised live diagnostic pair with a separate two-call ledger."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

from .evaluation_runner import (BASELINE, LEDGER, REPO, _extract_baseline, _persist_capture,
                                _run_revised, replay, load_cases)
from .metrics import score

CAPTURES = REPO / "reports/nlp_ingestion_diagnostic_pair.jsonl"
REPORT = REPO / "reports/nlp_ingestion_diagnostic_pair.json"
DIAGNOSTIC_LEDGER = LEDGER.with_name("nlp_ingestion_diagnostic_invocations.json")
DIAGNOSTIC_LOCK = DIAGNOSTIC_LEDGER.with_suffix(".json.lock")
MAX_DIAGNOSTIC_CALLS = 2
PILOT_SETTINGS = {
    "AGENT_LLM_PROVIDER": "openai", "AGENT_LLM_MODEL": "gpt-5.4-mini",
    "AGENT_LLM_TIMEOUT_SECONDS": "60", "AGENT_LLM_MAX_OUTPUT_TOKENS": "4000",
    "AGENT_LLM_MAX_RETRIES": "0", "AGENT_LLM_MAX_ATTEMPTS": "1",
    "AGENT_LLM_TEMPERATURE": "0", "AGENT_LLM_TRACING": "false",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _lock():
    """Lock the diagnostic ledger without touching the historical pilot ledger."""
    class FileLock:
        def __enter__(self):
            self.handle = DIAGNOSTIC_LOCK.open("a+b")
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                if not self.handle.read(1):
                    self.handle.seek(0); self.handle.write(b"0"); self.handle.flush()
                self.handle.seek(0); msvcrt.locking(self.handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
            return self
        def __exit__(self, *_exc):
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0); msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            self.handle.close()
    DIAGNOSTIC_LOCK.parent.mkdir(parents=True, exist_ok=True)
    return FileLock()


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
    os.replace(temp, path)


def _initialize() -> dict:
    with _lock():
        historical = json.loads(LEDGER.read_text(encoding="utf-8"))
        if historical.get("reserved_calls") != 60:
            raise RuntimeError("Expected the preserved historical ledger value 60; it will not be reset.")
        if DIAGNOSTIC_LEDGER.exists() or CAPTURES.exists() or REPORT.exists():
            raise FileExistsError("Diagnostic artifacts already exist; refusing to overwrite invocation history.")
        state = {"schema_version": "diagnostic-invocation-ledger/1", "historical_ledger_value": 60,
                 "authorized_additional_calls": MAX_DIAGNOSTIC_CALLS, "reserved_calls": 0, "calls": []}
        _write_json(DIAGNOSTIC_LEDGER, state)
    CAPTURES.parent.mkdir(parents=True, exist_ok=True)
    CAPTURES.write_text("", encoding="utf-8")
    return state


def _reserve_call(state: dict, case_id: str, prompt_name: str) -> tuple[int, str]:
    with _lock():
        latest = json.loads(DIAGNOSTIC_LEDGER.read_text(encoding="utf-8"))
        if latest["historical_ledger_value"] != 60 or latest["reserved_calls"] >= MAX_DIAGNOSTIC_CALLS:
            raise RuntimeError("Diagnostic invocation budget exhausted; no request was made.")
        expected_order = ("original", "revised")
        if prompt_name != expected_order[latest["reserved_calls"]]:
            raise RuntimeError("Diagnostic prompt does not match the next authorized slot.")
        number = latest["reserved_calls"] + 1
        latest["reserved_calls"] = number
        reserved_at = _now()
        latest["calls"].append({"call_number": number, "case_id": case_id, "prompt_name": prompt_name,
                                 "status": "RESERVED", "reserved_at_utc": reserved_at})
        _write_json(DIAGNOSTIC_LEDGER, latest)
        state.update(latest)
        return number, reserved_at


def _finish_call(number: int, row: dict) -> None:
    with _lock():
        latest = json.loads(DIAGNOSTIC_LEDGER.read_text(encoding="utf-8"))
        call = next(item for item in latest["calls"] if item["call_number"] == number)
        call.update({"status": row.get("provider_status"), "parse_status": row.get("parse_status"),
                     "captured_at_utc": row.get("captured_at_utc"),
                     "actual_model": row.get("actual_model"),
                     "input_tokens": (row.get("model_usage") or {}).get("input_tokens"),
                     "output_tokens": (row.get("model_usage") or {}).get("output_tokens")})
        _write_json(DIAGNOSTIC_LEDGER, latest)


def _case() -> dict:
    case = next(item for item in load_cases("development") if item["case_id"] == "S01")
    return {"case_id": "S01", "notice": case["notice"], "preferences": {}, "historical": False}


def _replay_and_score(case: dict, prompt_name: str, configuration: str, replay_path: Path) -> dict:
    replay(CAPTURES, replay_path)
    rows = [json.loads(line) for line in replay_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    row = next((item for item in rows if item.get("case_id") == case["case_id"]
                and item.get("configuration") == configuration), None)
    expected = next(item for item in load_cases("development") if item["case_id"] == case["case_id"])
    metrics = score([expected], {case["case_id"]: row} if row else {})
    return {"prompt_name": prompt_name, "configuration": configuration,
            "replay_status": row.get("execution_decision") if row else "MISSING_REPLAY",
            "provider_status": row.get("provider_status") if row else None,
            "parse_status": row.get("parse_status") if row else None,
            "semantic_validation_status": row.get("semantic_validation_status") if row else None,
            "task_success": metrics["overall_task_success_rate"],
            "event_extraction_accuracy": metrics["conditional_event_set_accuracy"],
            "field_accuracy": metrics["conditional_field_accuracy"],
            "canonical_entity_accuracy": metrics["conditional_canonical_entity_accuracy"],
            "tokens": metrics["token_usage"], "latency": metrics["latency_seconds"],
            "case_row": metrics["case_rows"][0]}


def run() -> dict:
    state = _initialize()
    case = _case()
    original_number, original_reserved_at = _reserve_call(state, case["case_id"], "original")
    original_result = {"call_number": original_number, "case_id": case["case_id"], "prompt_name": "original",
                       "reserved_at_utc": original_reserved_at, "provider_status": "NOT_STARTED"}
    with tempfile.TemporaryDirectory(prefix="nlp-pair-baseline-") as temp:
        temp_root = Path(temp)
        source_root = temp_root / "source"; source_root.mkdir()
        _extract_baseline(source_root)
        source_file = temp_root / "one_case.json"
        source_file.write_text(json.dumps([case], ensure_ascii=False), encoding="utf-8")
        env = os.environ.copy(); env.update(PILOT_SETTINGS)
        env["PYTHONPATH"] = str(source_root) + os.pathsep + env.get("PYTHONPATH", "")
        process = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("baseline_capture_worker.py")),
             str(source_file), str(CAPTURES.resolve()), str(DIAGNOSTIC_LEDGER.resolve()), "0", "2", "true"],
            cwd=source_root, env=env, capture_output=True, text=True,
        )
    original_row = (json.loads(CAPTURES.read_text(encoding="utf-8").splitlines()[0])
                    if CAPTURES.stat().st_size else None)
    if process.returncode or original_row is None:
        original_result.update({"provider_status": "FAILED", "worker_return_code": process.returncode,
                                "worker_error": process.stderr[-1500:]})
        _finish_call(original_number, {"provider_status": "FAILED", "parse_status": "CAPTURE_MISSING"})
    else:
        original_result.update({"provider_status": original_row["provider_status"],
                                "parse_status": original_row["parse_status"],
                                "actual_model": original_row.get("actual_model"),
                                "model_usage": original_row.get("model_usage"),
                                "latency_seconds": original_row.get("latency_seconds"),
                                "prompt_sha256": original_row.get("prompt_sha256"),
                                "schema_version": original_row.get("schema_version"),
                                "generation_settings": original_row.get("generation_settings")})
        _finish_call(original_number, original_row)
    _write_json(REPORT, {"notice_case_id": case["case_id"], "notice": case["notice"],
                         "historical_ledger_value_preserved": 60, "calls": [original_result],
                         "stop_reason": "Original-prompt provider/capture failure; revised request was not sent."})

    if (process.returncode or original_row is None or original_row.get("provider_status") != "SUCCEEDED"
            or original_row.get("parse_status") != "SUCCEEDED"):
        return json.loads(REPORT.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory(prefix="nlp-pair-original-replay-") as temp:
        original_replay = _replay_and_score(case, "original", "A", Path(temp) / "replay.jsonl")
    original_result["offline_replay"] = original_replay
    if original_replay["task_success"]["accuracy"] != 1.0:
        original_result["status"] = ("FAIL_EXACT_EXTRACTION" if original_replay["replay_status"] == "READY"
                                      else "FAIL_OFFLINE_REPLAY")
        _write_json(REPORT, {"notice_case_id": case["case_id"], "notice": case["notice"],
                             "historical_ledger_value_preserved": 60, "calls": [original_result],
                             "stop_reason": ("Original-prompt replay reached READY but failed exact task extraction; "
                                 "revised request was not sent." if original_replay["replay_status"] == "READY" else
                                 "Original-prompt output failed offline validator replay; revised request was not sent.")})
        return json.loads(REPORT.read_text(encoding="utf-8"))

    return _capture_revised(state, case, original_result)


def _capture_revised(state: dict, case: dict, original_result: dict) -> dict:
    from unittest.mock import patch
    from src.maritime.agent.llm import PROMPT_VERSION, SYSTEM_PROMPT, interpreter_from_environment
    with patch.dict(os.environ, PILOT_SETTINGS):
        interpreter = interpreter_from_environment(max_retries=0, max_attempts=1,
            system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION)
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
        capture_output=True, text=True, check=True).stdout.strip()
    second_number, second_reserved_at = _reserve_call(state, case["case_id"], "revised")
    revised_result = {"call_number": second_number, "case_id": case["case_id"], "prompt_name": "revised",
                      "reserved_at_utc": second_reserved_at}
    try:
        parsed, telemetry = interpreter.interpret_with_telemetry(case["notice"])
        extraction = parsed.model_dump(mode="json")
        parse_status = "SUCCEEDED"
    except Exception as exc:
        telemetry = getattr(exc, "telemetry", {"status": "FAILED", "provider_error": type(exc).__name__,
                                                  "attempts": []})
        extraction = None
        attempt = (telemetry.get("attempts") or [{}])[-1]
        parse_status = ("PROVIDER_FAILED" if attempt.get("provider_error") or telemetry.get("provider_error")
                        else "STRUCTURED_PARSE_FAILED")
    revised_row = {"case_id": case["case_id"], "notice": case["notice"], "preferences": case["preferences"],
        "historical": False, "prompt_name": "revised", "prompt_version": PROMPT_VERSION,
        "prompt_sha256": interpreter.prompt_sha256, "schema_version": telemetry.get("schema_version"),
        "model": telemetry.get("actual_model") or interpreter.config.model,
        "actual_model": telemetry.get("actual_model"), "requested_model": interpreter.config.model,
        "generation_settings": {"temperature": interpreter.config.temperature,
            "timeout_seconds": interpreter.config.timeout_seconds,
            "max_output_tokens": interpreter.config.max_output_tokens,
            "reasoning_effort": (interpreter.config.reasoning_effort or
                ("none" if interpreter.config.model.casefold().startswith("gpt-5.4") else None)),
            "provider_retries": interpreter.config.max_retries,
            "interpretation_attempts": interpreter.config.max_attempts,
            "external_tracing": interpreter.config.tracing},
        "implementation_revision": revision,
        "captured_at_utc": _now(),
        "provider_status": "FAILED" if telemetry.get("provider_error") else "SUCCEEDED",
        "parse_status": parse_status,
        "raw_model_output": (telemetry.get("attempts") or [{}])[-1].get("raw_response"),
        "raw_extraction": extraction, "model_usage": telemetry.get("usage_metadata"),
        "latency_seconds": telemetry.get("duration_seconds"), "telemetry": telemetry}
    _persist_capture(CAPTURES, revised_row)
    _finish_call(second_number, revised_row)
    revised_result.update({"provider_status": revised_row["provider_status"], "parse_status": parse_status,
        "actual_model": revised_row["actual_model"], "model_usage": revised_row["model_usage"],
        "latency_seconds": revised_row["latency_seconds"], "prompt_sha256": revised_row["prompt_sha256"],
        "schema_version": revised_row["schema_version"], "generation_settings": revised_row["generation_settings"]})
    report = {"notice_case_id": case["case_id"], "notice": case["notice"],
              "historical_ledger_value_preserved": 60, "calls": [original_result, revised_result]}
    if revised_row["provider_status"] == "SUCCEEDED" and parse_status == "SUCCEEDED":
        with tempfile.TemporaryDirectory(prefix="nlp-pair-revised-replay-") as temp:
            revised_result["offline_replay"] = _replay_and_score(case, "revised", "D", Path(temp) / "replay.jsonl")
        if revised_result["offline_replay"]["task_success"]["accuracy"] != 1.0:
            revised_result["status"] = "FAIL_OFFLINE_REPLAY"
    report["stop_reason"] = "Diagnostic pair completed; no further cases were sent."
    _write_json(REPORT, report)
    return report


def resume_revised() -> dict:
    """Use the remaining slot after explicit authorization to continue."""
    if json.loads(LEDGER.read_text(encoding="utf-8")).get("reserved_calls") != 60:
        raise RuntimeError("Historical invocation ledger differs from the recorded value.")
    state = json.loads(DIAGNOSTIC_LEDGER.read_text(encoding="utf-8"))
    captures = [json.loads(line) for line in CAPTURES.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    case = _case()
    if (state["reserved_calls"] != 1 or state["authorized_additional_calls"] != 2
            or len(state["calls"]) != 1 or len(captures) != 1 or len(report["calls"]) != 1):
        raise RuntimeError("Expected exactly one prior diagnostic invocation and capture.")
    original = captures[0]
    if (state["calls"][0]["status"] != "SUCCEEDED" or original["prompt_name"] != "original"
            or original["provider_status"] != "SUCCEEDED" or original["parse_status"] != "SUCCEEDED"
            or original["case_id"] != case["case_id"] or original["notice"] != case["notice"]
            or original["requested_model"] != PILOT_SETTINGS["AGENT_LLM_MODEL"]
            or original["generation_settings"] != {
                "temperature": 0, "timeout_seconds": 60, "max_output_tokens": 4000,
                "reasoning_effort": "none", "provider_retries": 0,
                "interpretation_attempts": 1, "external_tracing": False,
            }):
        raise RuntimeError("The saved original capture does not match the diagnostic setup.")
    return _capture_revised(state, case, report["calls"][0])


def main() -> int:
    import argparse
    from dotenv import load_dotenv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume-revised", action="store_true",
                        help="Use the remaining explicitly authorized diagnostic slot.")
    args = parser.parse_args()
    load_dotenv(REPO / ".env")
    result = resume_revised() if args.resume_revised else run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
