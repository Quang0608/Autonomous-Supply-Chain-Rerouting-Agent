"""One separately budgeted diagnostic for the F2 injection-category correction."""
from __future__ import annotations

import json
import os

from dotenv import load_dotenv

from evaluation.nlp_ingestion.f2_focused_regression import REPO, _sources
from evaluation.nlp_ingestion.final_experiment_runner import _write_json_atomic, capture_one
from src.maritime.agent.llm import (
    INTERPRETATION_SCHEMA_VERSION, PROMPT_VERSION, PROVIDER_SCHEMA_SHA256,
    SYSTEM_PROMPT, LLMConfig, LangChainNoticeInterpreter,
)

ALLOCATION = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_f2_d12_prompt_check_b_allocation.json"
CAPTURE = REPO / "reports/nlp_ingestion_f2_d12_prompt_check_b.jsonl"


def capture() -> None:
    load_dotenv(REPO / ".env", override=False)
    key_name = os.getenv("AGENT_LLM_API_KEY_ENV", "OPENAI_API_KEY")
    if not os.getenv(key_name):
        raise RuntimeError(f"Credential availability check failed for {key_name}; no value was read or printed.")
    if not ALLOCATION.exists():
        _write_json_atomic(ALLOCATION, {"schema_version": "nlp-f2-d12-check/1",
            "experiment_id": "phase6_2F2_injection_span_confirmation", "authorized_calls": 1,
            "reserved_calls": 0, "completed_calls": 0, "failed_calls": 0,
            "in_flight": None, "calls": []})
    ledger = json.loads(ALLOCATION.read_text(encoding="utf-8"))
    if ledger.get("authorized_calls") != 1 or ledger.get("reserved_calls") != 0 or ledger.get("in_flight"):
        raise ValueError("D12 confirmation allocation is not unused; refusing another call.")
    config = LLMConfig(model=os.getenv("AGENT_LLM_MODEL", "gpt-5.4-mini"), timeout_seconds=60,
        max_output_tokens=4000, temperature=0, reasoning_effort="none", max_retries=0,
        max_attempts=1, tracing=False)
    interpreter = LangChainNoticeInterpreter(config, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION)
    row = capture_one({"case_id": "D12", "prompt_name": "f2_injection_category_check"}, _sources()["D12"],
        interpreter, allocation=ALLOCATION, output=CAPTURE, prompt_version=PROMPT_VERSION,
        schema_version=INTERPRETATION_SCHEMA_VERSION, schema_sha256=PROVIDER_SCHEMA_SHA256)
    print(json.dumps({"case_id": "D12", "provider_status": row["provider_status"],
        "parse_status": row["parse_status"], "actual_model": row["actual_model"],
        "usage": row["model_usage"], "latency_seconds": row["latency_seconds"]}))
    if row["provider_status"] != "SUCCEEDED":
        raise RuntimeError("Provider call failed; capture persisted and no retry made.")


if __name__ == "__main__":
    capture()

