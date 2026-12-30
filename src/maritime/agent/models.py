"""Public schemas and serializable graph state."""
from __future__ import annotations

from json import dumps
from typing import Annotated, Literal, TypedDict

from pydantic import (
    BaseModel, ConfigDict, Field, JsonValue, StrictFloat, StrictInt,
    ValidationInfo, field_validator, model_validator,
    PrivateAttr,
)

from ..phase3 import iso, parse_time
from ..recovery_preferences import RecoveryPreferences

DEFAULT_MAX_REQUEST_BYTES = 32_768
EventType = Literal["PORT_CLOSURE", "SERVICE_SUSPENSION", "SERVICE_DELAY"]
Operation = Literal["ARRIVAL", "DEPARTURE", "TRANSSHIPMENT"]
Status = Literal["COMPLETED", "CLARIFICATION_REQUIRED", "FAILED"]
Record = dict[str, JsonValue]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AgentRequest(Schema):
    _explicit_preference_fields: set[str] = PrivateAttr(default_factory=set)

    notice: Annotated[str, Field(strict=True)]
    investigation_request: Annotated[str | None, Field(strict=True, max_length=512)] = None
    preferences: RecoveryPreferences = Field(default_factory=RecoveryPreferences)

    def __init__(self, **data):
        explicit = _explicit_preferences(data.get("preferences"))
        super().__init__(**data)
        self.__pydantic_private__["_explicit_preference_fields"] = explicit

    @classmethod
    def model_validate(cls, obj, *, strict=None, extra=None, from_attributes=None,
                       context=None, by_alias=None, by_name=None):
        explicit = _explicit_preferences(obj.get("preferences")) if isinstance(obj, dict) else set()
        instance = super().model_validate(
            obj, strict=strict, extra=extra, from_attributes=from_attributes,
            context=context, by_alias=by_alias, by_name=by_name,
        )
        instance.__pydantic_private__["_explicit_preference_fields"] = explicit
        return instance

    @property
    def explicit_preference_fields(self) -> set[str]:
        return set(self._explicit_preference_fields)

    @model_validator(mode="before")
    @classmethod
    def bound_request(cls, value, info: ValidationInfo):
        if isinstance(value, dict):
            if isinstance(value.get("preferences"), RecoveryPreferences):
                value = {**value, "preferences": value["preferences"].as_dict()}
            limit = (info.context or {}).get("max_request_bytes", DEFAULT_MAX_REQUEST_BYTES)
            try:
                size = len(dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))
            except (TypeError, ValueError) as exc:
                raise ValueError("request must contain valid JSON data") from exc
            if size > limit:
                raise ValueError(f"request exceeds {limit} UTF-8 bytes")
        return value

    @field_validator("notice")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("notice must be nonempty")
        return value

    @field_validator("investigation_request")
    @classmethod
    def valid_investigation_request(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("investigation_request must be nonempty when supplied")
        return value

    @field_validator("preferences", mode="before")
    @classmethod
    def validate_preferences(cls, value):
        if isinstance(value, dict) and any(not isinstance(key, str) for key in value):
            raise ValueError("recovery preference names must be strings")
        return RecoveryPreferences.from_mapping(value)

    def payload(self) -> Record:
        payload = {"notice": self.notice, "preferences": self.preferences.as_dict()}
        if self.investigation_request is not None:
            payload["investigation_request"] = self.investigation_request
        return payload


def _explicit_preferences(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) - {"schema_version"}
    if isinstance(value, RecoveryPreferences):
        return {"objective", "top_k", "max_additional_cost_usd", "max_transfers", "latest_arrival", "diversity_mode"}
    return set()


class NoticeSpan(Schema):
    start: Annotated[StrictInt, Field(ge=0)]
    end: Annotated[StrictInt, Field(gt=0)]


class EventEvidence(Schema):
    field_name: str
    source_text: str
    source_start: Annotated[StrictInt, Field(ge=0)] | None = None
    source_end: Annotated[StrictInt, Field(ge=0)] | None = None


class FieldVerification(Schema):
    field_name: str
    proposed_value: JsonValue | None = None
    derived_value: JsonValue | None = None
    evidence: list[EventEvidence] = Field(default_factory=list)
    status: Literal["VERIFIED", "CONTRADICTORY", "AMBIGUOUS", "UNSUPPORTED",
                    "MISSING_EVIDENCE", "UNRESOLVED"]
    reason_code: str | None = None


class QuantityComponent(Schema):
    """A raw numeric quantity and unit extracted by the LLM."""
    value: StrictFloat | StrictInt = Field(ge=0, allow_inf_nan=False)
    unit: Literal["MINUTES", "HOURS", "DAYS"]


class PartialEvent(Schema):
    type: str | None = Field(default=None, description="Candidate supported event type, only when established by this notice.")
    target_port_id: str | None = Field(default=None, description="Canonical port ID only if explicitly written; otherwise leave unset and provide target_port_text.")
    target_service_id: str | None = Field(default=None, description="Canonical service ID only if explicitly written; otherwise leave unset and provide target_service_text.")
    target_port_text: str | None = Field(default=None, description="Original port mention from the notice, including useful grammatical context.")
    target_service_text: str | None = Field(default=None, description="Original service mention from the notice.")
    target_country_hint: str | None = Field(default=None, description="Country name stated in the notice; never infer it from a port name.")
    target_region_hint: str | None = Field(default=None, description="Region stated in the notice; never infer it from a port name.")
    target_location_type: Literal["PORT", "TERMINAL"] | None = Field(default=None, description="Location type only when established by the notice.")
    start_time: str | None = Field(default=None, description="Normalized ISO-8601 start only when date, time and timezone are established.")
    end_time: str | None = Field(default=None, description="Normalized ISO-8601 exclusive end only when established; incomplete intervals remain unresolved.")
    duration_value: StrictFloat | StrictInt | None = Field(default=None, ge=0, allow_inf_nan=False)
    duration_unit: Literal["MINUTES", "HOURS", "DAYS"] | None = None
    duration_components: list[QuantityComponent] = Field(default_factory=list)
    duration_hours: Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False, description="Explicit duration of the disruption; distinct from additional service delay.")] | None = None
    start_time_text: str | None = Field(default=None, description="Exact temporal expression for the start, when normalization is not yet possible.")
    end_time_text: str | None = Field(default=None, description="Exact temporal expression for the end, when normalization is not yet possible.")
    affected_operations: list[str] | None = Field(default=None, description="Established port operation scope: ARRIVAL, DEPARTURE and/or TRANSSHIPMENT; preserve exclusions.")
    excluded_operations: list[Operation] = Field(default_factory=list, description="Operations explicitly stated to remain open or unaffected.")
    operation_scope_status: Literal["EXPLICIT", "UNAMBIGUOUS", "UNKNOWN", "AMBIGUOUS"] | None = None
    semantics: str | None = Field(default=None, description="For service suspension/delay, DEPARTURE_WINDOW means the interval applies to scheduled departure times.")
    delay_value: StrictFloat | StrictInt | None = Field(default=None, ge=0, allow_inf_nan=False)
    delay_unit: Literal["MINUTES", "HOURS", "DAYS"] | None = None
    delay_components: list[QuantityComponent] = Field(default_factory=list)
    delay_hours: StrictFloat | StrictInt | None = Field(default=None, description="Explicit additional service lateness in hours, separate from the affected departure interval.")
    source_spans: list[NoticeSpan] = Field(default_factory=list)
    evidence: list[EventEvidence] = Field(default_factory=list)
    unresolved_fields: list[str] = Field(default_factory=list, description="Required event facts that are missing or ambiguous; do not fill them with placeholders.")
    unsupported_conditions: list[str] = Field(default_factory=list, description="Real operational conditions present in the notice that the supported event schema cannot represent.")

    @model_validator(mode="after")
    def duration_must_not_conflict_with_end(self):
        if self.duration_hours is not None and self.end_time is not None:
            raise ValueError("provide either an explicit end time or a duration")
        return self


