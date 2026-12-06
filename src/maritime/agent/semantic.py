"""Conservative, field-specific verification for LLM-proposed notice facts.

This is a bounded grammar for operational notices, not a general entailment engine.
Values outside the supported grammar are held for clarification.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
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


def _span(evidence: EventEvidence, notice: str) -> tuple[int, int]:
    quote = evidence.source_text
    if not quote.strip():
        raise SemanticVerificationError("Empty evidence quotation is not valid evidence.")
    if evidence.source_start is not None or evidence.source_end is not None:
        if (evidence.source_start is None or evidence.source_end is None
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
    clause_ids = set()
    boundaries = [m.end() for m in re.finditer(
        r"[.;]|\bthen\b|\band\s+(?=(?:the\s+)?(?:port|service)\b)", notice, re.I
    )]
    for item in candidate.evidence:
        if item.field_name not in _ALLOWED_EVIDENCE_FIELDS:
            raise SemanticVerificationError(f"Event {event_index + 1} evidence names an unsupported field.")
        start, end = _span(item, notice)
        if any(start < boundary < end for boundary in boundaries):
            raise SemanticClarification("evidence", f"Event {event_index + 1} needs event-specific evidence.",
                                        "CROSS_EVENT_EVIDENCE")
        clause_ids.add(sum(boundary <= start for boundary in boundaries))
    if len(clause_ids) > 1:
        raise SemanticVerificationError(f"Event {event_index + 1} evidence is associated with multiple disruption clauses.")
    # A source span records a clause association; it does not substitute for field evidence.
    for span in candidate.source_spans:
        if not (0 <= span.start < span.end <= len(notice)):
            raise SemanticVerificationError(f"Event {event_index + 1} has invalid source offsets.")


def _evidence(candidate: PartialEvent, *fields: str) -> list[EventEvidence]:
    return [item for item in candidate.evidence if item.field_name in set(fields)]


def _require_evidence(candidate: PartialEvent, field: str, aliases: set[str], value) -> list[EventEvidence]:
    sources = _evidence(candidate, *aliases)
    if value is not None and not sources:
        raise SemanticVerificationError(f"Field {field} lacks field-specific source evidence.")
    return sources


def _event_kind(text: str) -> set[str]:
    s = text.casefold()
    kinds = set()
    def positive(pattern: str) -> bool:
        for match in re.finditer(pattern, s):
            prefix = s[max(0, match.start() - 24):match.start()]
            suffix = s[match.end():match.end() + 24]
            if re.search(r"\b(?:not|no|never|without|isn't|wasn't|won't)\b[^.;,]*$", prefix):
                continue
            if re.match(r"\s*(?:is|was|will be)?\s*(?:not|cancelled|canceled|unlikely)\b", suffix):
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


def _verify_event_type(candidate: PartialEvent, event_index: int) -> FieldVerification:
    evid = _require_evidence(candidate, "type", {"type"}, candidate.type)
    text = " ".join(item.source_text for item in evid)
    kinds = _event_kind(text)
    if candidate.type not in kinds:
        raise SemanticVerificationError(
            f"Event {event_index + 1} type {candidate.type!r} is not supported by its type evidence."
        )
    return FieldVerification(field_name="type", proposed_value=candidate.type,
                             evidence=evid, status="VERIFIED")


def _operation_set(text: str) -> set[str]:
    s = text.casefold()
    result = set()
    if re.search(r"\barriv(?:al|als|e|es|ing)\b", s):
        result.add("ARRIVAL")
    if re.search(r"\bdepart(?:ure|ures|ing|s)?\b", s):
        result.add("DEPARTURE")
    if re.search(r"\btransship(?:ment|ments|ping)?\b", s):
        result.add("TRANSSHIPMENT")
    if re.search(r"\b(?:all operations|all port operations|all vessel movements|fully closed|complete closure)\b", s):
        result.update({"ARRIVAL", "DEPARTURE", "TRANSSHIPMENT"})
    # Negation removes an operation even when it appeared earlier in the clause.
    for word, operation in (("arrival", "ARRIVAL"), ("departure", "DEPARTURE"),
                            ("transshipment", "TRANSSHIPMENT")):
        if (re.search(rf"\b(?:not|no|except(?:\s+for)?|excluding|but\s+not)\s+(?:to\s+)?{word}s?\b", s)
                or re.search(rf"\b{word}s?\s+(?:remain|remains|stay|stays)\s+open\b", s)):
            result.discard(operation)
    return result


def _verify_operations(candidate: PartialEvent, event_index: int) -> FieldVerification | None:
    if candidate.type != "PORT_CLOSURE" or candidate.affected_operations is None:
        return None
    evid = _require_evidence(candidate, "affected_operations", {"affected_operations"},
                             candidate.affected_operations)
    text = " ".join(item.source_text for item in evid)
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


def parse_duration_hours(text: str) -> Decimal:
    s = text.casefold().replace("-", " ")
    pattern = re.compile(
        r"(?<![\w.])(?P<number>\d+(?:\.\d+)?|zero|one|a|an|two|three|four|five|six|seven|eight|nine|"
        r"ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
        r"\s+(?P<unit>hours?|hrs?|h|minutes?|mins?|m|days?|d)\b"
    )
    matches = list(pattern.finditer(s))
    if not matches:
        raise SemanticClarification("duration", "State the delay or disruption duration using hours, minutes, or days.",
                                    "UNSUPPORTED_DURATION_EXPRESSION")
    total = Decimal(0)
    for match in matches:
        raw, unit = match.group("number"), match.group("unit")
        number = Decimal(raw) if raw[0].isdigit() else _NUMBER_WORDS[raw]
        if unit.startswith("d"):
            total += number * Decimal(24)
        elif unit.startswith("m"):
            total += number / Decimal(60)
        else:
            total += number
    if not total.is_finite() or total < 0:
        raise SemanticVerificationError("Duration evidence must be finite and nonnegative.")
    return total


def _verify_numeric(candidate: PartialEvent, field: str, value) -> FieldVerification | None:
    if value is None:
        return None
    evid = _require_evidence(candidate, field, {field}, value)
    established = parse_duration_hours(" ".join(item.source_text for item in evid))
    try:
        proposed = Decimal(str(value))
    except InvalidOperation as exc:
        raise SemanticVerificationError(f"{field} must be a finite number.") from exc
    if not proposed.is_finite() or proposed != established:
        raise SemanticVerificationError(f"{field}={value!r} contradicts the cited duration {established} hours.")
    return FieldVerification(field_name=field, proposed_value=value, derived_value=float(established),
                             evidence=evid, status="VERIFIED")


_MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
_MONTH_PATTERN = "|".join(name + "|" + name[:3] for name in _MONTH_NAMES)


def _parse_datetime_match(value: str) -> datetime:
    cleaned = value.strip().replace(" UTC", "Z").replace(" GMT", "Z")
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    return datetime.fromisoformat(cleaned)


def parse_temporal_evidence(text: str, field: str) -> datetime:
    """Parse a bounded explicit-time grammar and return the requested UTC boundary."""
    iso_pattern = re.compile(
        r"(?<!\d)(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)"
        r"\s*(Z|UTC|GMT|[+-]\d{2}:?\d{2})|\s+(Z|UTC|GMT|[+-]\d{2}:?\d{2}))?"
    )
    matches = list(iso_pattern.finditer(text))
    if matches:
        parsed = []
        for match in matches:
            raw = match.group(1)
            zone = match.group(3) or match.group(4)
            zone_suffix = f" {zone}" if zone and zone.upper() in {"UTC", "GMT"} else (zone or "")
            if match.group(2):
                raw += "T" + match.group(2) + zone_suffix
            elif zone:
                raw += " " + zone
            parsed.append(_parse_datetime_match(raw))
        if any(value.tzinfo is None for value in parsed):
            raise SemanticClarification(field, "The notice does not establish a timezone for this date/time.",
                                        "AMBIGUOUS_TIMEZONE")
        if len(parsed) > 1:
            chosen = parsed[0] if field == "start_time" else parsed[-1]
        else:
            chosen = parsed[0]
            if field == "end_time" and re.search(r"\b(?:through|throughout|all day|entire day|inclusive)\b", text, re.I):
                if not re.search(r"\b(?:through|inclusive)\b", text, re.I):
                    chosen += timedelta(days=1)
        return chosen.astimezone(timezone.utc)

    # Written dates require an explicit year and UTC/offset. No locale or current-year inference.
    written = re.compile(
        rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}}),?\s+(\d{{4}})"
        r"(?:\s+(?:at\s+)?(\d{1,2}:\d{2}(?:\s*[AP]M)?))?\s*(UTC|GMT|[+-]\d{2}:?\d{2})?\b", re.I
    )
    date_range = re.search(
        rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}})\s+(?:through|to|[-–])\s+"
        rf"({_MONTH_PATTERN})\s+(\d{{1,2}}),?\s+(\d{{4}})(?:,?\s+)(?:inclusive(?:ly)?\s+)?"
        r"(UTC|GMT|[+-]\d{2}:?\d{2})(?:,?\s+inclusive)?\b",
        text, re.I,
    )
    if date_range:
        if not re.search(r"\binclusive(?:ly)?\b", text, re.I):
            raise SemanticClarification(field, "Confirm whether the written date range includes its final calendar day.",
                                        "AMBIGUOUS_DATE_RANGE")
        month_a, day_a, month_b, day_b, year, zone = date_range.groups()
        date_a = datetime.strptime(f"{month_a} {day_a} {year}", "%b %d %Y" if len(month_a) == 3 else "%B %d %Y")
        date_b = datetime.strptime(f"{month_b} {day_b} {year}", "%b %d %Y" if len(month_b) == 3 else "%B %d %Y")
        if zone.upper() in {"UTC", "GMT"}:
            tz = timezone.utc
        else:
            normalized = zone if ":" in zone else zone[:3] + ":" + zone[3:]
            sign = -1 if normalized[0] == "-" else 1
            hours, minutes = map(int, normalized[1:].split(":"))
            tz = timezone(sign * timedelta(hours=hours, minutes=minutes))
        start_value = date_a.replace(tzinfo=tz)
        end_value = (date_b + timedelta(days=1)).replace(tzinfo=tz)
        return (start_value if field == "start_time" else end_value).astimezone(timezone.utc)
    dates = list(written.finditer(text))
    if dates:
        parsed = []
        for match in dates:
            month, day, year, clock, zone = match.groups()
            if not zone:
                raise SemanticClarification(field, "The notice does not establish a timezone for this date/time.",
                                            "AMBIGUOUS_TIMEZONE")
            time_text = clock or "00:00"
            month_format = "%B" if len(month) > 3 else "%b"
            fmt = f"{month_format} %d %Y %I:%M %p" if re.search(r"[AP]M", time_text, re.I) else f"{month_format} %d %Y %H:%M"
            if clock and re.search(r"[AP]M", clock, re.I):
                time_text = clock.upper().strip()
            raw = f"{month} {day} {year} {time_text}"
            value = datetime.strptime(raw, fmt)
            zone_text = zone
            if zone_text.upper() in {"UTC", "GMT"}:
                offset = timezone.utc
            else:
                normalized = zone_text if ":" in zone_text else zone_text[:3] + ":" + zone_text[3:]
                sign = -1 if normalized[0] == "-" else 1
                hours, minutes = map(int, normalized[1:].split(":"))
                offset = timezone(sign * timedelta(hours=hours, minutes=minutes))
            parsed.append(value.replace(tzinfo=offset))
        if len(parsed) > 1:
            chosen = parsed[0] if field == "start_time" else parsed[-1]
            if field == "end_time" and re.search(r"\b(?:through|inclusive)\b", text, re.I):
                chosen += timedelta(days=1)
        else:
            chosen = parsed[0]
            if field == "end_time" and re.search(r"\b(?:throughout|all day|entire day)\b", text, re.I):
                chosen += timedelta(days=1)
        return chosen.astimezone(timezone.utc)
    raise SemanticClarification(field, "Clarify the exact date, time, and timezone for this event boundary.",
                                "UNSUPPORTED_TEMPORAL_GRAMMAR")


def _verify_time(candidate: PartialEvent, field: str) -> FieldVerification | None:
    proposal = getattr(candidate, field)
    if proposal is None:
        return None
    aliases = _FIELD_ALIASES[field]
    evid = _require_evidence(candidate, field, aliases, proposal)
    source = " ".join(item.source_text for item in evid)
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
    checks = [_verify_event_type(candidate, event_index)]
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
        check = _verify_time(candidate, field)
        if check:
            checks.append(check)
    for field, value in (("duration_hours", candidate.duration_hours), ("delay_hours", candidate.delay_hours)):
        check = _verify_numeric(candidate, field, value)
        if check:
            checks.append(check)
    operation_check = _verify_operations(candidate, event_index)
    if operation_check:
        checks.append(operation_check)
    if candidate.type in {"SERVICE_SUSPENSION", "SERVICE_DELAY"}:
        evid = _require_evidence(candidate, "semantics", {"semantics"}, candidate.semantics)
        text = " ".join(item.source_text for item in evid).casefold()
        if not re.search(r"\b(?:scheduled\s+)?departures?\b|\bdeparture window\b", text):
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
            prefix = notice[max(0, match.start() - 28):match.start()].casefold()
            if not re.search(r"\b(?:not|never|don't|do not|avoid|without)\b", prefix):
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
        source = " ".join(item.source_text for item in entries)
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
    return checks


def supported_disruption_clauses(notice: str) -> list[str]:
    """Conservatively identify explicit disruption-bearing clauses for omission checks."""
    clauses = [piece.strip() for piece in re.split(r"(?<=[.;])|\bthen\b|\band\s+(?=(?:the\s+)?(?:port|service)\b)", notice, flags=re.I)
              if piece.strip()]
    return [piece for piece in clauses if _event_kind(piece)]
