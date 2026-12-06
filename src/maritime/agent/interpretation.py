"""Interpreter boundary and canonical event validation."""
from __future__ import annotations

from math import isfinite
from datetime import datetime, timedelta
import re
from typing import Protocol

from ..phase3 import EVENT_TYPES, OPERATIONS, ScenarioError, iso, parse_time, validate_scenario
from .models import NoticeInterpretation, PartialEvent, Record, UnresolvedField, ValidatedScenario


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
        if entity_id and entity_id in self._ports:
            return entity_id
        key = (entity_id or mention or "").strip().casefold()
        matches = [row["port_id"] for row in self.ports
                   if key and (row["port_id"].casefold() == key or row.get("name", "").strip().casefold() == key)]
        if len(matches) > 1:
            raise EventValidationError(f"Event {index + 1} has an ambiguous port name.")
        return matches[0] if matches else entity_id

    def _resolve_service(
        self, entity_id: str | None, mention: str | None, index: int,
    ) -> str | None:
        if entity_id and entity_id in self._services:
            return entity_id
        key = (entity_id or mention or "").strip().casefold()
        exact = [row["service_id"] for row in self.services if key and row["service_id"].casefold() == key]
        if len(exact) == 1:
            return exact[0]
        if mention:
            parts = [part.strip().casefold() for part in re.split(r"\s+(?:to|→)\s+", mention, maxsplit=1)]
            if len(parts) == 2:
                origins = {row.get("port_id") for row in self.ports
                           if row.get("name", "").strip().casefold() == parts[0]}
                destinations = {row.get("port_id") for row in self.ports
                                if row.get("name", "").strip().casefold() == parts[1]}
                matches = [row["service_id"] for row in self.services
                           if row.get("origin_port_id") in origins and row.get("destination_port_id") in destinations]
                if len(matches) > 1:
                    raise EventValidationError(f"Event {index + 1} has an ambiguous service route.")
                if len(matches) == 1:
                    return matches[0]
        return entity_id

    @staticmethod
    def _unique_ids(rows: list[dict], key: str) -> set[str]:
        ids = {row[key] for row in rows}
        if len(ids) != len(rows):
            raise EventValidationError("Canonical entity IDs are ambiguous.")
        return ids

    def validate(self, scenario_id: str, events: list[Record]) -> ValidatedScenario:
        for index, event in enumerate(events):
            field = "target_port_id" if event["type"] == "PORT_CLOSURE" else "target_service_id"
            ids = self._ports if field == "target_port_id" else self._services
            if event[field] not in ids:
                raise EventValidationError(f"Event {index + 1} has an unknown {field}. Supply a canonical ID.")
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
) -> tuple[list[Record], list[UnresolvedField]]:
    unresolved = {(item.event_index, item.field): item for item in interpretation.unresolved_fields}
    events = []
    if not interpretation.events and not unresolved:
        unresolved[None, "events"] = UnresolvedField(
            field="events", question="What disruption should be analyzed?"
        )
    for index, raw_candidate in enumerate(interpretation.events):
        label = f"Event {index + 1}"
        candidate = entities.resolve(raw_candidate, index) if entities else raw_candidate
        for item in candidate.evidence:
            if item.source_text not in notice:
                raise EventValidationError(f"{label} includes evidence absent from the notice.")
            if item.source_start is not None or item.source_end is not None:
                if item.source_start is None or item.source_end is None or not (
                    0 <= item.source_start < item.source_end <= len(notice)
                    and notice[item.source_start:item.source_end] == item.source_text
                ):
                    raise EventValidationError(f"{label} has invalid evidence offsets.")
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
            unresolved.setdefault((index, key), UnresolvedField(
                event_index=index, field=key, question=f"{label}: {_QUESTIONS[key]}"
            ))
        events.append({"event_id": f"{request_id}-event-{index + 1:03d}", **values})
    return events, list(unresolved.values())


def validate_extracted_preferences(preferences: dict, notice: str) -> None:
    text = notice.casefold()
    supported_phrases = {
        "MIN_COST": ("minimize cost", "lowest cost", "cheapest", "least cost"),
        "EARLIEST_ETA": ("arrive as early", "earliest arrival", "fastest", "soonest"),
        "MIN_LEGS": ("fewest legs", "minimize legs", "minimum legs", "fewest sailings"),
        "ROUTE": ("different routes", "diverse routes", "different route options"),
        "NONE": ("no route diversity",),
    }
    for key, value in preferences.items():
        if key in {"objective", "diversity_mode"}:
            phrases = supported_phrases.get(value, ())
            if not any(phrase in text for phrase in phrases):
                raise EventValidationError(f"Extracted {key} has no supporting notice phrase.")
        elif key in {"top_k", "max_transfers"}:
            if str(value) not in re.findall(r"\d+", notice):
                raise EventValidationError(f"Extracted {key} has no supporting number in the notice.")
        elif key == "max_additional_cost_usd":
            if str(value) not in notice and "$" + str(value) not in notice:
                raise EventValidationError("Extracted cost limit has no supporting amount in the notice.")
        elif key == "latest_arrival":
            if value not in notice:
                raise EventValidationError("Extracted latest_arrival has no exact timestamp in the notice.")
        else:
            raise EventValidationError(f"Unsupported extracted preference field {key}.")
