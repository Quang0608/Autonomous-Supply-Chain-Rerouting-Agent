"""Conservative, field-specific verification for LLM-proposed notice facts.

This is a bounded grammar for operational notices, not a general entailment engine.
Values outside the supported grammar are held for clarification.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from dataclasses import dataclass
import re

from ..phase3 import ScenarioError, iso, parse_time
from .models import EventEvidence, FieldVerification, PartialEvent, PreferenceEvidence


class SemanticVerificationError(ValueError):
    """A proposed executable value contradicts its source evidence."""


class SemanticClarification(ValueError):
    def __init__(self, field: str, question: str, code: str = "AMBIGUOUS_SOURCE"):
        super().__init__(question)
        self.field = field
        self.question = question
        self.code = code


_FIELD_ALIASES = {
    "type": {"type"},
    "target_port_id": {"target_port_id", "target_port_text"},
    "target_service_id": {"target_service_id", "target_service_text"},
    "start_time": {"start_time", "start_time_text"},
    "end_time": {"end_time", "end_time_text", "duration_hours"},
    "duration_hours": {"duration_hours"},
    "delay_hours": {"delay_hours"},
    "affected_operations": {"affected_operations"},
    "semantics": {"semantics"},
}
_ALLOWED_EVIDENCE_FIELDS = set().union(*_FIELD_ALIASES.values())


@dataclass(frozen=True)
class Clause:
    start: int
    end: int
    text: str


_COORDINATED_EVENT = re.compile(
    r"\band\s+(?=(?:the\s+)?(?:port|service)\s+[A-Za-z0-9][\w.'-]*(?:\s+[A-Za-z0-9][\w.'-]*){0,2}\s+"
    r"(?:(?:is|was|will\s+be)\s+)?(?:closed|closes?|closure|suspended|suspends?|suspension|"
    r"delayed|delays?|delay|restricted|restricts?|restriction)\b)"
    r"|\band\s+(?=[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,2}\s+"
    r"(?:(?:is|was|will\s+be)\s+)?(?:closed|closes?|closure|suspended|suspends?|suspension|"
    r"delayed|delays?|delay|restricted|restricts?|restriction)\b)", re.I,
)


def segment_notice(text: str) -> list[Clause]:
    """One clause splitter for evidence, negation scope, and completeness checks.

    Decimal points and ISO fractional-second dots are retained. Supported event
    coordination splits only when the conjunction introduces a new named target
    followed by another disruption predicate; operation lists remain together.
    """
    delimiters: list[tuple[int, int]] = []
    for match in re.finditer(r";|\bthen\b", text, re.I):
        delimiters.append((match.start(), match.end()))
    for match in re.finditer(r"\.", text):
        before = text[match.start() - 1] if match.start() else ""
        after = text[match.end()] if match.end() < len(text) else ""
        if before.isdigit() and after.isdigit():
            continue
        if not after or after.isspace():
            delimiters.append((match.start(), match.end()))
    for match in _COORDINATED_EVENT.finditer(text):
        left_is_event = bool(_event_kind(text[:match.start()]))
        right_is_event = bool(_event_kind(text[match.end():]))
        # ``Singapore and Rotterdam close...`` coordinates targets for one
        # predicate; ``Singapore closes... and Rotterdam closes...`` repeats
        # the predicate and forms two event clauses.
        if left_is_event and right_is_event:
            delimiters.append((match.start(), match.end()))
    delimiters.sort()
    merged: list[tuple[int, int]] = []
    for start, end in delimiters:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    clauses: list[Clause] = []
    cursor = 0
    for start, end in merged:
        if start < cursor:
            continue
        left, right = cursor, start
        while left < right and (text[left].isspace() or text[left] in ".;,"):
            left += 1
        while right > left and (text[right - 1].isspace() or text[right - 1] in ".;,"):
            right -= 1
        if left < right:
            clauses.append(Clause(left, right, text[left:right]))
        cursor = end
    left, right = cursor, len(text)
    while left < right and (text[left].isspace() or text[left] in ".;,"):
        left += 1
    while right > left and (text[right - 1].isspace() or text[right - 1] in ".;,"):
        right -= 1
    if left < right:
        clauses.append(Clause(left, right, text[left:right]))
    return clauses


def _clause_for_span(notice: str, start: int, end: int) -> Clause:
    matches = [clause for clause in segment_notice(notice)
               if clause.start <= start and end >= start
               and (end <= clause.end or not notice[clause.end:end].strip(" \t\r\n.,;"))]
    if len(matches) != 1:
        raise SemanticClarification("evidence", "Provide evidence from one unambiguous notice clause.",
                                    "AMBIGUOUS_EVIDENCE_CONTEXT")
    return matches[0]


def evidence_contexts(evidence: list[EventEvidence], notice: str) -> list[str]:
    contexts = []
    for item in evidence:
        start, end = _span(item, notice)
        context = _clause_for_span(notice, start, end).text
        if context not in contexts:
            contexts.append(context)
    return contexts


def _span(evidence: EventEvidence, notice: str) -> tuple[int, int]:
    quote = evidence.source_text
    if not quote.strip():
        raise SemanticVerificationError("Empty evidence quotation is not valid evidence.")
    if evidence.source_start is not None or evidence.source_end is not None:
        if (evidence.source_start is None or evidence.source_end is None
                or not 0 <= evidence.source_start < evidence.source_end <= len(notice)
                or notice[evidence.source_start:evidence.source_end] != quote):
            raise SemanticVerificationError("Evidence offsets do not identify their exact quotation.")
        return evidence.source_start, evidence.source_end
    starts = [m.start() for m in re.finditer(re.escape(quote), notice)]
    if not starts:
        raise SemanticVerificationError("Evidence quotation does not occur in the notice.")
    if len(starts) > 1:
        raise SemanticClarification("evidence", "Which occurrence of the quoted notice text applies?",
                                    "AMBIGUOUS_EVIDENCE")
    return starts[0], starts[0] + len(quote)


def validate_evidence(candidate: PartialEvent, notice: str, event_index: int) -> None:
    clauses = segment_notice(notice)
    event_clause_ids = set()
    for item in candidate.evidence:
        if item.field_name not in _ALLOWED_EVIDENCE_FIELDS:
            raise SemanticVerificationError(f"Event {event_index + 1} evidence names an unsupported field.")
        start, end = _span(item, notice)
        if not any(clause.start <= start and end <= clause.end for clause in clauses):
            raise SemanticClarification("evidence", f"Event {event_index + 1} needs event-specific evidence.",
                                        "CROSS_EVENT_EVIDENCE")
        clause_index = next(i for i, clause in enumerate(clauses) if clause.start <= start and end <= clause.end)
        if _event_kind(clauses[clause_index].text):
            event_clause_ids.add(clause_index)
    if len(event_clause_ids) > 1:
        raise SemanticVerificationError(f"Event {event_index + 1} evidence is associated with multiple disruption clauses.")
    # A source span records a clause association; it does not substitute for field evidence.
    for span in candidate.source_spans:
        if not (0 <= span.start < span.end <= len(notice)):
            raise SemanticVerificationError(f"Event {event_index + 1} has invalid source offsets.")


def _evidence(candidate: PartialEvent, *fields: str) -> list[EventEvidence]:
    return [item for item in candidate.evidence if item.field_name in set(fields)]


def _require_evidence(candidate: PartialEvent, field: str, aliases: set[str], value) -> list[EventEvidence]:
    sources = _evidence(candidate, *aliases)
    # One event-scoped quotation may support related facts; the schema does not
    # need to repeat it under every field label.
    if not sources and value is not None:
        sources = list(candidate.evidence)
    if value is not None and not sources:
        raise SemanticVerificationError(f"Field {field} lacks field-specific source evidence.")
    return sources


def _event_kind(text: str) -> set[str]:
    kinds = set()
    def positive(pattern: str) -> bool:
        for match in re.finditer(pattern, text, re.I):
            prefix = text[max(0, match.start() - 80):match.start()].casefold()
            suffix = text[match.end():match.end() + 60].casefold()
            # Only local clause scope is considered. Unsupported constructions
            # remain unresolved rather than being treated as affirmative facts.
            if re.search(r"\b(?:not|never|without|isn't|wasn't|won't|doesn't|don't|no longer)\b"
                         r"(?:\s+\w+){0,5}\s*$", prefix):
                continue
            if re.match(r"\s*(?:(?:is|was|will be|are|were)\s+)?(?:not|unlikely|cancelled|canceled)\b", suffix):
                continue
            return True
        return False
    if positive(r"\b(?:clos(?:e|ed|es|ing|ure)|shut(?:s|ting)?|restrict(?:s|ed|ing|ion|ions)?)\b"):
        kinds.add("PORT_CLOSURE")
    if positive(r"\b(?:suspend(?:s|ed|ing|sion)|cancel(?:s|led|lation)?)\b"):
        kinds.add("SERVICE_SUSPENSION")
    if positive(r"\b(?:delay(?:s|ed|ing)?|late|behind schedule)\b"):
        kinds.add("SERVICE_DELAY")
    return kinds


def _verify_event_type(candidate: PartialEvent, event_index: int, notice: str) -> FieldVerification:
    evid = _require_evidence(candidate, "type", {"type"}, candidate.type)
    text = " ".join(evidence_contexts(evid, notice))
    kinds = _event_kind(text)
    if candidate.type not in {"PORT_CLOSURE", "SERVICE_SUSPENSION", "SERVICE_DELAY"}:
        raise SemanticVerificationError(f"Event {event_index + 1} has an unsupported event type.")
    if candidate.type not in kinds:
        if not kinds:
            if (candidate.type == "SERVICE_DELAY" and re.search(
                    r"\b(?:not|never|no longer)\s+(?:be\s+)?delayed\b", text, re.I)):
                raise SemanticClarification(
                    "type", "The notice negates a service delay; confirm whether another disruption should be analyzed.",
                    "NEGATED_EVENT",
                )
            # Keep unfamiliar wording available for a typed verification hold.
            raise SemanticClarification("type", "Verify the event type against the cited notice passage.",
                                        "EVENT_TYPE_REQUIRES_VERIFICATION")
        raise SemanticVerificationError(
            f"Event {event_index + 1} type {candidate.type!r} is not supported by its type evidence."
        )
    return FieldVerification(field_name="type", proposed_value=candidate.type,
                             evidence=evid, status="VERIFIED")


def _operation_set(text: str) -> set[str]:
    s = text.casefold()
    result = set()
    if re.search(r"\b(?:all operations|all port operations|all vessel movements|fully closed|complete closure)\b", s):
        result.update({"ARRIVAL", "DEPARTURE", "TRANSSHIPMENT"})
    specs = ((r"arriv(?:al|als)", "ARRIVAL"), (r"depart(?:ure|ures)", "DEPARTURE"),
             (r"transship(?:ment|ments)", "TRANSSHIPMENT"))
    for pattern, operation in specs:
        for match in re.finditer(rf"\b{pattern}\b", s):
            before = s[max(0, match.start() - 90):match.start()]
            after = s[match.end():match.end() + 60]
            negative_scope = re.search(
                rf"\b(?:not|never|no|without)\b(?:\s+\w+){{0,6}}\s+(?:closed|restricted|affected|blocked)?\s*"
                rf"(?:to\s+)?{pattern}\s*$", before
            )
            open_scope = re.match(r"\s+(?:(?:remain|remains|stay|stays|are|is)\s+)?open\b", after)
            unaffected_scope = re.match(r"\s+(?:remain|remains|are|is)\s+unaffected\b", after)
            if negative_scope or open_scope or unaffected_scope:
                result.discard(operation)
            else:
                result.add(operation)
    # An explicit open operation is excluded even when the clause lists a
    # different closed operation first.
    for word, operation in (("arrival", "ARRIVAL"), ("departure", "DEPARTURE"),
                            ("transshipment", "TRANSSHIPMENT")):
        if re.search(rf"\b{word}s?\s+(?:remain|remains|stay|stays|are|is)\s+open\b", s):
            result.discard(operation)
    return result


def _verify_operations(candidate: PartialEvent, event_index: int, notice: str) -> FieldVerification | None:
    if candidate.type != "PORT_CLOSURE" or candidate.affected_operations is None:
        return None
    evid = _require_evidence(candidate, "affected_operations", {"affected_operations"},
                             candidate.affected_operations)
    text = " ".join(evidence_contexts(evid, notice))
    established = _operation_set(text)
    if not established:
        raise SemanticClarification("affected_operations",
                                    f"Event {event_index + 1}: specify which port operations are affected.",
                                    "MISSING_OPERATION_SCOPE")
    proposed = set(candidate.affected_operations)
    if proposed != established:
        raise SemanticVerificationError(
            f"Event {event_index + 1} operation scope {sorted(proposed)} contradicts source scope {sorted(established)}."
        )
    return FieldVerification(field_name="affected_operations", proposed_value=sorted(proposed),
                             derived_value=sorted(established), evidence=evid, status="VERIFIED")


_NUMBER_WORDS = {
    "zero": Decimal(0), "one": Decimal(1), "a": Decimal(1), "an": Decimal(1),
    "two": Decimal(2), "three": Decimal(3), "four": Decimal(4), "five": Decimal(5),
    "six": Decimal(6), "seven": Decimal(7), "eight": Decimal(8), "nine": Decimal(9),
    "ten": Decimal(10), "eleven": Decimal(11), "twelve": Decimal(12),
    "thirteen": Decimal(13), "fourteen": Decimal(14), "fifteen": Decimal(15),
    "sixteen": Decimal(16), "seventeen": Decimal(17), "eighteen": Decimal(18),
    "nineteen": Decimal(19), "twenty": Decimal(20),
}


_DURATION_PATTERN = re.compile(
    r"(?<![\w.])(?P<number>\d+(?:\.\d+)?|zero|one|a|an|two|three|four|five|six|seven|eight|nine|"
    r"ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
    r"(?:\s+|-)(?P<unit>hours?|hrs?|h|minutes?|mins?|m|days?|d)\b", re.I,
)


def _duration_seconds_from_match(match) -> Decimal:
    raw, unit = match.group("number").casefold(), match.group("unit").casefold()
    number = Decimal(raw) if raw[0].isdigit() else _NUMBER_WORDS[raw]
    if unit.startswith("d"):
        return number * Decimal(86400)
    if unit.startswith("h"):
        return number * Decimal(3600)
    return number * Decimal(60)


def _duration_seconds(text: str, *, role: str | None = None) -> Decimal:
    if re.search(r"(?:^|[\s(])-(?:\s*(?:\d|zero|one|two|three|four|five|six|seven|eight|nine|ten))", text, re.I):
        raise SemanticVerificationError("Negative duration evidence is invalid.")
    if re.search(r"\bnegative\s+(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)\b", text, re.I):
        raise SemanticVerificationError("Negative duration evidence is invalid.")
    matches = list(_DURATION_PATTERN.finditer(text))
    if not matches:
        raise SemanticClarification("duration", "State the delay or disruption duration using hours, minutes, or days.",
                                    "UNSUPPORTED_DURATION_EXPRESSION")
    if re.search(r"\b(?:between|approximately|about|around|roughly|nearly|up to|at least|more than)\b", text, re.I):
        raise SemanticClarification("duration", "Clarify the exact duration; ranges and approximate durations are not executable.",
                                    "AMBIGUOUS_DURATION")
    if re.search(r"\bor\b|\b(?:either|from)\b.+\bto\b", text, re.I):
        raise SemanticClarification("duration", "Choose one exact duration; alternatives are ambiguous.",
                                    "AMBIGUOUS_DURATION")
    revision = re.search(r"\b(?:revised|changed|updated|corrected)\s+to\b", text, re.I)
    if revision:
        matches = [match for match in matches if match.start() > revision.end()]
        if not matches:
            raise SemanticClarification("duration", "Clarify the authoritative revised duration.",
                                        "AMBIGUOUS_DURATION")
        matches = matches[-1:]
    if role:
        selected = []
        for match in matches:
            before = text[max(0, match.start() - 70):match.start()].casefold()
            after = text[match.end():match.end() + 55].casefold()
            if role == "delay":
                supported = bool(re.search(r"(?:delay(?:ed)?|voyage)\s+(?:is\s+)?(?:by\s+)?$", before)
                                 or re.match(r"\s+(?:of\s+)?(?:voyage\s+)?delay\b", after))
            else:
                supported = bool(re.search(r"(?:window|closure|suspension|restriction)\s+(?:lasts|is|of|for)?\s*$", before)
                                 or re.match(r"\s+(?:window|period)\b", after)
                                 or re.search(r"\b(?:lasts|duration is|for a period of)\s*$", before))
            if supported:
                selected.append(match)
        if len(selected) != 1:
            raise SemanticClarification("duration", "Clarify which stated duration applies to this event field.",
                                        "AMBIGUOUS_DURATION_ROLE")
        # Explicit additive components inherit the role of their first quantity:
        # "delayed by two hours and thirty minutes" is one delay value.
        first = selected[0]
        first_index = matches.index(first)
        for next_match in matches[first_index + 1:]:
            connector = text[first.end():next_match.start()].casefold().strip()
            if connector in {"and", ",", ", and"}:
                selected.append(next_match)
                first = next_match
            else:
                break
        matches = selected
    if len(matches) > 1:
        for left, right in zip(matches, matches[1:]):
            connector = text[left.end():right.start()].casefold().strip()
            if connector not in {"and", ",", ", and"}:
                raise SemanticClarification("duration", "Clarify how the separate duration values relate.",
                                            "AMBIGUOUS_DURATION")
    return sum((_duration_seconds_from_match(match) for match in matches), Decimal(0))


def parse_duration_hours(text: str) -> Decimal:
    """Parse explicit additive duration grammar into hours without float rounding."""
    return _duration_seconds(text) / Decimal(3600)


def _verify_numeric(candidate: PartialEvent, field: str, value, notice: str) -> FieldVerification | None:
    if value is None:
        return None
    evid = _require_evidence(candidate, field, {field}, value)
    contexts = evidence_contexts(evid, notice)
    role = "delay" if field == "delay_hours" else "window"
    established_seconds = sum((_duration_seconds(context, role=role) for context in contexts), Decimal(0))
    try:
        proposed_seconds = Decimal(str(value)) * Decimal(3600)
    except InvalidOperation as exc:
        raise SemanticVerificationError(f"{field} must be a finite number.") from exc
    if (not proposed_seconds.is_finite()
            or abs(proposed_seconds - established_seconds) > Decimal("0.000001")):
        raise SemanticVerificationError(
            f"{field}={value!r} contradicts the cited duration {established_seconds / Decimal(3600)} hours."
        )
    established_hours = established_seconds / Decimal(3600)
    return FieldVerification(field_name=field, proposed_value=value, derived_value=float(established_hours),
                             evidence=evid, status="VERIFIED")


_MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
_MONTH_PATTERN = "|".join(name + "|" + name[:3] for name in _MONTH_NAMES)


def _parse_datetime_match(value: str) -> datetime:
    cleaned = value.strip().replace(" UTC", "Z").replace(" GMT", "Z")
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    return datetime.fromisoformat(cleaned)


def _timezone_from_text(value: str):
    if value.upper() in {"UTC", "GMT", "Z"}:
        return timezone.utc
    normalized = value if ":" in value else value[:3] + ":" + value[3:]
    try:
        sign = -1 if normalized[0] == "-" else 1
        hours, minutes = map(int, normalized[1:].split(":"))
    except (ValueError, IndexError) as exc:
        raise SemanticVerificationError("Timezone offset is malformed.") from exc
    if hours > 23 or minutes > 59:
        raise SemanticVerificationError("Timezone offset is outside the supported range.")
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _date_range_boundary(text: str, first: datetime, last: datetime, field: str) -> datetime:
    if last.date() < first.date():
        raise SemanticVerificationError("Calendar date range is reversed.")
    if field == "start_time":
        return first
    if last.date() == first.date():
        if re.search(r"\b(?:through|inclusive(?:ly)?|throughout|all day|entire day)\b", text, re.I):
            return last + timedelta(days=1)
        if re.search(r"\b(?:to|until)\b", text, re.I) and not re.search(r"\bexclusive(?:ly)?\b", text, re.I):
            raise SemanticClarification(field, "Confirm whether the calendar end date is inclusive.",
                                        "AMBIGUOUS_DATE_RANGE")
        return last
    if re.search(r"\bthrough\b|\binclusive(?:ly)?\b", text, re.I):
        return last + timedelta(days=1)
    if re.search(r"\b(?:to|until)\b", text, re.I) and re.search(r"\bexclusive(?:ly)?\b", text, re.I):
        return last
    raise SemanticClarification(field, "Confirm whether the final calendar date is inclusive.",
                                "AMBIGUOUS_DATE_RANGE")


def _aware_points(points: list[tuple[datetime, bool, str | None]], text: str, field: str):
    zones = {zone for _, _, zone in points if zone}
    if not zones:
        common = re.search(r"\b(?:UTC|GMT|Z|[+-]\d{2}:?\d{2})\b", text, re.I)
        if common:
            zones.add(common.group(0))
    if not zones:
        raise SemanticClarification(field, "The notice does not establish a timezone for this date/time.",
                                    "AMBIGUOUS_TIMEZONE")
    if len(zones) > 1 and any(value.tzinfo is None for value, _, _ in points):
        raise SemanticClarification(field, "The notice gives conflicting timezone context.", "AMBIGUOUS_TIMEZONE")
    default_zone = _timezone_from_text(next(iter(zones)))
    return [(value.replace(tzinfo=default_zone) if value.tzinfo is None else value, date_only)
            for value, date_only, _ in points]


def parse_temporal_evidence(text: str, field: str) -> datetime:
    """Parse explicit ISO or written timestamps and normalize to UTC.

    Date-only ranges use half-open boundaries: ``through`` or explicitly
    inclusive final calendar dates advance by one day. Exact timestamps never
    advance their stated end, regardless of inclusive wording.
    """
    written_range = re.search(
        rf"\b(?P<m1>{_MONTH_PATTERN})\s+(?P<d1>\d{{1,2}})\s+"
        rf"(?P<join>through|to|until|[-?])\s+(?P<m2>{_MONTH_PATTERN})\s+"
        r"(?P<d2>\d{1,2}),?\s+(?P<year>\d{4})(?:,?\s+)?"
        r"(?P<zone>UTC|GMT|Z|[+-]\d{2}:?\d{2})?", text, re.I,
    )
    if written_range:
        values = []
        for month, day in ((written_range.group("m1"), written_range.group("d1")),
                           (written_range.group("m2"), written_range.group("d2"))):
            fmt = "%b %d %Y" if len(month) == 3 else "%B %d %Y"
            try:
                values.append(datetime.strptime(f"{month} {day} {written_range.group('year')}", fmt))
            except ValueError as exc:
                raise SemanticVerificationError("The notice contains an invalid written calendar date.") from exc
        zone = written_range.group("zone")
        if not zone:
            raise SemanticClarification(field, "The notice does not establish a timezone for this date range.",
                                        "AMBIGUOUS_TIMEZONE")
        tz = _timezone_from_text(zone)
        first, last = (value.replace(tzinfo=tz) for value in values)
        if written_range.group("join").casefold() == "to" and not re.search(r"\binclusive(?:ly)?\b", text, re.I):
            raise SemanticClarification(field, "Confirm whether the written date range includes its final day.",
                                        "AMBIGUOUS_DATE_RANGE")
        boundary = _date_range_boundary(text, first, last, field)
        return boundary.astimezone(timezone.utc)

    iso_pattern = re.compile(
        r"(?<!\d)(?P<date>\d{4}-\d{2}-\d{2})"
        r"(?:[T ](?P<clock>\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)\s*(?P<zone>Z|UTC|GMT|[+-]\d{2}:?\d{2})?"
        r"|\s+(?P<datezone>Z|UTC|GMT|[+-]\d{2}:?\d{2}))?"
    )
    points: list[tuple[datetime, bool, str | None]] = []
    matches = list(iso_pattern.finditer(text))
    if matches:
        for match in matches:
            zone = match.group("zone") or match.group("datezone")
            raw = match.group("date") + ("T" + match.group("clock") if match.group("clock") else "")
            try:
                value = datetime.fromisoformat(raw)
            except ValueError as exc:
                raise SemanticVerificationError("The notice contains an invalid ISO calendar date or time.") from exc
            if zone:
                value = value.replace(tzinfo=_timezone_from_text(zone))
            points.append((value, match.group("clock") is None, zone))
    else:
        written = re.compile(
            rf"\b(?P<month>{_MONTH_PATTERN})\s+(?P<day>\d{{1,2}}),?\s+(?P<year>\d{{4}})"
            r"(?:\s+(?:at\s+)?(?P<clock>\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s*[AP]M)?))?"
            r"\s*(?P<zone>UTC|GMT|Z|[+-]\d{2}:?\d{2})?\b", re.I,
        )
        for match in written.finditer(text):
            month, day, year = match.group("month", "day", "year")
            clock, zone = match.group("clock", "zone")
            month_fmt = "%B" if len(month) > 3 else "%b"
            if clock and re.search(r"[AP]M", clock, re.I):
                fmt, clock = f"{month_fmt} %d %Y %I:%M %p", clock.upper().strip()
            elif clock and clock.count(":") == 2:
                fmt = f"{month_fmt} %d %Y %H:%M:%S"
            elif clock:
                fmt = f"{month_fmt} %d %Y %H:%M"
            else:
                fmt = f"{month_fmt} %d %Y"
            try:
                value = datetime.strptime(f"{month} {day} {year}" + (f" {clock}" if clock else ""), fmt)
            except ValueError as exc:
                raise SemanticVerificationError("The notice contains an invalid written calendar date or time.") from exc
            if zone:
                value = value.replace(tzinfo=_timezone_from_text(zone))
            points.append((value, clock is None, zone))

    if not points:
        raise SemanticClarification(field, "Clarify the exact date, time, and timezone for this event boundary.",
                                    "UNSUPPORTED_TEMPORAL_GRAMMAR")
    aware = _aware_points(points, text, field)
    if len(aware) == 1:
        chosen, date_only = aware[0]
        if field == "end_time" and date_only and re.search(r"\b(?:throughout|all day|entire day)\b", text, re.I):
            chosen += timedelta(days=1)
        return chosen.astimezone(timezone.utc)
    first, last = aware[0], aware[-1]
    if first[1] and last[1]:
        chosen = _date_range_boundary(text, first[0], last[0], field)
    else:
        chosen = first[0] if field == "start_time" else last[0]
    return chosen.astimezone(timezone.utc)

def _verify_time(candidate: PartialEvent, field: str, notice: str) -> FieldVerification | None:
    proposal = getattr(candidate, field)
    if proposal is None:
        return None
    aliases = _FIELD_ALIASES[field]
    evid = _require_evidence(candidate, field, aliases, proposal)
    source = " ".join(evidence_contexts(evid, notice))
    established = parse_temporal_evidence(source, field)
    try:
        proposed = parse_time(proposal)
    except ScenarioError as exc:
        try:
            parsed = datetime.fromisoformat(proposal.replace("Z", "+00:00"))
        except ValueError:
            raise SemanticVerificationError(f"{field} is not a valid ISO-8601 timestamp.") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise SemanticClarification(field, "The notice time has no established timezone.",
                                        "AMBIGUOUS_TIMEZONE") from exc
        raise SemanticVerificationError(f"{field} is not a supported timestamp.") from exc
    if proposed != established:
        raise SemanticVerificationError(
            f"{field}={proposal!r} contradicts the cited notice time {iso(established)}."
        )
    return FieldVerification(field_name=field, proposed_value=iso(proposed), derived_value=iso(established),
                             evidence=evid, status="VERIFIED")


def verify_event(candidate: PartialEvent, notice: str, event_index: int) -> list[FieldVerification]:
    """Return auditable field checks or raise on contradiction/unsupported ambiguity."""
    validate_evidence(candidate, notice, event_index)
    checks = [_verify_event_type(candidate, event_index, notice)]
    for text_field, id_field in (("target_port_text", "target_port_id"),
                                 ("target_service_text", "target_service_id")):
        mention = getattr(candidate, text_field)
        if mention is not None:
            evidence = _require_evidence(candidate, id_field, _FIELD_ALIASES[id_field], mention)
            if not any(mention.casefold() in item.source_text.casefold() for item in evidence):
                raise SemanticVerificationError(f"Entity mention {mention!r} is not supported by its cited evidence.")
            checks.append(FieldVerification(field_name=text_field, proposed_value=mention,
                                            evidence=evidence, status="VERIFIED"))
    for field, value in (("target_port_id", candidate.target_port_id),
                         ("target_service_id", candidate.target_service_id)):
        if value is None:
            continue
        evidence = _require_evidence(candidate, field, _FIELD_ALIASES[field], value)
        # Canonical IDs are only grounded if explicitly present; names are resolved outside this module.
        id_evidence = [item for item in evidence if item.field_name == field]
        if id_evidence and not any(re.search(rf"(?<![\w-]){re.escape(value)}(?![\w-])", item.source_text, re.I)
                                   for item in id_evidence):
            raise SemanticVerificationError(f"Proposed canonical {field} is absent from its source evidence.")
        checks.append(FieldVerification(field_name=field, proposed_value=value, evidence=evidence, status="VERIFIED"))
    for field in ("start_time", "end_time"):
        if field == "end_time" and candidate.duration_hours is not None and candidate.end_time is None:
            continue
        check = _verify_time(candidate, field, notice)
        if check:
            checks.append(check)
    for field, value in (("duration_hours", candidate.duration_hours), ("delay_hours", candidate.delay_hours)):
        check = _verify_numeric(candidate, field, value, notice)
        if check:
            checks.append(check)
    operation_check = _verify_operations(candidate, event_index, notice)
    if operation_check:
        checks.append(operation_check)
    if candidate.type in {"SERVICE_SUSPENSION", "SERVICE_DELAY"}:
        evid = _require_evidence(candidate, "semantics", {"semantics"}, candidate.semantics)
        text = " ".join(evidence_contexts(evid, notice)).casefold()
        departure = re.search(r"\b(?:scheduled\s+)?departures?\b|\bdeparture window\b", text)
        if not departure or re.search(r"\b(?:not|never|no longer|unaffected)\b(?:\s+\w+){0,4}\s*$",
                                      text[:departure.start()]):
            raise SemanticClarification("semantics", "Confirm that this interval identifies scheduled service departures.",
                                        "MISSING_DEPARTURE_WINDOW_SEMANTICS")
        if candidate.semantics != "DEPARTURE_WINDOW":
            raise SemanticVerificationError("Service event semantics do not match the supported departure window.")
        checks.append(FieldVerification(field_name="semantics", proposed_value=candidate.semantics,
                                        evidence=evid, status="VERIFIED"))
    return checks


def verify_preferences(preferences: dict, notice: str, evidence: list[PreferenceEvidence],
                      *, require_evidence: bool) -> list[FieldVerification]:
    """Verify preference values with local lexical evidence rather than arbitrary notice numbers."""
    by_field: dict[str, list[PreferenceEvidence]] = {}
    for item in evidence:
        if item.field_name not in {"objective", "top_k", "max_additional_cost_usd", "max_transfers",
                                   "latest_arrival", "diversity_mode"}:
            raise SemanticVerificationError(f"Unsupported preference evidence field {item.field_name!r}.")
        if not item.source_text.strip() or item.source_text not in notice:
            raise SemanticVerificationError("Preference evidence is empty or absent from the notice.")
        if item.source_start is not None or item.source_end is not None:
            if (item.source_start is None or item.source_end is None
                    or notice[item.source_start:item.source_end] != item.source_text):
                raise SemanticVerificationError("Preference evidence offsets are invalid.")
        elif len(list(re.finditer(re.escape(item.source_text), notice))) != 1:
            raise SemanticClarification(f"preferences.{item.field_name}",
                                        "Clarify which occurrence of the preference phrase applies.",
                                        "AMBIGUOUS_PREFERENCE_EVIDENCE")
        by_field.setdefault(item.field_name, []).append(item)

    checks = []
    objective_terms = {
        "MIN_COST": r"\b(?:cheapest|lowest cost|minimi[sz]e cost|least cost)\b",
        "EARLIEST_ETA": r"\b(?:fastest|soonest|earliest arrival|arrive as early|earliest delivery)\b",
        "MIN_LEGS": r"\b(?:fewest legs|minimi[sz]e legs|minimum legs|fewest sailings)\b",
    }
    positives = set()
    for key, pattern in objective_terms.items():
        for match in re.finditer(pattern, notice, re.I):
            clause = _clause_for_span(notice, match.start(), match.end()).text
            if not _negated_before(clause, match.start() - _clause_for_span(notice, match.start(), match.end()).start):
                positives.add(key)
    if len(positives) > 1:
        raise SemanticClarification("preferences.objective", "Which recovery objective should take priority?",
                                    "CONFLICTING_OBJECTIVES")

    def number_value(raw: str) -> Decimal | None:
        raw = raw.casefold().strip()
        if raw in _NUMBER_WORDS:
            return _NUMBER_WORDS[raw]
        try:
            return Decimal(raw.replace(",", ""))
        except InvalidOperation:
            return None

    for key, value in preferences.items():
        entries = by_field.get(key, [])
        if require_evidence and not entries:
            raise SemanticVerificationError(f"Extracted preference {key!r} lacks source evidence.")
        if not entries:
            # In mock mode we can verify the entire supplied notice, but never accept a bare number.
            entries = [PreferenceEvidence(field_name=key, proposed_value=value, source_text=notice)]
        source = " ".join(evidence_contexts(
            [EventEvidence(field_name=item.field_name, source_text=item.source_text,
                           source_start=item.source_start, source_end=item.source_end) for item in entries], notice
        ))
        source_fold = source.casefold()
        normalized = value
        if key == "objective":
            pattern = objective_terms.get(str(value))
            if not pattern or not re.search(pattern, source, re.I):
                raise SemanticVerificationError(f"Preference {key} is not supported by its cited phrase.")
            if re.search(r"\b(?:not|never|don't|do not|avoid|without)\b.{0,28}" + pattern, source, re.I):
                raise SemanticVerificationError(f"Preference {key} is negated in its cited phrase.")
        elif key == "top_k":
            match = re.search(
                r"\b(?:show|list|provide|give|return)\s+(\d+(?:\.\d+)?|" +
                "|".join(_NUMBER_WORDS) + r")\s+(?:route\s+)?(?:alternatives|options|routes)\b", source, re.I,
            )
            if match and _negated_before(source, match.start()):
                raise SemanticVerificationError("top_k request is explicitly negated.")
            parsed = number_value(match.group(1)) if match else None
            if parsed is None or parsed != Decimal(str(value)) or parsed != parsed.to_integral_value():
                raise SemanticVerificationError("top_k is not supported by a count of requested alternatives.")
            normalized = int(parsed)
        elif key == "max_transfers":
            match = re.search(r"\b(?:at most|no more than|maximum of|max)\s+(\d+|" +
                              "|".join(_NUMBER_WORDS) + r")\s+transfers?\b", source, re.I)
            parsed = number_value(match.group(1)) if match else None
            if parsed is None or parsed != Decimal(str(value)) or parsed != parsed.to_integral_value():
                raise SemanticVerificationError("max_transfers lacks a matching transfer-limit phrase.")
            normalized = int(parsed)
        elif key == "max_additional_cost_usd":
            match = re.search(r"(?:\$\s*|\bUSD\s*)(\d[\d,]*(?:\.\d+)?)|"
                              r"(\d[\d,]*(?:\.\d+)?)\s*(?:USD|dollars?)\b", source, re.I)
            if not match or not re.search(r"additional cost|extra cost|cost limit|budget|cost must not exceed|cost cap", source, re.I):
                raise SemanticVerificationError("Additional-cost preference lacks a scoped currency amount.")
            raw = next(group for group in match.groups() if group is not None)
            parsed = Decimal(raw.replace(",", ""))
            if parsed != Decimal(str(value)):
                raise SemanticVerificationError("Additional-cost preference contradicts its cited amount.")
            normalized = format(parsed, "f")
        elif key == "latest_arrival":
            established = parse_temporal_evidence(source, "latest_arrival")
            try:
                proposed = parse_time(value)
            except ScenarioError as exc:
                raise SemanticVerificationError("latest_arrival must include an explicit timezone.") from exc
            if proposed != established:
                raise SemanticVerificationError("latest_arrival contradicts its cited timestamp.")
            normalized = iso(established)
        elif key == "diversity_mode":
            if value == "ROUTE":
                supported = bool(re.search(r"different routes|diverse routes|different route options", source, re.I))
            elif value == "NONE":
                supported = bool(re.search(r"no route diversity|do not diversify|same route type", source, re.I))
            else:
                supported = False
            if not supported:
                raise SemanticVerificationError("Diversity preference is not supported by its cited phrase.")
        else:
            raise SemanticVerificationError(f"Unsupported preference {key!r}.")
        converted = [EventEvidence(field_name=item.field_name, source_text=item.source_text,
                                   source_start=item.source_start, source_end=item.source_end) for item in entries]
        checks.append(FieldVerification(field_name=f"preferences.{key}", proposed_value=value,
                                        derived_value=normalized, evidence=converted, status="VERIFIED"))
    detected = detect_preference_phrases(notice)
    for key, value in detected.items():
        if key not in preferences:
            raise SemanticClarification(f"preferences.{key}",
                                        f"The notice specifies {key}; confirm that preference before analysis.",
                                        "OMITTED_EXPLICIT_PREFERENCE")
        current = preferences[key]
        if key in {"top_k", "max_transfers"}:
            equal = Decimal(str(current)) == Decimal(str(value))
        elif key == "max_additional_cost_usd":
            equal = Decimal(str(current)) == Decimal(str(value))
        else:
            equal = current == value
        if not equal:
            raise SemanticVerificationError(f"Extracted preference {key!r} contradicts the explicit notice request.")
    return checks


def _negated_before(text: str, position: int) -> bool:
    prefix = text[max(0, position - 90):position].casefold()
    return bool(re.search(
        r"\b(?:not|never|don't|do not|doesn't|does not|avoid|without|no longer)\b"
        r"(?:\s+\w+){0,6}\s*$", prefix
    ))


def detect_preference_phrases(notice: str) -> dict:
    """Recognize a narrow set of explicit preference expressions for omission checks."""
    found: dict[str, object] = {}
    objectives = {
        "MIN_COST": r"\b(?:cheapest|lowest cost|minimi[sz]e cost|least cost)\b",
        "EARLIEST_ETA": r"\b(?:fastest|soonest|earliest arrival|arrive as early|earliest delivery)\b",
        "MIN_LEGS": r"\b(?:fewest legs|minimi[sz]e legs|minimum legs|fewest sailings)\b",
    }
    objective_matches = []
    for value, pattern in objectives.items():
        for match in re.finditer(pattern, notice, re.I):
            clause = _clause_for_span(notice, match.start(), match.end())
            if not _negated_before(clause.text, match.start() - clause.start):
                objective_matches.append(value)
    unique_objectives = set(objective_matches)
    if len(unique_objectives) > 1:
        raise SemanticClarification("preferences.objective", "Which recovery objective should take priority?",
                                    "CONFLICTING_OBJECTIVES")
    if unique_objectives:
        found["objective"] = next(iter(unique_objectives))

    number_words = "|".join(re.escape(word) for word in _NUMBER_WORDS if word not in {"a", "an", "zero"})
    top_k = re.compile(r"\b(?:show|list|provide|give|return)\s+(\d+|" + number_words +
                       r")\s+(?:route\s+)?(?:alternatives|options|routes)\b", re.I)
    for match in top_k.finditer(notice):
        clause = _clause_for_span(notice, match.start(), match.end())
        if _negated_before(clause.text, match.start() - clause.start):
            continue
        raw = match.group(1).casefold()
        value = int(_NUMBER_WORDS[raw]) if raw in _NUMBER_WORDS else int(raw)
        if "top_k" in found and found["top_k"] != value:
            raise SemanticClarification("preferences.top_k", "How many alternatives should be shown?",
                                        "CONFLICTING_PREFERENCE")
        found["top_k"] = value

    transfer = re.compile(r"\b(?:at most|no more than|maximum of|max)\s+(\d+|" + number_words +
                          r")\s+transfers?\b", re.I)
    for match in transfer.finditer(notice):
        clause = _clause_for_span(notice, match.start(), match.end())
        if _negated_before(clause.text, match.start() - clause.start):
            continue
        raw = match.group(1).casefold()
        found["max_transfers"] = int(_NUMBER_WORDS[raw]) if raw in _NUMBER_WORDS else int(raw)

    amount = re.compile(r"(?:\$\s*|\bUSD\s*)(\d[\d,]*(?:\.\d+)?)|"
                        r"(\d[\d,]*(?:\.\d+)?)\s*(?:USD|dollars?)\b", re.I)
    for match in amount.finditer(notice):
        clause = _clause_for_span(notice, match.start(), match.end()).text
        ceiling = re.search(r"(?:must|should|may)\s+not\s+exceed|(?:at most|no more than|maximum|max|limit|cap)",
                            clause, re.I)
        explicit_bound = bool(ceiling and not re.search(
            r"\b(?:do not|don't|does not|not)\b(?:\s+\w+){0,3}\s*$",
            clause[:ceiling.start()], re.I,
        ))
        if (explicit_bound and re.search(r"additional cost|extra cost|cost limit|budget|cost cap", clause, re.I)):
            raw = next(group for group in match.groups() if group is not None)
            found["max_additional_cost_usd"] = format(Decimal(raw.replace(",", "")), "f")

    latest = re.search(
        r"\b(?:arrive|arrival|delivery)\s+(?:no later than|by|before)\s+"
        r"(?:\d{4}-\d{2}-\d{2}(?:T|\s+)\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s*(?:Z|UTC|GMT|[+-]\d{2}:?\d{2})?|"
        rf"(?:{_MONTH_PATTERN})\s+\d{{1,2}},?\s+\d{{4}}(?:\s+\d{{1,2}}:\d{{2}}\s*(?:AM|PM))?\s*(?:UTC|GMT|[+-]\d{{2}}:?\d{{2}})?)",
        notice, re.I,
    )
    if latest:
        latest_clause = _clause_for_span(notice, latest.start(), latest.end())
    else:
        latest_clause = None
    if latest and latest_clause and not _negated_before(latest_clause.text, latest.start() - latest_clause.start):
        found["latest_arrival"] = iso(parse_temporal_evidence(latest.group(0), "latest_arrival"))

    diversity = re.search(r"\b(?:different routes|diverse routes|different route options)\b", notice, re.I)
    if diversity and not _negated_before(notice, diversity.start()):
        found["diversity_mode"] = "ROUTE"
    return found


def supported_disruption_clauses(notice: str) -> list[str]:
    """Conservatively count explicit disruption clauses and coordinated targets."""
    clauses = [clause.text for clause in segment_notice(notice) if _event_kind(clause.text)]
    target_coordination = re.compile(
        r"\b(?P<first>[A-Z][A-Za-z0-9.'-]*(?:\s+[A-Z][A-Za-z0-9.'-]*){0,2})\s+and\s+"
        r"(?P<second>[A-Z][A-Za-z0-9.'-]*(?:\s+[A-Z][A-Za-z0-9.'-]*){0,2})\s+"
        r"(?:(?:are|were|will\s+be)\s+)?(?:closed|close|closes|restricted|restricts|suspended|"
        r"suspends|delayed|delays)\b"
    )
    for clause in tuple(clauses):
        if target_coordination.search(clause):
            clauses.append(clause)
    return clauses
