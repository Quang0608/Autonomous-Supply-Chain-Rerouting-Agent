from pathlib import Path

import pytest

from scripts.phase6_live_smoke import (build_runtime_request, load_cases,
                                       raw_interpretation_quality, validate_budget, classify_case,
                                       _same_expected_events)
from maritime.agent.evidence import Artifact
from scripts.phase6_3b_live_integration import BoundedCalls


def test_development_expectations_never_enter_runtime_request():
    case = load_cases({"D01"})[0]
    request = build_runtime_request(case)
    assert set(request) == {"notice", "preferences"}
    assert "expected" not in request
    assert request["notice"] == case["notice"]


@pytest.mark.parametrize("max_calls", [0, 13, -1])
def test_live_smoke_budget_is_bounded(max_calls):
    with pytest.raises(ValueError):
        validate_budget(execute=True, max_calls=max_calls, case_count=1)


def test_live_smoke_requires_explicit_opt_in_and_sufficient_budget():
    with pytest.raises(ValueError, match="--execute"):
        validate_budget(execute=False, max_calls=12, case_count=12)
    with pytest.raises(ValueError, match="exceeds"):
        validate_budget(execute=True, max_calls=1, case_count=2)
    validate_budget(execute=True, max_calls=12, case_count=12)


def test_phase6_3b_budget_counts_initial_and_followup_calls_together():
    budget = BoundedCalls(2)
    budget.take("initial")
    budget.take("followup")
    assert (budget.initial_calls, budget.followup_calls) == (1, 1)
    with pytest.raises(RuntimeError, match="allocation exhausted"):
        budget.take("initial")


def test_raw_quality_uses_interpreter_evidence_before_validation():
    expected = {"events": [{"type": "PORT_CLOSURE", "target_port_id": "VNSGN",
                            "start_time": "2025-09-23T00:00:00Z", "end_time": "2025-09-25T00:00:00Z",
                            "affected_operations": ["DEPARTURE"]}]}
    evidence = {Artifact.INTERPRETATION.value[1]: {"content": {"interpretation": {"events": [{
        "type": "PORT_CLOSURE", "target_port_text": "VNSGN",
        "start_time": "2025-09-23T08:00:00+08:00", "end_time": "2025-09-25T00:00:00Z",
        "affected_operations": ["DEPARTURE"],
    }]}}}}
    result = raw_interpretation_quality(expected, evidence)
    assert result["event_count_match"]
    assert result["exact_event_field_match"]
    assert result["field_agreement"]["start_time"] == {"correct": 1, "total": 1, "agreement": 1.0}


def test_event_match_is_order_independent_and_consumes_each_candidate_once():
    first = {"type": "PORT_CLOSURE", "target_port_id": "VNSGN", "start_time": "2025-01-01T00:00:00Z"}
    second = {"type": "PORT_CLOSURE", "target_port_id": "VNSGN", "start_time": "2025-01-02T00:00:00Z"}
    assert _same_expected_events([second, first], [first, second])
    assert not _same_expected_events([first, first], [first, second])


def test_infrastructure_failure_never_counts_as_rejection_or_clarification():
    response = {"status": "FAILED", "errors": [{"stage": "interpret_notice"}],
                "execution": {"tool_calls": [], "model_call": {"status": "FAILED",
                "provider_error": "AuthenticationError", "attempts": []}}}
    assert classify_case({"gate": "REJECT", "events": []}, response) == "PROVIDER_ERROR"
    response["execution"]["model_call"] = {"status": "FAILED", "attempts": [
        {"disposition": "FAILED", "parsing_error": "OutputParserException"}]}
    assert classify_case({"gate": "CLARIFY", "events": []}, response) == "PARSING_FAILURE"


def test_langgraph_persists_and_consumes_injected_model_evidence(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from maritime.agent.llm import LLMConfig, LangChainNoticeInterpreter
    from maritime.agent.workflow import AgentConfig, MaritimeAgent

    case = load_cases({"D01"})[0]
    notice = case["notice"]
    event = {"type": "PORT_CLOSURE", "target_port_text": "VNSGN",
             "start_time": "2025-09-23T00:00:00Z", "end_time": "2025-09-25T00:00:00Z",
             "affected_operations": ["DEPARTURE"], "evidence": [
                 {"field_name": "type", "source_text": "closed"},
                 {"field_name": "target_port_text", "source_text": "VNSGN"},
                 {"field_name": "start_time", "source_text": "2025-09-23T00:00:00Z"},
                 {"field_name": "end_time", "source_text": "2025-09-25T00:00:00Z"},
                 {"field_name": "affected_operations", "source_text": "departures"},
             ]}
    usage = {"input_tokens": 100, "output_tokens": 70, "total_tokens": 170}
    raw = SimpleNamespace(response_metadata={"model_name": "injected"}, usage_metadata=usage,
                           model_dump=lambda **kwargs: {"content": "injected"})
    class Chain:
        def invoke(self, messages):
            return {"parsed": {"events": [event], "extracted_preferences": {},
                                "preference_evidence": [], "unresolved_fields": [],
                                "unsupported_conditions": [], "clarification_questions": []},
                    "raw": raw, "parsing_error": None}
    class Model:
        def with_structured_output(self, *args, **kwargs):
            return Chain()
    monkeypatch.setenv("PHASE62_TEST_KEY", "injected-test-key")
    interpreter = LangChainNoticeInterpreter(LLMConfig(model="gpt-5.4-mini", credential_env="PHASE62_TEST_KEY",
                                                       max_retries=0, max_attempts=1), model=Model())
    root = Path(__file__).resolve().parents[1]
    agent = MaritimeAgent(AgentConfig(dataset_dir=root / "data/builds/research_1500",
                                      policy_path=root / "config/recovery_policy.json",
                                      artifact_root=tmp_path / "evidence", backend="json"), interpreter)
    response = agent.run({"notice": notice, "preferences": {"objective": "EARLIEST_ETA"}})
    assert response.status == "COMPLETED"
    assert response.execution.model_call["attempt_count"] == 1
    interpretation_ref = next(ref for ref in response.evidence_refs if ref.relative_path == Artifact.INTERPRETATION.value[1])
    content = (tmp_path / "evidence" / response.execution.run_id / interpretation_ref.relative_path).read_bytes()
    import hashlib, json
    assert hashlib.sha256(content).hexdigest() == interpretation_ref.sha256
    assert json.loads(content)["interpretation"]["events"][0]["type"] == "PORT_CLOSURE"