class UnresolvedField(Schema):
    field: str
    question: str
    event_index: int | None = None
    kind: Literal["MISSING", "AMBIGUOUS"] = "MISSING"
    code: str | None = None
    candidates: list[Record] = Field(default_factory=list)


class PreferenceEvidence(Schema):
    field_name: str
    proposed_value: JsonValue
    source_text: str
    source_start: Annotated[StrictInt, Field(ge=0)] | None = None
    source_end: Annotated[StrictInt, Field(ge=0)] | None = None
    normalized_value: JsonValue | None = None
    status: Literal["VERIFIED", "CONTRADICTORY", "AMBIGUOUS", "UNSUPPORTED"] | None = None


class AgentError(Schema):
    code: str
    stage: str
    message: str
    exception_type: str | None = None


class NoticeInterpretation(Schema):
    events: list[PartialEvent] = Field(default_factory=list)
    extracted_preferences: dict[str, JsonValue] = Field(default_factory=dict)
    requested_objectives: list[Literal["MIN_COST", "EARLIEST_ETA", "MIN_LEGS"]] = Field(default_factory=list)
    preference_evidence: list[PreferenceEvidence] = Field(default_factory=list)
    unresolved_fields: list[UnresolvedField] = Field(default_factory=list)
    missing_information: list[UnresolvedField] = Field(default_factory=list)
    ambiguous_information: list[UnresolvedField] = Field(default_factory=list)
    unsupported_conditions: list[str] = Field(default_factory=list)
    assistant_directed_instructions: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    errors: list[AgentError] = Field(default_factory=list)


