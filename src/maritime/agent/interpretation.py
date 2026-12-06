"""Interpreter boundary and canonical event validation."""
from __future__ import annotations

from math import isfinite
from datetime import datetime, timedelta
import re
from typing import Protocol

from ..phase3 import EVENT_TYPES, OPERATIONS, ScenarioError, iso, parse_time, validate_scenario
from .models import FieldVerification, NoticeInterpretation, PartialEvent, Record, UnresolvedField, ValidatedScenario
from .semantic import (
    SemanticClarification, SemanticVerificationError, supported_disruption_clauses,
    verify_event, verify_preferences,
)


class NoticeInterpreter(Protocol):
    @property
    def identity(self) -> str: ...

    @property
    def mode(self) -> str: ...

    def interpret(self, notice: str) -> NoticeInterpretation: ...


class MockNoticeInterpreter:
    """Returns an injected development result without interpreting the notice."""

    identity = "MockNoticeInterpreter/v1"
    mode = "MOCK_STRUCTURED_INPUT"

    def __init__(self, interpretation: NoticeInterpretation):
        self._interpretation = interpretation.model_copy(deep=True)

    def interpret(self, notice: str) -> NoticeInterpretation:
        return self._interpretation.model_copy(deep=True)


class EventValidationError(ValueError):
    """Safe, actionable validation error for interpreted event data."""


class EntityResolutionIssue(EventValidationError):
    def __init__(self, event_index: int, field: str, code: str, question: str,
                 candidates: list[Record] | None = None):
        super().__init__(question)
        self.event_index = event_index
        self.field = field
        self.code = code
        self.question = question
        self.candidates = candidates or []


class CanonicalDataError(EventValidationError):
    """Canonical entity data cannot support deterministic resolution."""


class EntitySource(Protocol):
    def get_ports(self) -> list[dict]: ...

    def get_services(self) -> list[dict]: ...


