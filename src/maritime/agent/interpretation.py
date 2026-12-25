"""Interpreter boundary and canonical event validation."""
from __future__ import annotations

from math import isclose, isfinite
from datetime import datetime, timedelta
from typing import Protocol

from ..phase3 import EVENT_TYPES, OPERATIONS, ScenarioError, iso, parse_time, validate_scenario
from ..recovery_preferences import RecoveryPreferences
from .entity_linking import EntityLinker
from .models import (
    EventEvidence, FieldVerification, FollowUpInterpretation, NoticeInterpretation, PartialEvent, Record,
    UnresolvedField, ValidatedScenario,
)


class NoticeInterpreter(Protocol):
    @property
    def identity(self) -> str: ...

    @property
    def mode(self) -> str: ...

    def interpret(self, notice: str) -> NoticeInterpretation: ...


class FollowUpInterpreter(Protocol):
    def interpret_followup(self, context: dict) -> tuple[FollowUpInterpretation, dict]: ...


class ScriptedFollowUpInterpreter:
    """Deterministic test adapter for proposed contextual clarification updates."""
    identity = "ScriptedFollowUpInterpreter/v1"
    max_attempts = 0

    def __init__(self, outputs):
        self._outputs = list(outputs)
        self.calls: list[dict] = []

    def interpret_followup(self, context: dict) -> tuple[FollowUpInterpretation, dict]:
        self.calls.append(context)
        if not self._outputs:
            raise RuntimeError("No scripted follow-up output remains.")
        result = self._outputs.pop(0)
        if callable(result):
            result = result(context)
        parsed = result if isinstance(result, FollowUpInterpretation) else FollowUpInterpretation.model_validate(result)
        return parsed, {"status": "SUCCEEDED", "attempts": [], "attempt_count": 0,
                        "usage_metadata": None, "interpreter": self.identity}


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
    """Link entities and validate the unchanged canonical scenario contract."""

    def __init__(self, repository: EntitySource):
        self.ports = repository.get_ports()
        self.services = repository.get_services()
        self._ports = self._unique_ids(self.ports, "port_id")
        self._services = self._unique_ids(self.services, "service_id")
        get_metadata = getattr(repository, "get_port_entity_metadata", None)
        self.linker = EntityLinker(self.ports, self.services, get_metadata() if get_metadata else ())

    def resolve(self, event: PartialEvent, index: int, evidence: list | None = None) -> PartialEvent:
        if event.type == "PORT_CLOSURE":
            field, label, mention = "target_port_id", "port", event.target_port_text
            link = self.linker.port(mention, entity_id=event.target_port_id,
                                    country=event.target_country_hint, region=event.target_region_hint,
                                    location_type=event.target_location_type)
        elif event.type in {"SERVICE_SUSPENSION", "SERVICE_DELAY"}:
            field, label, mention = "target_service_id", "service", event.target_service_text
            link = self.linker.service(mention, entity_id=event.target_service_id,
                                       country=event.target_country_hint, region=event.target_region_hint,
                                       location_type=event.target_location_type)
        else:
            return event
        if evidence is not None:
            evidence.append({"event_index": index, "field": field, "mention": mention,
                             "supplied_id": getattr(event, field), **link.evidence()})
        if link.canonical_id:
            return event.model_copy(update={field: link.canonical_id})
        if link.reason == "ID_MENTION_CONFLICT":
            code, detail = "CONFLICTING_ENTITY", f"The ID and mention identify different {label}s."
        elif link.reason == "GEOGRAPHIC_CONFLICT":
            code, detail = "CONFLICTING_ENTITY", "The location and geographic hints do not agree."
        elif link.outcome == "AMBIGUOUS":
            code, detail = f"AMBIGUOUS_{label.upper()}", "The match is ambiguous. Please confirm the intended candidate."
        else:
            code, detail = f"UNKNOWN_{label.upper()}", "Provide an operational port code or service ID."
        raise EntityResolutionIssue(index, field, code, f"Event {index + 1}: {detail}", link.candidates)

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


def unexplained_conditions(interpretation: NoticeInterpretation,
                           extra_conditions: list[str] | None = None,
                           notice: str | None = None) -> list[str]:
    """Return unsupported conditions as reported by the interpreter.

    Preference separation and prompt-injection handling belong to the LLM. This
    boundary deliberately does not infer either meaning from source wording.
    """
    del notice
    return [value.strip() for value in interpretation.unsupported_conditions + list(extra_conditions or [])
            if isinstance(value, str) and value.strip()]


_QUESTIONS = {
    "type": "What type of disruption occurred?",
    "start_time": "When does the disruption start, including its timezone?",
    "end_time": "When does the disruption end, including its timezone?",
    "target_port_id": "Which port is affected? Give its name, country or region, or canonical ID.",
    "target_service_id": "Which service is affected? Give its name, route, or canonical ID.",
    "affected_operations": "Which operations are closed: arrival, departure, or transshipment?",
    "semantics": "Does the service window apply to scheduled departures?",
    "delay_hours": "How long is the service delayed? Include a unit such as minutes, hours, or days.",
    "duration": "What is the disruption duration and unit?",
    "affected_operations": "Which operations are restricted: arrival, departure, or transshipment?",
    "preferences.objective": "Which recovery objective should take priority?",
}


