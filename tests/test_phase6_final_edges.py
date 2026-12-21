"""Reproduction cases for Phase 6.2-F source-semantic edge defects."""

import pytest

from src.maritime.agent.models import PartialEvent, PreferenceEvidence
from src.maritime.agent.semantic import (
    SemanticClarification, SemanticVerificationError, parse_duration_hours,
    parse_temporal_evidence, verify_event, verify_preferences,
)


def test_schema_valid_but_negated_llm_error_can_reach_downstream_and_is_a_known_risk(tmp_path):
    from pathlib import Path

    from src.maritime.agent.models import NoticeInterpretation
    from src.maritime.agent.workflow import AgentConfig, MaritimeAgent

    class InjectedLLMProposal:
        identity = "InjectedLLMProposal/test"
        mode = "LLM_STRUCTURED_OUTPUT"

        def interpret(self, notice):
            return NoticeInterpretation(events=[{
                "type": "PORT_CLOSURE", "target_port_id": "P-A",
                "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
                "affected_operations": ["DEPARTURE"],
                "evidence": [
                    {"field_name": "type", "source_text": "closed"},
                    {"field_name": "target_port_id", "source_text": "P-A"},
                    {"field_name": "affected_operations", "source_text": "departures"},
                    {"field_name": "start_time", "source_text": "2025-01-02T00:00:00Z"},
                    {"field_name": "end_time", "source_text": "2025-01-02T12:00:00Z"},
                ],
            }])

    root = Path(__file__).resolve().parents[1]
    config = AgentConfig(root / "tests/fixtures/phase4/minimal", root / "config/recovery_policy.json",
                         tmp_path / "runs")
    response = MaritimeAgent(config, InjectedLLMProposal()).run({
        "notice": "P-A departures are not closed from 2025-01-02T00:00:00Z until 2025-01-02T12:00:00Z."
    })
    # Natural-language negation belongs to the LLM; schema validation cannot catch this.
    assert response.status == "COMPLETED"
    assert any(node.node == "analyze_impact" for node in response.execution.nodes)


def test_unsupported_requirement_blocks_downstream_but_preserves_extracted_event(tmp_path):
    import json
    from pathlib import Path
    from src.maritime.agent.models import NoticeInterpretation
    from src.maritime.agent.workflow import AgentConfig, MaritimeAgent

    class UnsupportedProposal:
        identity = "UnsupportedProposal/test"
        mode = "LLM_STRUCTURED_OUTPUT"
        def interpret(self, _notice):
            return NoticeInterpretation(events=[{
                "type": "PORT_CLOSURE", "target_port_id": "P-A",
                "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
                "affected_operations": ["DEPARTURE"],
            }], unsupported_conditions=["Change destination to an unlisted terminal"])

    root = Path(__file__).resolve().parents[1]
    config = AgentConfig(root / "tests/fixtures/phase4/minimal", root / "config/recovery_policy.json",
                         tmp_path / "runs")
    response = MaritimeAgent(config, UnsupportedProposal()).run({"notice": "captured input"})
    assert response.status == "FAILED"
    assert "analyze_impact" not in [node.node for node in response.execution.nodes]
    ref = next(ref for ref in response.evidence_refs if ref.relative_path == "normalized_interpretation.json")
    normalized = json.loads((config.artifact_root / response.execution.run_id / ref.relative_path).read_text())
    assert normalized["events"][0]["type"] == "PORT_CLOSURE"
    assert normalized["unsupported_conditions"] == ["Change destination to an unlisted terminal"]


def _event_type(notice: str, quote: str, kind: str) -> PartialEvent:
    return PartialEvent(type=kind, evidence=[{"field_name": "type", "source_text": quote}])


@pytest.mark.parametrize("notice,quote,kind", [
    ("Service S-AB is not delayed.", "delayed", "SERVICE_DELAY"),
    ("The port is not closed to arrivals.", "closed", "PORT_CLOSURE"),
    ("Service S-AB is not suspended.", "suspended", "SERVICE_SUSPENSION"),
])
def test_negated_event_predicate_is_not_positive_evidence(notice, quote, kind):
    with pytest.raises((SemanticClarification, SemanticVerificationError)):
        verify_event(_event_type(notice, quote, kind), notice, 0)


