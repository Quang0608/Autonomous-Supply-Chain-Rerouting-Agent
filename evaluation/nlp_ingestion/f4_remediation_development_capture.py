"""Capture the complete corrected development plus historical F4 set once."""
import json
import os

from dotenv import load_dotenv

from .evaluation_runner import REPO
from .f4_integrated import cases, rows
from .final_experiment_runner import (
    _allocation_lock, _historical_inputs, _write_json_atomic, capture_one,
)
from src.maritime.agent.llm import (
    INTERPRETATION_SCHEMA_VERSION, PROVIDER_SCHEMA_SHA256, PROMPT_SHA256,
    PROMPT_VERSION, LLMConfig, LangChainNoticeInterpreter,
)


LEDGER = REPO / "data/agent-runs/phase6_live_dev/nlp_ingestion_f4_remediation_full_allocation.json"
CAPTURES = REPO / "reports/phase6_2F4_remediation_full_captures.jsonl"
MODEL = "gpt-5.4-mini-2026-03-17"


def main():
    load_dotenv(REPO / ".env", override=False)
    key_name = os.getenv("AGENT_LLM_API_KEY_ENV", "OPENAI_API_KEY")
    if not os.getenv(key_name):
        raise RuntimeError(f"Credential availability check failed for {key_name}; no value was read or printed.")
    groups = cases()
    source = {row["case_id"]: {"case_id": row["case_id"], "notice": row["notice"], "preferences": {}}
              for row in [*groups["development"], *groups["historical"]]}
    historical = {row["case_id"]: row for row in _historical_inputs()}
    source.update(historical)
    plan = [*groups["development"], *groups["historical"]]
    ids = [row["case_id"] for row in plan]
    if len(ids) != 36 or len(set(ids)) != 36:
        raise ValueError("Corrected development and historical set must contain 36 unique cases.")

    with _allocation_lock(LEDGER):
        if not LEDGER.exists():
            _write_json_atomic(LEDGER, {
                "schema_version": "phase6-2F4-remediation-full-v1",
                "experiment_id": "phase6-2F4-remediation-full",
                "authorized_calls": 31, "reserved_calls": 0, "completed_calls": 0,
                "failed_calls": 0, "in_flight": None, "calls": [],
                "prompt_version": PROMPT_VERSION, "prompt_sha256": PROMPT_SHA256,
                "extraction_schema_version": INTERPRETATION_SCHEMA_VERSION,
                "schema_sha256": PROVIDER_SCHEMA_SHA256, "model": MODEL,
                "generation_settings": {
                    "temperature": 0, "max_output_tokens": 4000,
                    "reasoning_effort": "none", "provider_retries": 0,
                    "interpretation_attempts": 1, "external_tracing": False,
                },
                "reused_capture_ids": ["S02", "P10", "U01", "U02", "D12"],
                "plan_case_ids": ids,
            })

    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    if (ledger.get("authorized_calls") != 31 or ledger.get("plan_case_ids") != ids
            or ledger.get("prompt_sha256") != PROMPT_SHA256
            or ledger.get("schema_sha256") != PROVIDER_SCHEMA_SHA256
            or ledger.get("model") != MODEL):
        raise ValueError("Remediation allocation identity mismatch; no calls made.")
    focused = rows(REPO / "reports/phase6_2F4_remediation_focused_captures.jsonl")
    if len(focused) != 5:
        raise ValueError("The five focused retest captures are required for reuse.")
    settings = ledger["generation_settings"]
    reusable = {}
    for row in focused:
        if (row["case_id"] not in ids or row["provider_status"] != "SUCCEEDED"
                or row["parse_status"] != "SUCCEEDED" or row["actual_model"] != MODEL
                or row["prompt_sha256"] != PROMPT_SHA256
                or row["schema_version"] != INTERPRETATION_SCHEMA_VERSION
                or row["schema_sha256"] != PROVIDER_SCHEMA_SHA256
                or row["generation_settings"] != settings
                or row["notice"] != source[row["case_id"]]["notice"]):
            raise ValueError(f"Focused capture {row.get('case_id')} is incompatible with full evaluation.")
        reusable[row["case_id"]] = row

    existing = rows(CAPTURES)
    existing_ids = [row["case_id"] for row in existing]
    if len(existing_ids) != len(set(existing_ids)) or any(cid not in ids for cid in existing_ids):
        raise ValueError("Existing full capture file has duplicate or unplanned records.")
    if ledger.get("in_flight") or ledger.get("reserved_calls", 0) != len(existing):
        raise ValueError("Full allocation needs explicit interruption reconciliation; no calls made.")
    for row in existing:
        if (row["prompt_sha256"] != PROMPT_SHA256 or row["schema_sha256"] != PROVIDER_SCHEMA_SHA256
                or row["actual_model"] != MODEL or row["generation_settings"] != settings):
            raise ValueError(f"Existing capture identity mismatch: {row['case_id']}.")

    done = set(existing_ids)
    for row in focused:
        if row["case_id"] not in done:
            from .final_experiment_runner import _append_durable
            _append_durable(CAPTURES, row)
            done.add(row["case_id"])
    if set(done) - set(existing_ids) != set(reusable):
        raise ValueError("Focus reuse failed to produce the expected coverage.")

    remaining = len(ids) - len(done)
    if ledger.get("authorized_calls", 0) - ledger.get("reserved_calls", 0) != remaining:
        raise ValueError("Separate allocation does not equal remaining fresh calls; no calls made.")
    interpreter = LangChainNoticeInterpreter(LLMConfig(
        model=MODEL, timeout_seconds=60, max_output_tokens=4000, temperature=0,
        reasoning_effort="none", max_retries=0, max_attempts=1, tracing=False,
    ))
    for row in plan:
        cid = row["case_id"]
        if cid in done:
            continue
        captured = capture_one(
            {"case_id": cid, "prompt_name": "f4_remediation_final"}, source[cid], interpreter,
            allocation=LEDGER, output=CAPTURES, prompt_version=PROMPT_VERSION,
            schema_version=INTERPRETATION_SCHEMA_VERSION, schema_sha256=PROVIDER_SCHEMA_SHA256,
        )
        print(cid, captured["provider_status"], captured["parse_status"], flush=True)
        if captured["provider_status"] != "SUCCEEDED" or captured["parse_status"] != "SUCCEEDED":
            raise RuntimeError(f"Case {cid} failed; persisted result and stopped without retry.")


if __name__ == "__main__":
    main()