class CanonicalEntities:
    """Resolve exact IDs and case-insensitive canonical names through the repository."""

    def __init__(self, repository: EntitySource):
        self.ports = repository.get_ports()
        self.services = repository.get_services()
        self._ports = self._unique_ids(self.ports, "port_id")
        self._services = self._unique_ids(self.services, "service_id")

    def resolve(self, event: PartialEvent, index: int) -> PartialEvent:
        values = event.model_dump()
        if event.type == "PORT_CLOSURE":
            values["target_port_id"] = self._resolve_port(event.target_port_id, event.target_port_text, index)
        elif event.type in {"SERVICE_SUSPENSION", "SERVICE_DELAY"}:
            values["target_service_id"] = self._resolve_service(
                event.target_service_id, event.target_service_text, index
            )
        return PartialEvent.model_validate(values)

    def _resolve_port(self, entity_id: str | None, mention: str | None, index: int) -> str | None:
        id_match = next((row["port_id"] for row in self.ports
                         if entity_id and row["port_id"].casefold() == entity_id.strip().casefold()), None)
        text_matches = [row for row in self.ports if mention and (
            row["port_id"].casefold() == mention.strip().casefold()
            or (row.get("name") or "").strip().casefold() == mention.strip().casefold()
        )]
        text_ids = {row["port_id"] for row in text_matches}
        if len(text_ids) > 1:
            raise EntityResolutionIssue(index, "target_port_id", "AMBIGUOUS_PORT",
                                        f"Event {index + 1} port mention is ambiguous.", text_matches)
        text_match = next(iter(text_ids), None)
        if entity_id and id_match is None:
            raise EntityResolutionIssue(index, "target_port_id", "UNKNOWN_PORT",
                                        f"Event {index + 1} refers to an unknown canonical port ID.")
        if mention and text_match is None:
            raise EntityResolutionIssue(index, "target_port_id", "UNKNOWN_PORT",
                                        f"Event {index + 1} port mention could not be resolved.")
        if id_match and text_match and id_match != text_match:
            raise EntityResolutionIssue(index, "target_port_id", "CONFLICTING_ENTITY",
                                        f"Event {index + 1} port ID and name identify different ports.",
                                        [row for row in self.ports if row["port_id"] in {id_match, text_match}])
        resolved = id_match or text_match
        if resolved is None:
            raise EntityResolutionIssue(index, "target_port_id", "UNKNOWN_PORT",
                                        f"Event {index + 1}: which canonical port is affected?")
        return resolved

    def _resolve_service(
        self, entity_id: str | None, mention: str | None, index: int,
    ) -> str | None:
        id_match = next((row["service_id"] for row in self.services
                         if entity_id and row["service_id"].casefold() == entity_id.strip().casefold()), None)
        text = (mention or "").strip()
        text_matches = [row for row in self.services if text and (
            row["service_id"].casefold() == text.casefold()
            or (row.get("name") or "").strip().casefold() == text.casefold()
        )]
        if mention and not text_matches:
            parts = [part.strip().casefold() for part in re.split(r"\s+(?:to|→)\s+", mention, maxsplit=1)]
            if len(parts) == 2:
                origins = {row["port_id"] for row in self.ports if
                           row["port_id"].casefold() == parts[0] or (row.get("name") or "").strip().casefold() == parts[0]}
                destinations = {row["port_id"] for row in self.ports if
                                row["port_id"].casefold() == parts[1] or (row.get("name") or "").strip().casefold() == parts[1]}
                text_matches = [row for row in self.services
                                if row.get("origin_port_id") in origins and row.get("destination_port_id") in destinations]
        if entity_id and id_match is None:
            raise EntityResolutionIssue(index, "target_service_id", "UNKNOWN_SERVICE",
                                        f"Event {index + 1} refers to an unknown canonical service ID.")
        if mention and not text_matches:
            raise EntityResolutionIssue(index, "target_service_id", "UNKNOWN_SERVICE",
                                        f"Event {index + 1} service mention could not be resolved.")
        text_ids = {row["service_id"] for row in text_matches}
        if len(text_ids) > 1:
            raise EntityResolutionIssue(index, "target_service_id", "AMBIGUOUS_SERVICE",
                                        f"Event {index + 1} service mention is ambiguous; it matches multiple services.",
                                        text_matches)
        text_match = next(iter(text_ids), None)
        if id_match and text_match and id_match != text_match:
            raise EntityResolutionIssue(index, "target_service_id", "CONFLICTING_ENTITY",
                                        f"Event {index + 1} service ID and mention identify different services.",
                                        [row for row in self.services if row["service_id"] in {id_match, text_match}])
        resolved = id_match or text_match
        if resolved is None:
            raise EntityResolutionIssue(index, "target_service_id", "UNKNOWN_SERVICE",
                                        f"Event {index + 1}: which canonical service is affected?")
        return resolved

    @staticmethod
    def _unique_ids(rows: list[dict], key: str) -> set[str]:
        try:
            ids = {row[key] for row in rows}
        except (KeyError, TypeError) as exc:
            raise CanonicalDataError("Canonical entity rows are missing required identifier fields.") from exc
        if len(ids) != len(rows) or any(not isinstance(item, str) or not item for item in ids):
            raise CanonicalDataError("Canonical entity identifiers are duplicate or invalid.")
        return ids

    def validate(self, scenario_id: str, events: list[Record]) -> ValidatedScenario:
        for index, event in enumerate(events):
            field = "target_port_id" if event["type"] == "PORT_CLOSURE" else "target_service_id"
            ids = self._ports if field == "target_port_id" else self._services
            canonical = next((item for item in ids if item.casefold() == str(event[field]).casefold()), None)
            if canonical is None:
                entity = "port" if field == "target_port_id" else "service"
                raise EntityResolutionIssue(index, field, f"UNKNOWN_{entity.upper()}",
                                            f"Event {index + 1}: clarify the canonical {entity}.")
            event[field] = canonical
        try:
            normalized = validate_scenario(
                {"schema_version": "1.0", "scenario_id": scenario_id, "events": events},
                self.ports, self.services,
            )
        except ScenarioError as exc:
            raise EventValidationError("Phase 3 rejected the canonical scenario.") from exc
        return ValidatedScenario.model_validate(normalized)


_QUESTIONS = {
    "type": "What type of disruption occurred?",
    "start_time": "When does the disruption start, including its timezone?",
    "end_time": "When does the disruption end, including its timezone?",
    "target_port_id": "Which canonical port ID is affected?",
    "target_service_id": "Which canonical service ID is affected?",
    "affected_operations": "Which operations are closed: arrival, departure, or transshipment?",
    "semantics": "Does the service window apply to scheduled departures?",
    "delay_hours": "How many hours is the service delayed?",
}


