"""Durable, retry-free capture for the final Phase 6.2-N NLP evaluation."""
from __future__ import annotations

import json
import os
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone

from .evaluation_runner import REPO, _original_prompt, load_cases

ROOT = Path(__file__).resolve().parent
ALLOCATION = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_final_experiment_allocation.json"
CAPTURES = REPO / "reports/nlp_ingestion_final_experiment_captures.jsonl"
HELDOUT_ALLOCATION = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_heldout_allocation.json"
HELDOUT_CAPTURES = REPO / "reports/nlp_ingestion_heldout_captures.jsonl"
FREEZE = ROOT / "final_configuration_freeze.json"
MAX_CALLS = 60

@contextmanager
def _allocation_lock(ledger_path: Path):
    lock_path = ledger_path.with_suffix(ledger_path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            if not handle.read(1):
                handle.seek(0); handle.write(b"0"); handle.flush()
            handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try: yield
            finally:
                handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try: yield
            finally: fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _append_durable(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def reserve(ledger_path: Path, case_id: str, prompt_name: str) -> int:
    """Count a call before invoking the provider; interrupted reservations stay spent."""
    with _allocation_lock(ledger_path):
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        authorized = ledger.get("authorized_calls")
        if not isinstance(authorized, int) or isinstance(authorized, bool) or authorized < 1:
            raise ValueError("Evaluation allocation has an invalid authorized-call ceiling.")
        if ledger.get("reserved_calls", 0) >= authorized:
            raise ValueError("Final evaluation call allocation is exhausted.")
        if ledger.get("in_flight"):
            raise ValueError("An earlier reservation is incomplete; refusing an automatic retry.")
        call_number = ledger.get("reserved_calls", 0) + 1
        ledger["reserved_calls"] = call_number
        ledger["in_flight"] = {"call_number": call_number, "case_id": case_id,
                               "prompt_name": prompt_name, "reserved_at_utc": _utc()}
        _write_json_atomic(ledger_path, ledger)
        return call_number


def finish(ledger_path: Path, status: str, request_id: str | None) -> None:
    with _allocation_lock(ledger_path):
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        current = ledger.get("in_flight")
        if not current:
            raise RuntimeError("Invocation reservation disappeared before it was closed.")
        current["status"] = status
        current["provider_request_id"] = request_id
        current["finished_at_utc"] = _utc()
        ledger.setdefault("calls", []).append(current)
        ledger["completed_calls"] = ledger.get("completed_calls", 0) + (status == "SUCCEEDED")
        ledger["failed_calls"] = ledger.get("failed_calls", 0) + (status != "SUCCEEDED")
        ledger["in_flight"] = None
        _write_json_atomic(ledger_path, ledger)


def _historical_inputs() -> list[dict]:
    suite = json.loads((REPO / "examples/phase6/live_dev/cases.json").read_text(encoding="utf-8"))
    by_id = {row["case_id"]: row for row in suite["cases"]}
    result = []
    for case_id in (f"D{index:02d}" for index in range(1, 13)):
        spec = by_id[case_id]
        notice_path = REPO / "examples/phase6/live_dev" / spec["notice_file"]
        result.append({"case_id": case_id, "notice": notice_path.read_text(encoding="utf-8").strip(),
                       "preferences": spec.get("preferences", {}), "historical": True})
    return result


def capture_one(item: dict, source: dict, interpreter, *, allocation: Path, output: Path,
                prompt_version: str, schema_version: str, schema_sha256: str,
                original_prompt_sha256: str | None = None) -> dict:
    """Invoke once, persist response/telemetry, then close the durable reservation."""
    call_number = reserve(allocation, item["case_id"], item["prompt_name"])
    captured_at = _utc()
    try:
        parsed, telemetry = interpreter.interpret_with_telemetry(source["notice"])
        status = "SUCCEEDED"
        extraction = parsed.model_dump(mode="json")
    except Exception as exc:
        telemetry = getattr(exc, "telemetry", {"status": "FAILED", "attempts": [],
                                                "provider_error": type(exc).__name__})
        status = "FAILED"
        extraction = None
    last = (telemetry.get("attempts") or [{}])[-1]
    row = {"case_id": item["case_id"], "notice": source["notice"],
           "preferences": source.get("preferences", {}), "historical": source.get("historical", False),
           "prompt_name": item["prompt_name"], "prompt_version": prompt_version,
           "prompt_sha256": interpreter.prompt_sha256,
           "original_prompt_sha256": original_prompt_sha256,
           "schema_version": schema_version, "schema_sha256": schema_sha256,
           "requested_model": interpreter.config.model, "actual_model": telemetry.get("actual_model"),
           "generation_settings": {"temperature": interpreter.config.temperature,
               "max_output_tokens": interpreter.config.max_output_tokens,
               "reasoning_effort": interpreter.config.reasoning_effort,
               "provider_retries": interpreter.config.max_retries,
               "interpretation_attempts": interpreter.config.max_attempts,
               "external_tracing": interpreter.config.tracing},
           "call_number": call_number, "captured_at_utc": captured_at,
           "provider_status": "FAILED" if telemetry.get("provider_error") else "SUCCEEDED",
           "parse_status": "SUCCEEDED" if extraction is not None else
               ("PROVIDER_FAILED" if telemetry.get("provider_error") else "STRUCTURED_PARSE_FAILED"),
           "raw_model_output": last.get("raw_response"), "raw_extraction": extraction,
           "model_usage": telemetry.get("usage_metadata"),
           "latency_seconds": telemetry.get("duration_seconds"), "telemetry": telemetry}
    _append_durable(output, row)
    finish(allocation, status, telemetry.get("provider_request_id"))
    return row


def plan() -> list[dict]:
    """60 fresh calls: missing original-prompt cases plus the frozen final prompt set."""
    development = [{"case_id": item["case_id"], "notice": item["notice"], "preferences": {}}
                   for item in load_cases("development")]
    historical = _historical_inputs()
    existing = [json.loads(line) for line in CAPTURES.read_text(encoding="utf-8").splitlines() if line.strip()]
    existing_keys = {(row["case_id"], row["prompt_name"]) for row in existing}
    original_missing = [item for item in development + historical
                        if (item["case_id"], "original") not in existing_keys]
    return ([{**item, "prompt_name": "original"} for item in original_missing]
            + [{**item, "prompt_name": "final"} for item in development + historical])


def capture() -> None:
    """Use existing compatible original observations and immediately persist each new response."""
    from src.maritime.agent.llm import (
        INTERPRETATION_SCHEMA_VERSION, PROVIDER_SCHEMA_SHA256, SYSTEM_PROMPT,
        PROMPT_VERSION, LLMConfig, LangChainNoticeInterpreter,
    )
    from src.maritime.agent.models import NoticeInterpretation
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env", override=False)
    key_name = os.getenv("AGENT_LLM_API_KEY_ENV", "OPENAI_API_KEY")
    if not os.getenv(key_name):
        raise RuntimeError(f"Credential availability check failed for {key_name}; no value was read or printed.")
    if not ALLOCATION.exists():
        raise FileNotFoundError("Separate final experiment allocation was not prepared.")
    if not CAPTURES.exists():
        source_file = REPO / "reports/nlp_ingestion_development_captures.jsonl"
        original = [json.loads(line) for line in source_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        development = {item["case_id"]: item for item in load_cases("development")}
        _, original_hash = _original_prompt()
        reusable = []
        for row in original:
            if row.get("prompt_name") != "original":
                continue
            expected = development.get(row["case_id"])
            settings = row.get("generation_settings") or {}
            compatible = bool(expected and row.get("notice") == expected["notice"]
                and row.get("prompt_sha256") == original_hash and row.get("schema_version") == INTERPRETATION_SCHEMA_VERSION
                and row.get("actual_model") == "gpt-5.4-mini-2026-03-17"
                and settings.get("temperature") == 0 and settings.get("max_output_tokens") == 4000
                and settings.get("reasoning_effort") == "none" and settings.get("provider_retries") == 0
                and settings.get("interpretation_attempts") == 1 and settings.get("external_tracing") is False)
            if compatible and row.get("parse_status") == "SUCCEEDED":
                try: NoticeInterpretation.model_validate(row.get("raw_extraction"))
                except Exception: compatible = False
            if compatible:
                reusable.append(row)
        CAPTURES.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in reusable),
                            encoding="utf-8")
    prior = [json.loads(line) for line in CAPTURES.read_text(encoding="utf-8").splitlines() if line.strip()]
    done = {(row["case_id"], row["prompt_name"]) for row in prior}
    all_inputs = {item["case_id"]: item for item in load_cases("development")}
    historical = _historical_inputs()
    all_inputs.update({item["case_id"]: item for item in historical})
    prompt_by_name = {"final": (SYSTEM_PROMPT, PROMPT_VERSION)}
    original_prompt, original_hash = _original_prompt()
    prompt_by_name["original"] = (original_prompt, "original-prompt-from-" + "dc595c0")
    plan_rows = plan()
    if len(plan_rows) != MAX_CALLS - json.loads(ALLOCATION.read_text(encoding="utf-8")).get("reserved_calls", 0):
        raise ValueError("Capture plan and remaining allocation disagree; no calls made.")

    interpreter_by_name = {}
    for name, (prompt, version) in prompt_by_name.items():
        config = LLMConfig(model=os.getenv("AGENT_LLM_MODEL", "gpt-5.4-mini"),
                           timeout_seconds=60, max_output_tokens=4000, temperature=0,
                           reasoning_effort="none", max_retries=0, max_attempts=1, tracing=False)
        interpreter_by_name[name] = LangChainNoticeInterpreter(config, system_prompt=prompt,
                                                                prompt_version=version)

    for item in plan_rows:
        name = item["prompt_name"]
        source = all_inputs[item["case_id"]]
        prompt, version = prompt_by_name[name]
        interpreter = interpreter_by_name[name]
        row = capture_one({**item}, source, interpreter, allocation=ALLOCATION, output=CAPTURES,
                          prompt_version=version, schema_version=INTERPRETATION_SCHEMA_VERSION,
                          schema_sha256=PROVIDER_SCHEMA_SHA256,
                          original_prompt_sha256=original_hash if name == "original" else None)
        if row["provider_status"] != "SUCCEEDED":
            raise RuntimeError(f"Provider invocation {row['call_number']} failed; persisted its result and stopped without retry.")


def capture_heldout() -> None:
    """Capture each frozen held-out notice once, with no provider retries or selective retries."""
    from dotenv import load_dotenv
    from src.maritime.agent.llm import (INTERPRETATION_SCHEMA_VERSION, PROVIDER_SCHEMA_SHA256,
        PROMPT_VERSION, SYSTEM_PROMPT, LLMConfig, LangChainNoticeInterpreter)

    load_dotenv(REPO / ".env", override=False)
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    import hashlib
    actual_prompt_hash = hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()
    if (frozen.get("prompt_version") != PROMPT_VERSION or frozen.get("prompt_sha256") != actual_prompt_hash
            or frozen.get("schema_version") != INTERPRETATION_SCHEMA_VERSION
            or frozen.get("schema_sha256") != PROVIDER_SCHEMA_SHA256):
        raise RuntimeError("Frozen prompt/schema identity changed; held-out capture refused.")
    key_name = os.getenv("AGENT_LLM_API_KEY_ENV", "OPENAI_API_KEY")
    if not os.getenv(key_name):
        raise RuntimeError(f"Credential availability check failed for {key_name}; no value was read or printed.")
    cases = load_cases("held_out")
    if len(cases) != 36:
        raise ValueError("Frozen held-out dataset must contain exactly 36 cases.")
    if not HELDOUT_ALLOCATION.exists() or not HELDOUT_CAPTURES.exists():
        raise FileNotFoundError("Separate held-out allocation and capture file must be prepared before capture.")
    previous = [json.loads(line) for line in HELDOUT_CAPTURES.read_text(encoding="utf-8").splitlines() if line.strip()]
    done = {item["case_id"] for item in previous}
    ledger = json.loads(HELDOUT_ALLOCATION.read_text(encoding="utf-8"))
    pending = [case for case in cases if case["case_id"] not in done]
    if ledger.get("authorized_calls") != len(cases) or len(pending) != len(cases)-ledger.get("reserved_calls", 0):
        raise ValueError("Held-out capture plan and separate allocation disagree; no calls made.")
    config = LLMConfig(model=frozen["model"], timeout_seconds=60, max_output_tokens=4000,
                       temperature=0, reasoning_effort="none", max_retries=0,
                       max_attempts=1, tracing=False)
    interpreter = LangChainNoticeInterpreter(config, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION)
    for case in pending:
        row = capture_one({"case_id": case["case_id"], "prompt_name": "held_out"},
            {"notice": case["notice"], "preferences": {}}, interpreter,
            allocation=HELDOUT_ALLOCATION, output=HELDOUT_CAPTURES,
            prompt_version=PROMPT_VERSION, schema_version=INTERPRETATION_SCHEMA_VERSION,
            schema_sha256=PROVIDER_SCHEMA_SHA256)
        if row["provider_status"] != "SUCCEEDED":
            raise RuntimeError(f"Provider invocation {row['call_number']} failed; persisted its result and stopped without retry.")


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 2 and sys.argv[1] == "--held-out":
        capture_heldout()
    elif len(sys.argv) == 1:
        capture()
    else:
        raise SystemExit("Use no arguments for the final development/historical capture or --held-out for the frozen held-out set.")