_HOURS_PER_UNIT = {"MINUTES": 1 / 60, "HOURS": 1, "DAYS": 24}


def quantity_in_hours(value, unit: str | None, components, *, field: str, event_index: int,
                      unresolved: dict) -> float | None:
    """Convert structured value/unit pairs deterministically; never parse notice text."""
    has_pair = value is not None or unit is not None
    if components and has_pair:
        raise EventValidationError(f"Event {event_index + 1} has both scalar and compound {field} values.")
    if components:
        amount = 0.0
        for component in components:
            number = component.value
            if isinstance(number, bool) or not isfinite(float(number)) or number < 0:
                raise EventValidationError(f"Event {event_index + 1} has an invalid {field} quantity.")
            amount += float(number) * _HOURS_PER_UNIT[component.unit]
        if field in {"duration", "duration_hours"} and amount <= 0:
            raise EventValidationError(f"Event {event_index + 1} duration must be positive.")
        return amount
    if not has_pair:
        return None
    if value is None or unit is None:
        uncertain = unit is None and value is not None
        unresolved.setdefault((event_index, field), UnresolvedField(
            event_index=event_index, field=field,
            kind="AMBIGUOUS" if uncertain else "MISSING",
            code=f"{'AMBIGUOUS' if uncertain else 'MISSING'}_{field.upper()}_UNIT",
            question=(f"Event {event_index + 1}: clarify the unit for {field}." if uncertain
                      else f"Event {event_index + 1}: provide the numeric {field} amount."),
        ))
        return None
    if isinstance(value, bool) or not isfinite(float(value)) or value < 0:
        raise EventValidationError(f"Event {event_index + 1} has an invalid {field} quantity.")
    amount = float(value) * _HOURS_PER_UNIT[unit]
    if field in {"duration", "duration_hours"} and amount <= 0:
        raise EventValidationError(f"Event {event_index + 1} duration must be positive.")
    return amount


def normalize_requested_objectives(interpretation: NoticeInterpretation) -> tuple[dict, list[UnresolvedField]]:
    """Map a single requested objective to the legacy preference contract."""
    preferences = dict(interpretation.extracted_preferences)
    objectives = list(dict.fromkeys(interpretation.requested_objectives))
    if len(objectives) > 1:
        unresolved = UnresolvedField(
            field="preferences.objective", kind="AMBIGUOUS", code="CONFLICTING_OBJECTIVES",
            question="Which recovery objective should take priority?",
            candidates=[{"objective": value} for value in objectives],
        )
        preferences.pop("objective", None)
        return preferences, [unresolved]
    if objectives:
        current = preferences.get("objective")
        if current is not None and current != objectives[0]:
            return preferences, [UnresolvedField(
                field="preferences.objective", kind="AMBIGUOUS", code="CONFLICTING_OBJECTIVES",
                question="Which recovery objective should take priority?",
                candidates=[{"objective": current}, {"objective": objectives[0]}],
            )]
        preferences["objective"] = objectives[0]
    return preferences, []