FollowUpEventField = Literal[
    "type", "target_port_text", "target_service_text", "target_country_hint", "target_region_hint",
    "start_time", "end_time", "start_time_text", "end_time_text", "duration_value", "duration_unit",
    "duration_components", "affected_operations", "excluded_operations", "operation_scope_status",
    "semantics", "delay_value", "delay_unit", "delay_components",
]
FollowUpPreferenceField = Literal[
    "objective", "top_k", "max_additional_cost_usd", "max_transfers", "latest_arrival", "diversity_mode",
]


class FollowUpEventUpdate(Schema):
    event_id: Annotated[str, Field(min_length=1)]
    field: FollowUpEventField
    value: JsonValue


class FollowUpPreferenceUpdate(Schema):
    field: FollowUpPreferenceField
    value: JsonValue


class FollowUpNewEvent(Schema):
    """Supported event facts newly affirmed by a reply; no canonical IDs are accepted."""
    question_id: Annotated[str, Field(min_length=1)]
    type: EventType
    target_port_text: str | None = None
    target_service_text: str | None = None
    target_country_hint: str | None = None
    target_region_hint: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    start_time_text: str | None = None
    end_time_text: str | None = None
    duration_value: StrictFloat | StrictInt | None = Field(default=None, ge=0, allow_inf_nan=False)
    duration_unit: Literal["MINUTES", "HOURS", "DAYS"] | None = None
    duration_components: list[QuantityComponent] = Field(default_factory=list)
    affected_operations: list[Operation] | None = None
    excluded_operations: list[Operation] = Field(default_factory=list)
    operation_scope_status: Literal["EXPLICIT", "UNAMBIGUOUS", "UNKNOWN", "AMBIGUOUS"] | None = None
    semantics: Literal["DEPARTURE_WINDOW"] | None = None
    delay_value: StrictFloat | StrictInt | None = Field(default=None, ge=0, allow_inf_nan=False)
    delay_unit: Literal["MINUTES", "HOURS", "DAYS"] | None = None
    delay_components: list[QuantityComponent] = Field(default_factory=list)


class CandidateConfirmation(Schema):
    event_id: Annotated[str, Field(min_length=1)]
    candidate_id: Annotated[str, Field(min_length=1)]


