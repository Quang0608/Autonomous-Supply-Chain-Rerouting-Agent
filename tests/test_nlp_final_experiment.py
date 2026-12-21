"""Offline reliability tests for the separate final NLP experiment allocation."""
import json

import pytest
from src.maritime.agent.models import NoticeInterpretation

from evaluation.nlp_ingestion import final_experiment_runner as runner


def _ledger(path):
    path.write_text(json.dumps({"authorized_calls": runner.MAX_CALLS, "reserved_calls": 0,
                                "completed_calls": 0, "failed_calls": 0, "in_flight": None,
                                "calls": []}), encoding="utf-8")


def test_final_experiment_reservation_is_durable_and_cannot_be_retried_after_interruption(tmp_path):
    ledger = tmp_path / "allocation.json"
    _ledger(ledger)
    assert runner.reserve(ledger, "S01", "final") == 1
    interrupted = json.loads(ledger.read_text(encoding="utf-8"))
    assert interrupted["reserved_calls"] == 1
    assert interrupted["in_flight"]["case_id"] == "S01"
    with pytest.raises(ValueError, match="incomplete"):
        runner.reserve(ledger, "S01", "final")


def test_final_experiment_completion_records_each_invocation_and_respects_budget(tmp_path):
    ledger = tmp_path / "allocation.json"
    _ledger(ledger)
    assert runner.reserve(ledger, "S01", "original") == 1
    runner.finish(ledger, "SUCCEEDED", "mock-request-1")
    state = json.loads(ledger.read_text(encoding="utf-8"))
    assert state["reserved_calls"] == 1
    assert state["completed_calls"] == 1
    assert state["calls"][0]["provider_request_id"] == "mock-request-1"

    state["reserved_calls"] = runner.MAX_CALLS
    state["in_flight"] = None
    ledger.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="exhausted"):
        runner.reserve(ledger, "S02", "final")


def test_separate_36_case_heldout_allocation_uses_its_own_ceiling(tmp_path):
    ledger = tmp_path / "heldout-allocation.json"
    ledger.write_text(json.dumps({"authorized_calls": 36, "reserved_calls": 0,
        "completed_calls": 0, "failed_calls": 0, "in_flight": None, "calls": []}), encoding="utf-8")
    assert runner.reserve(ledger, "H01", "held_out") == 1


def test_capture_record_survives_temporary_workspace_cleanup(tmp_path):
    durable = tmp_path / "reports" / "capture.jsonl"
    with pytest.raises(FileNotFoundError):
        durable.read_text(encoding="utf-8")
    runner._append_durable(durable, {"case_id": "D03", "raw_extraction": {"events": []},
                                     "latency_seconds": 1.25, "model_usage": {"total_tokens": 42}})
    assert json.loads(durable.read_text(encoding="utf-8"))["model_usage"]["total_tokens"] == 42


def test_mocked_response_persists_extraction_and_telemetry_before_cleanup(tmp_path):
    ledger = tmp_path / "allocation.json"
    output = tmp_path / "captures.jsonl"
    _ledger(ledger)

    class Config:
        model = "gpt-5.4-mini"
        temperature = 0
        max_output_tokens = 4000
        reasoning_effort = "none"
        max_retries = 0
        max_attempts = 1
        tracing = False

    class MockInterpreter:
        config = Config()
        prompt_sha256 = "mock-prompt-hash"
        def interpret_with_telemetry(self, notice):
            assert notice == "Port P-A is closed."
            return NoticeInterpretation(events=[]), {
                "status": "SUCCEEDED", "provider_request_id": "mock-request-2",
                "actual_model": "gpt-5.4-mini-2026-03-17",
                "usage_metadata": {"input_tokens": 31, "output_tokens": 8, "total_tokens": 39},
                "duration_seconds": 0.75, "attempts": [{"raw_response": {"mock": True}}],
            }

    row = runner.capture_one({"case_id": "S01", "prompt_name": "final"},
        {"notice": "Port P-A is closed."}, MockInterpreter(), allocation=ledger, output=output,
        prompt_version="test-v1", schema_version="3.0", schema_sha256="mock-schema-hash")
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert row["raw_extraction"]["events"] == []
    assert saved["telemetry"]["provider_request_id"] == "mock-request-2"
    assert saved["model_usage"]["total_tokens"] == 39
    assert json.loads(ledger.read_text(encoding="utf-8"))["completed_calls"] == 1


def test_metrics_compare_explicit_duration_with_its_deterministically_derived_end_time():
    from evaluation.nlp_ingestion.metrics import _normalized_events, _event_exact

    prediction = {"raw_extraction": {"events": [{"type": "PORT_CLOSURE", "target_port_id": "P-A",
        "start_time": "2027-01-01T00:00:00Z", "duration_hours": 48.0,
        "affected_operations": ["DEPARTURE"]}]}}
    expected = [{"type": "PORT_CLOSURE", "target_port_id": "P-A",
        "start_time": "2027-01-01T00:00:00Z", "duration_hours": 48.0,
        "end_time": "2027-01-03T00:00:00Z", "affected_operations": ["DEPARTURE"]}]
    assert _event_exact(expected, _normalized_events(prediction, "raw"))