def prepare_events(
    interpretation: NoticeInterpretation, request_id: str, notice: str, *, require_evidence: bool = False,
    entities: CanonicalEntities | None = None,
    verification_sink: list[FieldVerification] | None = None,
    entity_link_sink: list[Record] | None = None,
) -> tuple[list[Record], list[UnresolvedField]]:
    unresolved = {(item.event_index, item.field): item for item in (
        interpretation.unresolved_fields + interpretation.missing_information + interpretation.ambiguous_information
    )}
    events = []
    if not interpretation.events and not unresolved:
        unresolved[None, "events"] = UnresolvedField(
            field="event_confirmation", question=(
                "Did an active maritime disruption occur? Describe what happened, or say there was no disruption."
            )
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
        if candidate.type == "PORT_CLOSURE" and candidate.semantics is not None:
            # Service semantics are inapplicable to port closures; the closure's
            # operation scope is represented by affected_operations.
            candidate = candidate.model_copy(update={"semantics": None})
        duration_hours = quantity_in_hours(
            candidate.duration_value, candidate.duration_unit, candidate.duration_components,
            field="duration_hours", event_index=index, unresolved=unresolved,
        )
        if candidate.duration_hours is not None:
            if duration_hours is not None and not isclose(duration_hours, candidate.duration_hours, rel_tol=1e-9, abs_tol=1e-9):
                raise EventValidationError(f"{label} has inconsistent duration quantities.")
            duration_hours = candidate.duration_hours
        delay_hours = quantity_in_hours(
            candidate.delay_value, candidate.delay_unit, candidate.delay_components,
            field="delay_hours", event_index=index, unresolved=unresolved,
        )
        if candidate.delay_hours is not None:
            if delay_hours is not None and not isclose(delay_hours, candidate.delay_hours, rel_tol=1e-9, abs_tol=1e-9):
                raise EventValidationError(f"{label} has inconsistent delay quantities.")
            delay_hours = candidate.delay_hours
        values = candidate.model_dump(mode="json", exclude={"source_spans"}, exclude_none=True)
        values.pop("target_port_text", None)
        values.pop("target_service_text", None)
        values.pop("start_time_text", None)
        values.pop("end_time_text", None)
        values.pop("duration_hours", None)
        values.pop("duration_value", None)
        values.pop("duration_unit", None)
        values.pop("duration_components", None)
        values.pop("delay_value", None)
        values.pop("delay_unit", None)
        values.pop("delay_components", None)
        values.pop("excluded_operations", None)
        values.pop("operation_scope_status", None)
        values.pop("target_country_hint", None)
        values.pop("target_region_hint", None)
        values.pop("target_location_type", None)
        values.pop("evidence", None)
        values.pop("unresolved_fields", None)
        values.pop("unsupported_conditions", None)
        kind = candidate.type
        if kind is not None and kind not in EVENT_TYPES:
            raise EventValidationError(f"{label} specifies an unsupported type.")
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
        if duration_hours is not None:
            if start is not None:
                calculated_end = start + timedelta(hours=duration_hours)
                if end is not None and not isclose((end - start).total_seconds(), duration_hours * 3600,
                                                   rel_tol=1e-9, abs_tol=1e-6):
                    raise EventValidationError(f"{label} duration conflicts with the explicit interval.")
                if end is None:
                    end = calculated_end
                    values["end_time"] = iso(end)
        operations = candidate.affected_operations
        exclusions = candidate.excluded_operations
        if len(set(exclusions)) != len(exclusions):
            raise EventValidationError(f"{label} has duplicate excluded operations.")
        if operations and set(operations).intersection(exclusions):
            raise EventValidationError(f"{label} marks an operation both restricted and open.")
        if candidate.operation_scope_status in {"UNKNOWN", "AMBIGUOUS"}:
            unresolved.setdefault((index, "affected_operations"), UnresolvedField(
                event_index=index, field="affected_operations",
                kind="AMBIGUOUS" if candidate.operation_scope_status == "AMBIGUOUS" else "MISSING",
                code=("AMBIGUOUS_OPERATION_SCOPE" if candidate.operation_scope_status == "AMBIGUOUS"
                      else "MISSING_OPERATION_SCOPE"),
                question=f"{label}: {_QUESTIONS['affected_operations']}",
            ))
        elif candidate.operation_scope_status in {"EXPLICIT", "UNAMBIGUOUS"} and not operations:
            raise EventValidationError(f"{label} claims a complete operation scope but provides none.")
        if operations == []:
            values.pop("affected_operations", None)
            unresolved.setdefault((index, "affected_operations"), UnresolvedField(
                event_index=index, field="affected_operations",
                question=f"{label}: {_QUESTIONS['affected_operations']}", code="MISSING_OPERATION_SCOPE",
            ))
            operations = None
        if operations is not None and (not set(operations) <= OPERATIONS or len(set(operations)) != len(operations)):
            raise EventValidationError(f"{label} has invalid or duplicate operation scope.")
        if candidate.semantics not in (None, "DEPARTURE_WINDOW"):
            raise EventValidationError(f"{label} has unsupported service semantics.")
        delay = delay_hours
        if delay is not None:
            try:
                valid_delay = isfinite(delay) and delay >= 0
            except OverflowError:
                valid_delay = False
            if not valid_delay:
                raise EventValidationError(f"{label} requires finite, nonnegative delay hours.")
            # Phase 3 and Phase 4 consume the existing canonical hours field.
            # Convert only the structured quantity; never re-read notice text.
            values["delay_hours"] = float(delay)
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
        if entities:
            try:
                linked = entities.resolve(candidate, index, entity_link_sink)
                for field in ("target_port_id", "target_service_id"):
                    if getattr(linked, field):
                        values[field] = getattr(linked, field)
            except EntityResolutionIssue as exc:
                values.pop(exc.field, None)
                prior = unresolved.get((index, exc.field))
                candidates = exc.candidates or (prior.candidates if prior else [])
                unresolved[(index, exc.field)] = UnresolvedField(
                    event_index=index, field=exc.field,
                    kind=(prior.kind if prior and prior.candidates else "MISSING"),
                    code=(prior.code if prior and prior.candidates and not exc.candidates else exc.code),
                    question=(prior.question if prior and prior.candidates and not exc.candidates else exc.question),
                    candidates=candidates,
                )
        missing_required = required - values.keys()
        if duration_hours is not None and start is not None:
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
    return events, list(unresolved.values())


def validate_extracted_preferences(
    preferences: dict, notice: str, evidence=None, *, require_evidence: bool = False,
) -> list[FieldVerification]:
    del notice, evidence, require_evidence
    RecoveryPreferences.from_mapping(preferences)
    return []
