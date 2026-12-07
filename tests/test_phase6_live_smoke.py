from pathlib import Path

import pytest

from scripts.phase6_live_smoke import (build_runtime_request, load_cases,
                                       raw_interpretation_quality, validate_budget)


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


def test_raw_quality_uses_interpreter_evidence_before_validation():
    expected = {"events": [{"type": "PORT_CLOSURE", "target_port_id": "VNSGN",
                            "start_time": "2025-09-23T00:00:00Z", "end_time": "2025-09-25T00:00:00Z",
                            "affected_operations": ["DEPARTURE"]}]}
    evidence = {"interpreter/interpretation.json": {"content": {"interpretation": {"events": [{
        "type": "PORT_CLOSURE", "target_port_text": "VNSGN",
        "start_time": "2025-09-23T08:00:00+08:00", "end_time": "2025-09-25T00:00:00Z",
        "affected_operations": ["DEPARTURE"],
    }]}}}}
    result = raw_interpretation_quality(expected, evidence)
    assert result["event_count_match"]
    assert result["exact_event_field_match"]
    assert result["field_agreement"]["start_time"] == {"correct": 1, "total": 1, "agreement": 1.0}