class FollowUpInterpretation(Schema):
    """Untrusted proposed clarification update; Python validates every association and value."""
    intent: Literal[
        "ANSWER_CLARIFICATION", "CORRECT_FACT", "CONFIRM_CANDIDATE", "UPDATE_PREFERENCE",
        "NO_AFFIRMATIVE_DISRUPTION", "UNSUPPORTED", "CANCEL_SESSION", "IRRELEVANT", "UNCLEAR",
    ]
    updates: list[FollowUpEventUpdate] = Field(default_factory=list)
    new_events: list[FollowUpNewEvent] = Field(default_factory=list)
    preference_updates: list[FollowUpPreferenceUpdate] = Field(default_factory=list)
    candidate_confirmations: list[CandidateConfirmation] = Field(default_factory=list)
    unsupported_conditions: list[str] = Field(default_factory=list)
    remaining_uncertainties: list[str] = Field(default_factory=list)


class PendingQuestion(Schema):
    question_id: str
    field: str
    event_id: str | None = None
    event_index: int | None = None
    kind: Literal["MISSING", "AMBIGUOUS"]
    question: str
    candidates: list[Record] = Field(default_factory=list)


class FieldProvenance(Schema):
    event_id: str | None = None
    field: str
    turn_id: str
    reply: str
    previous_value: JsonValue | None = None
    new_value: JsonValue | None = None
    intent: str
    authorization: str = "USER_REPLY"


class CanonicalEvent(Schema):
    event_id: Annotated[str, Field(min_length=1)]
    type: EventType
    start_time: str
    end_time: str
    target_port_id: str | None = None
    target_service_id: str | None = None
    affected_operations: tuple[Operation, ...] | None = None
    semantics: Literal["DEPARTURE_WINDOW"] | None = None
    delay_hours: Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)] | None = None

    @field_validator("start_time", "end_time")
    @classmethod
    def normalize_time(cls, value: str) -> str:
        return iso(parse_time(value))

    @model_validator(mode="after")
    def validate_shape(self):
        if parse_time(self.start_time) >= parse_time(self.end_time):
            raise ValueError("event interval must have positive duration")
        if self.type == "PORT_CLOSURE":
            if not self.target_port_id or not self.affected_operations:
                raise ValueError("port closure requires a port ID and explicit operation scope")
            if len(set(self.affected_operations)) != len(self.affected_operations):
                raise ValueError("duplicate operations")
            if any(value is not None for value in (self.target_service_id, self.semantics, self.delay_hours)):
                raise ValueError("service fields are incompatible with a port closure")
        else:
            if not self.target_service_id or self.semantics is None:
                raise ValueError("service events require a service ID and departure-window semantics")
            if self.target_port_id is not None or self.affected_operations is not None:
                raise ValueError("port fields are incompatible with a service event")
            if (self.type == "SERVICE_DELAY") != (self.delay_hours is not None):
                raise ValueError("delay hours are required exclusively for service delays")
        return self