def prepare_events(
    interpretation: NoticeInterpretation, request_id: str, notice: str, *, require_evidence: bool = False,
    entities: CanonicalEntities | None = None,
    verification_sink: list[FieldVerification] | None = None,
) -> tuple[list[Record], list[UnresolvedField]]:
    unresolved = {(item.event_index, item.field): item for item in interpretation.unresolved_fields}
    events = []
    if not interpretation.events and not unresolved:
        unresolved[None, "events"] = UnresolvedField(
            field="events", question="What disruption should be analyzed?"
        )
    for index, raw_candidate in enumerate(interpretation.events):
        label = f"Event {index + 1}"
        for missing_field in raw_candidate.unresolved_fields:
            unresolved.setdefault((index, missing_field), UnresolvedField(
                event_index=index, field=missing_field,
                question=f"{label}: {_QUESTIONS.get(missing_field, 'Please clarify this event detail.')}",
                code="MODEL_REPORTED_UNRESOLVED",
            ))
        candidate = raw_candidate
        if entities:
            try:
                candidate = entities.resolve(raw_candidate, index)
            except EntityResolutionIssue as exc:
                unresolved.setdefault((index, exc.field), UnresolvedField(
                    event_index=index, field=exc.field, code=exc.code,
                    question=exc.question, candidates=exc.candidates,
                ))
        for item in candidate.evidence:
            if item.source_text not in notice:
                raise EventValidationError(f"{label} includes evidence absent from the notice.")
            if item.source_start is not None or item.source_end is not None:
                if item.source_start is None or item.source_end is None or not (
                    0 <= item.source_start < item.source_end <= len(notice)
                    and notice[item.source_start:item.source_end] == item.source_text
                ):
                    raise EventValidationError(f"{label} has invalid evidence offsets.")
        if require_evidence:
            try:
                checks = verify_event(candidate, notice, index)
                if verification_sink is not None:
                    verification_sink.extend(checks)
            except SemanticClarification as exc:
                key = (index, exc.field)
                unresolved[key] = UnresolvedField(
                    event_index=index, field=exc.field, question=exc.question, code=exc.code,
                )
            except SemanticVerificationError as exc:
                raise EventValidationError(str(exc)) from exc
        unsupported = set(interpretation.unsupported_conditions + candidate.unsupported_conditions)
        if unsupported:
            raise EventValidationError(f"Unsupported operational conditions were identified: {', '.join(sorted(unsupported))}")
        values = candidate.model_dump(mode="json", exclude={"source_spans"}, exclude_none=True)
        values.pop("target_port_text", None)
        values.pop("target_service_text", None)
        values.pop("start_time_text", None)
        values.pop("end_time_text", None)
        values.pop("duration_hours", None)
        values.pop("evidence", None)
        values.pop("unresolved_fields", None)
        values.pop("unsupported_conditions", None)
        kind = candidate.type
        if kind is not None and kind not in EVENT_TYPES:
            raise EventValidationError(f"{label} specifies an unsupported type.")
        if any(not 0 <= span.start < span.end <= len(notice) for span in candidate.source_spans):
            raise EventValidationError(f"{label} has an invalid source span.")
        time_values = {"start_time": candidate.start_time, "end_time": candidate.end_time}
        for field_name, field_value in tuple(time_values.items()):
            if field_value is None:
                continue
            try:
                parsed = datetime.fromisoformat(field_value.replace("Z", "+00:00"))
            except ValueError:
                continue  # The Phase 3 parser below reports malformed timestamps as invalid.
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                time_values[field_name] = None
                values.pop(field_name, None)
                unresolved.setdefault((index, field_name), UnresolvedField(
                    event_index=index, field=field_name,
                    question=f"{label}: provide the {field_name.replace('_', ' ')} timezone.",
                ))
        try:
            start = parse_time(time_values["start_time"]) if time_values["start_time"] is not None else None
            end = parse_time(time_values["end_time"]) if time_values["end_time"] is not None else None
        except (ScenarioError, OverflowError) as exc:
            raise EventValidationError(f"{label} requires valid timezone-aware timestamps.") from exc
        if start is not None and end is not None and start >= end:
            raise EventValidationError(f"{label} must have a positive duration.")
        if start is not None:
            values["start_time"] = iso(start)
        if end is not None:
            values["end_time"] = iso(end)
        if candidate.duration_hours is not None:
            if start is None or end is not None:
                raise EventValidationError(f"{label} duration requires an explicit start and no explicit end.")
            end = start + timedelta(hours=candidate.duration_hours)
            values["end_time"] = iso(end)
            if verification_sink is not None:
                duration_evidence = [item for item in candidate.evidence if item.field_name == "duration_hours"]
                verification_sink.append(FieldVerification(
                    field_name="end_time", proposed_value=None, derived_value=iso(end),
                    evidence=duration_evidence, status="VERIFIED", reason_code="START_PLUS_DURATION",
                ))
        for field_name, field_value in (
            ("type", candidate.type), ("target_port_id", candidate.target_port_id),
            ("target_service_id", candidate.target_service_id), ("start_time", candidate.start_time),
            ("end_time", candidate.end_time or (iso(end) if end else None)),
            ("affected_operations", candidate.affected_operations), ("delay_hours", candidate.delay_hours),
        ):
            evidence_names = {
                "target_port_id": {"target_port_id", "target_port_text"},
                "target_service_id": {"target_service_id", "target_service_text"},
                "start_time": {"start_time", "start_time_text"},
                "end_time": {"end_time", "end_time_text", "duration_hours"},
            }.get(field_name, {field_name})
            if (require_evidence and field_value is not None
                    and not any(item.field_name in evidence_names for item in candidate.evidence)):
                raise EventValidationError(f"{label} field {field_name} lacks notice evidence.")
        operations = candidate.affected_operations
        if operations is not None and (
            not operations or not set(operations) <= OPERATIONS or len(set(operations)) != len(operations)
        ):
            raise EventValidationError(f"{label} has invalid or duplicate operation scope.")
        if candidate.semantics not in (None, "DEPARTURE_WINDOW"):
            raise EventValidationError(f"{label} has unsupported service semantics.")
        delay = candidate.delay_hours
        if delay is not None:
            try:
                valid_delay = isfinite(delay) and delay >= 0
            except OverflowError:
                valid_delay = False
            if not valid_delay:
                raise EventValidationError(f"{label} requires finite, nonnegative delay hours.")
        for key in ("target_port_id", "target_service_id"):
            if key in values and not values[key].strip():
                del values[key]
        required = {"type", "start_time", "end_time"}
        forbidden = set()
        if kind == "PORT_CLOSURE":
            required.update(("target_port_id", "affected_operations"))
            forbidden.update(("target_service_id", "semantics", "delay_hours"))
        elif kind is not None:
            required.update(("target_service_id", "semantics"))
            forbidden.update(("target_port_id", "affected_operations"))
            if kind == "SERVICE_DELAY":
                required.add("delay_hours")
            else:
                forbidden.add("delay_hours")
        if forbidden.intersection(values):
            raise EventValidationError(f"{label} contains fields incompatible with its type.")
        missing_required = required - values.keys()
        if candidate.duration_hours is not None:
            missing_required.discard("end_time")
        for key in sorted(missing_required):
            code = {
                "start_time": "MISSING_START_TIME", "end_time": "MISSING_END_TIME",
                "target_port_id": "UNKNOWN_PORT", "target_service_id": "UNKNOWN_SERVICE",
                "affected_operations": "MISSING_OPERATION_SCOPE", "delay_hours": "MISSING_DELAY_DURATION",
            }.get(key, "MISSING_REQUIRED_FIELD")
            unresolved.setdefault((index, key), UnresolvedField(
                event_index=index, field=key, question=f"{label}: {_QUESTIONS[key]}", code=code,
            ))
        events.append({"event_id": f"{request_id}-event-{index + 1:03d}", **values})
    if require_evidence:
        clauses = supported_disruption_clauses(notice)
        if len(clauses) > len(interpretation.events):
            unresolved.setdefault((None, "event_completeness"), UnresolvedField(
                field="event_completeness", code="POSSIBLE_OMITTED_EVENT",
                question="The notice appears to describe more than one disruption. Confirm that every event has been included.",
            ))
        signatures = [(
            event.get("type"), event.get("target_port_id") or event.get("target_port_text", "").casefold(),
            event.get("target_service_id") or event.get("target_service_text", "").casefold(),
            event.get("start_time"), event.get("end_time"), event.get("delay_hours"),
        ) for event in events]
        if len(signatures) != len(set(map(repr, signatures))):
            raise EventValidationError("The interpretation duplicates a disruption event.")
    return events, list(unresolved.values())


def validate_extracted_preferences(
    preferences: dict, notice: str, evidence=None, *, require_evidence: bool = False,
) -> list[FieldVerification]:
    try:
        return verify_preferences(preferences, notice, evidence or [], require_evidence=require_evidence)
    except SemanticVerificationError as exc:
        raise EventValidationError(str(exc)) from exc