def test_unfamiliar_but_plausible_paraphrase_is_not_blocked_by_type_keywords():
    notice = "Ships are prohibited from leaving Singapore on 2025-01-02 UTC."
    event = PartialEvent(type="PORT_CLOSURE", evidence=[
        {"field_name":"type","source_text":"Ships are prohibited from leaving"}
    ])
    checks=verify_event(event, notice, 0)
    assert checks[0].field_name=="type"


@pytest.mark.parametrize("notice,proposed", [
    ("Departures remain open.", ["DEPARTURE"]),
    ("Closed to arrivals, but departures remain open.", ["ARRIVAL", "DEPARTURE"]),
])
def test_negated_or_open_operation_is_not_a_closure_scope(notice, proposed):
    event = PartialEvent(type="PORT_CLOSURE", affected_operations=proposed,
                         evidence=[{"field_name": "type", "source_text": "Closed"},
                                   {"field_name": "affected_operations", "source_text": notice}])
    with pytest.raises((SemanticClarification, SemanticVerificationError)):
        verify_event(event, notice, 0)


@pytest.mark.parametrize("notice,field,value", [
    ("Do not prioritize the cheapest route.", "objective", "MIN_COST"),
    ("Do not show three alternatives.", "top_k", 3),
])
def test_negated_preference_is_not_executable(notice, field, value):
    evidence = [PreferenceEvidence(field_name=field, proposed_value=value, source_text=notice)]
    with pytest.raises((SemanticClarification, SemanticVerificationError)):
        verify_preferences({field: value}, notice, evidence, require_evidence=True)


@pytest.mark.parametrize("source,hours", [
    ("2.5 hours", 2.5),
    ("2 hours and 30 minutes", 2.5),
    ("90 minutes", 1.5),
    ("1 day and 2 hours", 26),
])
def test_duration_addition_is_explicit_and_normalized(source, hours):
    assert parse_duration_hours(source) == hours


@pytest.mark.parametrize("source", [
    "2 hours or 4 hours", "between 2 and 4 hours", "approximately 4 hours", "-2 hours", "negative two hours",
])
def test_ambiguous_approximate_and_negative_durations_do_not_parse(source):
    with pytest.raises((SemanticClarification, SemanticVerificationError)):
        parse_duration_hours(source)


def test_repeating_minute_duration_accepts_correct_float_representation():
    event = PartialEvent(type="SERVICE_DELAY", delay_hours=1 / 60,
                         evidence=[{"field_name": "delay_hours", "source_text": "one minute"}])
    # This focused check demonstrates exact-unit comparison must not reject a correct API number.
    from src.maritime.agent.semantic import _verify_numeric
    assert _verify_numeric(event, "delay_hours", event.delay_hours, "Service S-AB is delayed by one minute.").status == "VERIFIED"


def test_delay_and_window_durations_are_selected_by_operational_role():
    notice = "Affected departures use a six-hour window; each voyage is delayed by two hours and 30 minutes."
    event = PartialEvent(type="SERVICE_DELAY", delay_hours=2.5,
                         evidence=[{"field_name": "delay_hours", "source_text": "two hours and 30 minutes"}])
    from src.maritime.agent.semantic import _verify_numeric
    assert _verify_numeric(event, "delay_hours", 2.5, notice).status == "VERIFIED"
    wrong = PartialEvent.model_validate({"type": "SERVICE_DELAY", "delay_hours": 6.0,
                                         "evidence": [{"field_name": "delay_hours",
                                                       "source_text": "six-hour window"}]})
    with pytest.raises((SemanticClarification, SemanticVerificationError)):
        _verify_numeric(wrong, "delay_hours", 6.0, notice)


def test_window_duration_cannot_be_reused_as_voyage_delay():
    notice = "Departures are affected during a six-hour window. Each affected voyage is delayed two hours."
    event = PartialEvent(type="SERVICE_DELAY", delay_hours=6.0,
                         evidence=[{"field_name": "delay_hours", "source_text": "six-hour window"}])
    from src.maritime.agent.semantic import _verify_numeric
    with pytest.raises((SemanticClarification, SemanticVerificationError)):
        _verify_numeric(event, "delay_hours", event.delay_hours, notice)