class ValidatedScenario(Schema):
    schema_version: Literal["1.0"] = "1.0"
    scenario_id: Annotated[str, Field(min_length=1)]
    events: Annotated[tuple[CanonicalEvent, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_events(self):
        if len({event.event_id for event in self.events}) != len(self.events):
            raise ValueError("duplicate event IDs")
        return self

    def phase3_payload(self) -> Record:
        return self.model_dump(mode="json", exclude_none=True)


class DatasetIdentity(Schema):
    manifest_sha256: str
    canonical_file_sha256: dict[str, str]


class EvidenceRef(Schema):
    evidence_id: str
    run_id: str
    tool: str
    relative_path: str
    sha256: str
    created_at: str
    dataset_identity: DatasetIdentity | None
    policy_sha256: str | None


class ToolCall(Schema):
    tool_call_id: str
    tool: str
    input_evidence_id: str | None = None
    output_evidence_id: str | None = None
    started_at: str
    ended_at: str
    duration_seconds: float
    status: Literal["SUCCEEDED", "FAILED"]
    error: AgentError | None = None


class NodeTransition(Schema):
    node: str
    entered_at: str


class ImpactRecord(Schema):
    shipment_id: str
    plan_id: str
    directly_affected: bool
    indirectly_affected: bool
    direct_leg_ids: list[str]
    indirect_leg_ids: list[str]
    causes: list[Record]
    original_eta: str
    deadline: str
    fixed_plan_status: str
    fixed_plan_destination_eta: str | None
    evidence_id: str


class RecoveryRecord(Schema):
    shipment_id: str
    plan_id: str
    decision: str
    recovery_status: str
    legacy_recovery_status: str
    reason_code: str | None
    reason: str | None
    legacy_reason: str | None
    ranking_objective: str
    effective_request_constraints: Record
    effective_latest_arrival: str
    deadline: str
    fixed_plan_destination_eta: str | None
    search_completeness_status: str
    search_scope: Record | None
    search_diagnostics: Record
    ranked_alternatives: list[Record]
    selected_recommendation: Record | None
    missing_information: list[str]
    runtime_validation: Record
    evidence_id: str


class Claim(Schema):
    evidence_id: str
    evidence_pointer: str
    facts: Record


class ExecutionMetadata(Schema):
    request_id: str
    run_id: str
    status: Status
    interpreter: str
    interpretation_mode: str
    repository_backend: str
    dataset_identity: DatasetIdentity | None
    policy_sha256: str | None
    started_at: str
    ended_at: str
    elapsed_seconds: float
    nodes: list[NodeTransition]
    tool_calls: list[ToolCall]
    engine_executions: Record
    model_call: Record
    llm_telemetry: Literal["NOT_APPLICABLE", "AVAILABLE", "PARTIAL"] = "NOT_APPLICABLE"


class AgentResponse(Schema):
    status: Status
    events: list[CanonicalEvent]
    unresolved_fields: list[UnresolvedField]
    clarification_request: list[str]
    affected_shipment_ids: list[str] | None
    impacts: list[ImpactRecord]
    impact_summary: Record | None
    recovery: list[RecoveryRecord]
    recovery_summary: Record | None
    claims: list[Claim]
    summary: str
    limitations: list[str]
    recovery_tradeoff_options: list[Record] = Field(default_factory=list)
    execution: ExecutionMetadata
    errors: list[AgentError]
    evidence_refs: list[EvidenceRef]


class AgentState(TypedDict, total=False):
    recovery_tradeoff_options: list[Record]
    session_id: str
    execution_mode: Literal["deterministic", "kg_grounded", "adaptive"]
    investigation_request: str | None
    turn_id: str
    input_fingerprint: str
    scenario_revision: int
    recovery_profile: Literal["DEFAULT", "EXTENDED_BOUNDED"]
    session_evidence_refs: list[EvidenceRef]
    event_ids: list[str]
    pending_questions: list[PendingQuestion]
    field_provenance: list[FieldProvenance]
    pending_reply: str
    continuation_mode: Literal["REPLY", "REPLACE_REQUEST"]
    followup_interpretation: FollowUpInterpretation
    investigation_observations: list[Record]
    investigation_trace: list[Record]
    investigation_status: str
    investigation_scope_context: Record
    investigation_scope_evidence_id: str
    investigation_request_status: Record
    investigation_limitation: str
    session_preference_overrides: dict[str, JsonValue]
    declined_constraint_revisions: list[str]
    user_decision_history: list[Record]
    decision_terminal_ready: bool
    pending_constraint_revision: Record
    initial_notice: str
    model_call_history: list[Record]
    user_turns: list[Record]
    run_id: str
    request_id: str
    notice: str
    preferences: RecoveryPreferences
    explicit_preference_fields: list[str]
    current_stage: str
    errors: list[AgentError]
    unresolved_fields: list[UnresolvedField]
    affected_shipment_ids: list[str] | None
    interpretation: NoticeInterpretation
    validated_scenario: ValidatedScenario
    phase3_evidence_id: str
    phase3_impact_signature: str
    impacts: list[ImpactRecord]
    impact_summary: Record
    phase4_evidence_id: str
    recovery_profile: Literal["DEFAULT", "EXTENDED_BOUNDED"]
    recovery: list[RecoveryRecord]
    recovery_summary: Record
    claims: list[Claim]
    execution_status: Status
    clarification_request: list[str]
    final_response: AgentResponse
