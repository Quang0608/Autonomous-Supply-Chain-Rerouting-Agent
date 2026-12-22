"""Six-call, retry-free live regression capture for Stage 6.2-F2."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

from evaluation.nlp_ingestion.final_experiment_runner import (
    _append_durable, _write_json_atomic, capture_one,
)
from evaluation.nlp_ingestion.evaluation_runner import REPO
from src.maritime.agent.llm import (
    INTERPRETATION_SCHEMA_VERSION, PROMPT_VERSION, PROVIDER_SCHEMA_SHA256,
    SYSTEM_PROMPT, LLMConfig, LangChainNoticeInterpreter,
)

ALLOCATION = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_f2_focused_allocation.json"
CAPTURES = REPO / "reports/nlp_ingestion_f2_focused_captures.jsonl"
CASE_IDS = ("T03", "T05", "R06", "D06", "D12", "U04")


def _sources() -> dict[str, dict]:
    dataset = REPO / "evaluation/nlp_ingestion/datasets/v1.1/held_out/cases.jsonl"
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_id = {row["case_id"]: row for row in rows}
    historical = json.loads((REPO / "examples/phase6/live_dev/cases.json").read_text(encoding="utf-8"))
    historical_by_id = {row["case_id"]: row for row in historical["cases"]}
    result = {}
    for case_id in CASE_IDS:
        if case_id.startswith("D"):
            spec = historical_by_id[case_id]
            notice = (REPO / "examples/phase6/live_dev" / spec["notice_file"]).read_text(encoding="utf-8").strip()
            result[case_id] = {"case_id": case_id, "notice": notice,
                               "preferences": spec.get("preferences", {}), "historical": True}
        else:
            spec = by_id[case_id]
            result[case_id] = {"case_id": case_id, "notice": spec["notice"],
                               "preferences": {}, "historical": False}
    return result


def capture() -> None:
    load_dotenv(REPO / ".env", override=False)
    key_name = os.getenv("AGENT_LLM_API_KEY_ENV", "OPENAI_API_KEY")
    if not os.getenv(key_name):
        raise RuntimeError(f"Credential availability check failed for {key_name}; no value was read or printed.")
    if not ALLOCATION.exists():
        _write_json_atomic(ALLOCATION, {
            "schema_version": "nlp-f2-focused-allocation/1",
            "experiment_id": "phase6_2F2_targeted_schema_regressions",
            "authorized_calls": 6, "reserved_calls": 0, "completed_calls": 0,
            "failed_calls": 0, "in_flight": None, "calls": [],
        })
    ledger = json.loads(ALLOCATION.read_text(encoding="utf-8"))
    if ledger.get("authorized_calls") != 6:
        raise ValueError("F2 allocation ceiling mismatch; refusing to invoke provider.")
    existing = [json.loads(line) for line in CAPTURES.read_text(encoding="utf-8").splitlines() if line.strip()] if CAPTURES.exists() else []
    done = {row["case_id"] for row in existing}
    pending = [case_id for case_id in CASE_IDS if case_id not in done]
    if ledger.get("in_flight") or len(pending) != 6 - ledger.get("reserved_calls", 0):
        raise ValueError("F2 capture plan and durable allocation disagree; no call made.")

    config = LLMConfig(model=os.getenv("AGENT_LLM_MODEL", "gpt-5.4-mini"),
        timeout_seconds=60, max_output_tokens=4000, temperature=0,
        reasoning_effort="none", max_retries=0, max_attempts=1, tracing=False)
    interpreter = LangChainNoticeInterpreter(config, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION)
    sources = _sources()
    for case_id in pending:
        row = capture_one({"case_id": case_id, "prompt_name": "f2_simplified"}, sources[case_id], interpreter,
            allocation=ALLOCATION, output=CAPTURES, prompt_version=PROMPT_VERSION,
            schema_version=INTERPRETATION_SCHEMA_VERSION, schema_sha256=PROVIDER_SCHEMA_SHA256)
        print(json.dumps({"case_id": case_id, "call_number": row["call_number"],
            "provider_status": row["provider_status"], "parse_status": row["parse_status"],
            "actual_model": row["actual_model"], "usage": row["model_usage"],
            "latency_seconds": row["latency_seconds"]}))
        if row["provider_status"] != "SUCCEEDED":
            raise RuntimeError(f"Provider call for {case_id} failed; capture persisted and no retry made.")


if __name__ == "__main__":
    capture()