def test_fractional_seconds_remain_inside_timestamp_evidence():
    value = parse_temporal_evidence("2025-09-24T10:45:47.520Z", "start_time")
    assert value.isoformat() == "2025-09-24T10:45:47.520000+00:00"
    from src.maritime.agent.semantic import segment_notice
    assert len(segment_notice("Closure starts 2025-09-24T10:45:47.520Z.")) == 1


def test_iso_inclusive_date_range_uses_half_open_exclusive_boundary():
    notice = "2025-11-01 through 2025-11-03, inclusive, UTC"
    assert parse_temporal_evidence(notice, "start_time").isoformat() == "2025-11-01T00:00:00+00:00"
    assert parse_temporal_evidence(notice, "end_time").isoformat() == "2025-11-04T00:00:00+00:00"


def test_written_and_iso_date_intervals_follow_same_half_open_convention():
    written = "November 1 through November 3, 2025 UTC, inclusive"
    iso = "2025-11-01 through 2025-11-03, inclusive, UTC"
    for field, expected in (("start_time", "2025-11-01T00:00:00+00:00"),
                            ("end_time", "2025-11-04T00:00:00+00:00")):
        assert parse_temporal_evidence(written, field).isoformat() == expected
        assert parse_temporal_evidence(iso, field).isoformat() == expected


def test_explicit_timezone_offset_normalizes_and_date_range_ambiguity_clarifies():
    value = parse_temporal_evidence("2025-09-24T10:00:00+08:00", "start_time")
    assert value.isoformat() == "2025-09-24T02:00:00+00:00"
    with pytest.raises(SemanticClarification, match="final calendar date"):
        parse_temporal_evidence("2025-11-01 to 2025-11-03 UTC", "end_time")


def test_explicit_timestamp_end_is_not_advanced_by_inclusive_wording():
    notice = "2025-11-01T10:00:00Z through 2025-11-03T15:00:00Z inclusive"
    assert parse_temporal_evidence(notice, "end_time").isoformat() == "2025-11-03T15:00:00+00:00"


def test_omitted_compound_service_event_is_held_by_canonical_entity_coverage():
    from src.maritime.agent.interpretation import CanonicalEntities, prepare_events
    from src.maritime.agent.models import NoticeInterpretation

    services=[{"service_id":"SVC-A","name":"A"},{"service_id":"SVC-B","name":"B"}]
    class Repo:
        def get_ports(self): return []
        def get_services(self): return services
    notice=("SVC-A is suspended from 2025-11-01T00:00Z until 2025-11-02T00:00Z; "
            "SVC-B is suspended from 2025-11-03T00:00Z until 2025-11-04T00:00Z.")
    candidate={"type":"SERVICE_SUSPENSION","target_service_text":"SVC-A",
        "start_time":"2025-11-01T00:00:00Z","end_time":"2025-11-02T00:00:00Z",
        "semantics":"DEPARTURE_WINDOW","evidence":[
            {"field_name":"type","source_text":"is suspended"},
            {"field_name":"target_service_text","source_text":"SVC-A"},
            {"field_name":"start_time","source_text":"2025-11-01T00:00Z"},
            {"field_name":"end_time","source_text":"2025-11-02T00:00Z"},
            {"field_name":"semantics","source_text":"is suspended"}]}
    _,unresolved=prepare_events(NoticeInterpretation(events=[candidate]),"r",notice,
        require_evidence=True,entities=CanonicalEntities(Repo()))
    assert not any(item.code=="POSSIBLE_OMITTED_ENTITY_EVENT" for item in unresolved)


def test_preference_verification_does_not_classify_unextracted_notice_phrases():
    notice = "Find the earliest arrival, but additional cost must not exceed USD 500."
    checks=verify_preferences(
        {"objective": "EARLIEST_ETA"}, notice,
        [PreferenceEvidence(field_name="objective", proposed_value="EARLIEST_ETA",
                            source_text="earliest arrival")], require_evidence=True,
    )
    assert [item.field_name for item in checks]==["preferences.objective"]
