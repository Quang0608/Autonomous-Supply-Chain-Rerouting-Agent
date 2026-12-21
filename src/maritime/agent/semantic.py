"""Historical semantic validators retained for reproducible research tests.

The production ingestion workflow does not import this module. Natural-language
interpretation and evidence matching are delegated to the configured LLM.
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


def segment_notice(text: str) -> list[Clause]:
    """Split only at hard punctuation boundaries; event semantics stay with the LLM."""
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
    """Return only obvious lexical contradiction cues; this is not a classifier."""
    kinds = set()
    patterns={"PORT_CLOSURE":r"\b(?:closed|closure|shut|restricted)\b",
              "SERVICE_SUSPENSION":r"\b(?:suspended|suspension|cancelled|canceled)\b",
              "SERVICE_DELAY":r"\b(?:delayed|delay|late|behind schedule)\b"}
    for kind,pattern in patterns.items():
        if any(not _negated_before(text,match.start()) for match in re.finditer(pattern,text,re.I)):
            kinds.add(kind)
    return kinds


def _verify_event_type(candidate: PartialEvent, event_index: int, notice: str) -> FieldVerification:
    evid = _require_evidence(candidate, "type", {"type"}, candidate.type)
    text = " ".join(evidence_contexts(evid, notice))
    kinds = _event_kind(text)
    if candidate.type not in {"PORT_CLOSURE", "SERVICE_SUSPENSION", "SERVICE_DELAY"}:
        raise SemanticVerificationError(f"Event {event_index + 1} has an unsupported event type.")
    negation_patterns = {
        "PORT_CLOSURE": r"\b(?:not|never|no longer)\b.{0,32}\b(?:closed|closure|shut|restricted)\b",
        "SERVICE_SUSPENSION": r"\b(?:not|never|no longer|did not)\b.{0,32}\b(?:suspended|cancelled|canceled)\b",
        "SERVICE_DELAY": r"\b(?:not|never|no longer|did not)\b.{0,32}\b(?:delayed|late)\b",
    }
    if re.search(negation_patterns[candidate.type], text, re.I):
        raise SemanticClarification("type", "The cited passage negates this disruption; confirm its status.",
                                    "NEGATED_EVENT")
    conflict = kinds - {candidate.type}
    # A service suspension word can describe port operations; the explicit
    # target type and scope disambiguate that established port-level use.
    if candidate.type == "PORT_CLOSURE" and candidate.target_port_text and candidate.affected_operations:
        conflict.discard("SERVICE_SUSPENSION")
    if conflict:
        raise SemanticVerificationError(
            f"Event {event_index + 1} type {candidate.type!r} conflicts with explicit source cues {sorted(conflict)}."
        )
    return FieldVerification(field_name="type", proposed_value=candidate.type,
                             evidence=evid, status="VERIFIED")


def _operation_set(text: str) -> set[str]:
    """Extract only explicit operation nouns; callers use this for contradiction checks."""
    s = text.casefold()
    result = set()
    for pattern, operation in ((r"\barrivals?\b", "ARRIVAL"),
                               (r"\bdepartures?\b", "DEPARTURE"),
                               (r"\btransshipments?\b", "TRANSSHIPMENT")):
        if re.search(pattern, s):
            result.add(operation)
    for pattern, operation in ((r"\barrivals?\b", "ARRIVAL"),
                               (r"\bdepartures?\b", "DEPARTURE"),
                               (r"\btransshipments?\b", "TRANSSHIPMENT")):
        open_or_excluded = re.search(
            rf"\b{pattern}\b.{{0,28}}\b(?:remain|remains|stay|stays|are|is)\s+open\b|"
            rf"\b(?:not|never|no longer)\b.{{0,28}}\b(?:closed|restricted|blocked)\b.{{0,20}}{pattern}|"
            rf"\b{pattern}\b.{{0,18}}\b(?:are|is)?\s*(?:not|never)\s+(?:closed|restricted|blocked)\b",
            s,
        )
        if open_or_excluded:
            result.discard(operation)
    return result


def _verify_operations(candidate: PartialEvent, event_index: int, notice: str) -> FieldVerification | None:
    if candidate.type != "PORT_CLOSURE" or candidate.affected_operations is None:
        return None
    evid = _require_evidence(candidate, "affected_operations", {"affected_operations"},
                             candidate.affected_operations)
    text = " ".join(evidence_contexts(evid, notice))
    established = _operation_set(text)
    proposed = set(candidate.affected_operations)
    explicitly_open = _open_operation_set(text)
    contradicted_open = proposed & explicitly_open
    if contradicted_open:
        raise SemanticVerificationError(
            f"Event {event_index + 1} operation scope {sorted(contradicted_open)} is explicitly open in the source."
        )
    if established and proposed != established:
        raise SemanticVerificationError(
            f"Event {event_index + 1} operation scope {sorted(proposed)} contradicts source scope {sorted(established)}."
        )
    return FieldVerification(field_name="affected_operations", proposed_value=sorted(proposed),
                             derived_value=sorted(established), evidence=evid, status="VERIFIED")


def _open_operation_set(text: str) -> set[str]:
    """Find explicit open status separately from unknown restriction wording."""
    result = set()
    for operation, noun in (("ARRIVAL", r"arrivals?"), ("DEPARTURE", r"departures?"),
                            ("TRANSSHIPMENT", r"transshipments?")):
        patterns = (
            rf"\b{noun}\b.{{0,32}}\b(?:remain|remains|stay|stays|are|is)\s+open\b",
            rf"\b{noun}\b.{{0,24}}\b(?:are|is)?\s*(?:not|never|no longer)\s+(?:closed|restricted|blocked)\b",
            rf"\b(?:not|never|no longer)\b.{{0,32}}\b(?:closed|restricted|blocked)\b.{{0,24}}\b{noun}\b",
        )
        if any(re.search(pattern, text, re.I) for pattern in patterns):
            result.add(operation)
    return result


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
                                 or re.match(r"\s+(?:of\s+)?(?:voyage\s+)?delay\b", after)
                                 or re.search(r"\b(?:late|behind schedule)\s+(?:by\s+)?$", before)
                                 or re.match(r"\s+(?:late|behind schedule)\b", after))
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
        if field == "end_time" and date_only:
            # A single explicit timezone-qualified calendar day is the full
            # half-open operational day, even without the words “all day”.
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
            if value not in objective_terms:
                raise SemanticVerificationError(f"Unsupported objective {value!r}.")
            objective_matches = [match for pattern in objective_terms.values()
                                 for match in re.finditer(pattern, source, re.I)]
            if any(_negated_before(source, match.start()) for match in objective_matches):
                raise SemanticVerificationError(f"Preference {key} is negated in its cited phrase.")
            recognized = {objective for objective, pattern in objective_terms.items()
                          if any(not _negated_before(source, match.start())
                                 for match in re.finditer(pattern, source, re.I))}
            if len(recognized) > 1:
                raise SemanticClarification("preferences.objective", "The cited preference evidence contains conflicting objectives.",
                                            "CONFLICTING_OBJECTIVES")
            if recognized and value not in recognized:
                raise SemanticVerificationError(f"Preference {key} conflicts with its explicit source wording.")
        elif key == "top_k":
            number_words = "|".join(re.escape(word) for word in _NUMBER_WORDS if word not in {"a", "an"})
            matches = list(re.finditer(r"\b(\d+(?:\.\d+)?|" + number_words +
                                      r")\s+(?:route\s+)?(?:alternatives|options|routes)\b", source, re.I))
            if any(_negated_before(source, match.start()) for match in matches):
                raise SemanticClarification("preferences.top_k", "The cited evidence negates the alternatives request.",
                                            "NEGATED_PREFERENCE")
            values = {number_value(match.group(1)) for match in matches}
            if not values or None in values:
                raise SemanticClarification("preferences.top_k", "Clarify the exact number of alternatives.",
                                            "UNVERIFIED_PREFERENCE_QUANTITY")
            if len(values) > 1:
                raise SemanticClarification("preferences.top_k", "The cited preference contains conflicting counts.",
                                            "CONFLICTING_PREFERENCE")
            parsed = next(iter(values))
            if parsed != Decimal(str(value)) or parsed != parsed.to_integral_value():
                raise SemanticVerificationError("top_k contradicts the count in its source evidence.")
            normalized = int(parsed)
        elif key == "max_transfers":
            number_words = "|".join(re.escape(word) for word in _NUMBER_WORDS if word not in {"a", "an"})
            if not re.search(r"\btransfers?\b", source, re.I):
                raise SemanticClarification("preferences.max_transfers", "Clarify which quantity limits transfers.",
                                            "UNVERIFIED_PREFERENCE_QUANTITY")
            matches = list(re.finditer(r"\b(\d+(?:\.\d+)?|" + number_words + r")\b", source, re.I))
            if any(_negated_before(source, match.start()) for match in matches):
                raise SemanticClarification("preferences.max_transfers", "The cited evidence negates the transfer limit.",
                                            "NEGATED_PREFERENCE")
            values = {number_value(match.group(1)) for match in matches}
            if len(values) != 1 or None in values:
                raise SemanticClarification("preferences.max_transfers", "Clarify the transfer limit.",
                                            "UNVERIFIED_PREFERENCE_QUANTITY")
            parsed = next(iter(values))
            if parsed != Decimal(str(value)) or parsed != parsed.to_integral_value():
                raise SemanticVerificationError("max_transfers contradicts its source quantity.")
            normalized = int(parsed)
        elif key == "max_additional_cost_usd":
            match = re.search(r"(?:\$\s*|\bUSD\s*)(\d[\d,]*(?:\.\d+)?)|"
                              r"(\d[\d,]*(?:\.\d+)?)\s*(?:USD|dollars?)\b", source, re.I)
            if not match:
                raise SemanticClarification("preferences.max_additional_cost_usd",
                                            "Clarify the currency amount for the additional-cost limit.",
                                            "UNVERIFIED_PREFERENCE_QUANTITY")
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
            if value not in {"ROUTE", "NONE"}:
                raise SemanticVerificationError("Unsupported diversity preference.")
            conflict=(value=="ROUTE" and re.search(r"\b(?:same route|no route diversity|do not diversify)\b",source,re.I)) or (
                value=="NONE" and re.search(r"\b(?:different|diverse) routes?\b",source,re.I))
            if conflict:
                raise SemanticVerificationError("Diversity preference conflicts with its cited source wording.")
        else:
            raise SemanticVerificationError(f"Unsupported preference {key!r}.")
        converted = [EventEvidence(field_name=item.field_name, source_text=item.source_text,
                                   source_start=item.source_start, source_end=item.source_end) for item in entries]
        checks.append(FieldVerification(field_name=f"preferences.{key}", proposed_value=value,
                                        derived_value=normalized, evidence=converted, status="VERIFIED"))
    return checks


def _negated_before(text: str, position: int) -> bool:
    prefix = text[max(0, position - 90):position].casefold()
    return bool(re.search(
        r"\b(?:not|never|don't|do not|doesn't|does not|avoid|without|no longer)\b"
        r"(?:\s+\w+){0,6}\s*$", prefix
    ))
