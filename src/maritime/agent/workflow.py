"""Deterministic Phase 6.1 LangGraph and its public request entry point."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from json import dumps
import hashlib
import json
from pathlib import Path
import re
from time import perf_counter
from typing import Callable, Literal
from uuid import UUID, uuid4, uuid5

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import ValidationError

from ..phase3 import ScenarioError, iso, parse_time
from ..phase4 import policy_at
from ..repository import open_maritime_repository
from ..recovery_preferences import RecoveryPreferences
from .evidence import Artifact, RunEvidence, sha256, utc_now
from .interpretation import (
    CanonicalDataError, CanonicalEntities, EntityResolutionIssue, EventValidationError,
    FollowUpInterpreter, NoticeInterpreter, normalize_requested_objectives, prepare_events, unexplained_conditions,
    validate_extracted_preferences,
)
from .models import (
    DEFAULT_MAX_REQUEST_BYTES, AgentError, AgentRequest, AgentResponse, AgentState,
    Claim, EvidenceRef, ExecutionMetadata, FieldProvenance, FieldVerification, FollowUpInterpretation, NodeTransition,
    NoticeInterpretation, PartialEvent, PendingQuestion, Record, Status, ToolCall, UnresolvedField,
)
from .tools import (
    EmbeddedImpactMismatch, MaritimeTools, OperationalRepository, ToolIntegrityError, read_dataset_identity,
)
from .sessions import SessionError, SessionRegistry, SessionState


_ROOT = Path(__file__).resolve().parents[3]
_RESTRICTED = (
    "evaluation", "examples/phase5", "data/benchmark-results", "data/simulations/phase5",
)
_READ_ONLY = (*_RESTRICTED, "config", "data/builds", "data/processed", "data/reference",
              "data/raw", "data/scenarios", "data/simulations", ".git")
_OPERATIONAL_PARITY_REPORT = _ROOT / "data/benchmark-results/neo4j_research_1500_parity.json"


def guard_input_path(path: Path) -> Path:
    resolved = path.resolve()
    if any(resolved.is_relative_to(_ROOT / directory) for directory in _RESTRICTED):
        raise ValueError("Runtime inputs must use operational data or independent development fixtures.")
    return resolved


@dataclass(frozen=True)
class AgentConfig:
    dataset_dir: Path
    policy_path: Path
    artifact_root: Path
    backend: Literal["json", "neo4j"] = "json"
    execution_mode: Literal["deterministic", "kg_grounded"] = "deterministic"
    neo4j_uri: str | None = field(default=None, repr=False)
    neo4j_database: str | None = None
    parity_report_path: Path | None = None
    expected_dataset_sha256: str | None = None
    expected_policy_sha256: str | None = None
    max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES
    session_store_path: Path | None = None
    checkpoint_store_path: Path | None = None
    max_session_turns: int = 5
    max_controller_steps: int = 24
    max_session_tool_invocations: int = 12
    max_session_model_attempts: int = 8
    max_consecutive_no_progress: int = 2
    max_followup_context_bytes: int = 16_000
    max_planner_attempts: int = 8
    max_kg_investigations: int = 8
    max_invalid_action_repairs: int = 3

    def __post_init__(self):
        dataset = guard_input_path(self.dataset_dir)
        policy = guard_input_path(self.policy_path)
        output = self.artifact_root.resolve()
        if (output.is_relative_to(dataset)
                or any(output.is_relative_to(_ROOT / directory) for directory in _READ_ONLY)):
            raise ValueError("Evidence directory overlaps protected inputs or repository data.")
        if (self.backend not in ("json", "neo4j") or self.execution_mode not in ("deterministic", "kg_grounded")
                or (self.execution_mode == "kg_grounded" and self.backend != "neo4j")
                or self.max_request_bytes < 1
                or min(self.max_session_turns, self.max_controller_steps,
                       self.max_session_tool_invocations, self.max_session_model_attempts,
                       self.max_consecutive_no_progress, self.max_followup_context_bytes,
                       self.max_planner_attempts, self.max_kg_investigations,
                       self.max_invalid_action_repairs) < 1):
            raise ValueError("Invalid backend or request size configuration.")
        object.__setattr__(self, "dataset_dir", dataset)
        object.__setattr__(self, "policy_path", policy)
        object.__setattr__(self, "artifact_root", output)
        session_path = (self.session_store_path or output.parent / "agent-session-registry-v2.sqlite3").resolve()
        checkpoint_path = (self.checkpoint_store_path or output.parent / "agent-checkpoints-v1.sqlite3").resolve()
        if (session_path.is_relative_to(output) or session_path.is_relative_to(dataset)
                or checkpoint_path.is_relative_to(output) or checkpoint_path.is_relative_to(dataset)
                or any(path.is_relative_to(_ROOT / directory) for path in (session_path, checkpoint_path)
                       for directory in _READ_ONLY)
                or session_path == checkpoint_path):
            raise ValueError("Session databases must be separate and outside evidence, operational data, and protected repository directories.")
        object.__setattr__(self, "session_store_path", session_path)
        object.__setattr__(self, "checkpoint_store_path", checkpoint_path)
        parity_path = (self.parity_report_path or _OPERATIONAL_PARITY_REPORT).resolve()
        if self.backend == "neo4j":
            if parity_path != _OPERATIONAL_PARITY_REPORT:
                guard_input_path(parity_path)
            object.__setattr__(self, "parity_report_path", parity_path)


class _StageFailure(Exception):
    def __init__(self, error: AgentError):
        super().__init__(error.message)
        self.error = error


class _ToolArtifacts:
    def __init__(self, store: RunEvidence):
        self.store = store
        self.output_ref: EvidenceRef | None = None

    def output(self, artifact: Artifact, payload) -> str:
        self.output_ref = self.store.write(artifact, payload)
        return self.output_ref.evidence_id


@dataclass
class _Run:
    config: AgentConfig
    interpreter: NoticeInterpreter
    store: RunEvidence
    repository_factory: Callable[[AgentConfig], OperationalRepository]
    session_id: str | None = None
    session_owner: str | None = None
    registry: SessionRegistry | None = None
    session_config_identity: dict | None = None
    session_action_id: str | None = None
    followup_interpreter: FollowUpInterpreter | None = None
    started_at: str = field(default_factory=utc_now)
    started_tick: float = field(default_factory=perf_counter)
    repository: OperationalRepository | None = None
    tools: MaritimeTools | None = None
    nodes: list[NodeTransition] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    engine_executions: dict = field(default_factory=dict)
    model_call: dict = field(default_factory=lambda: {"status": "NOT_APPLICABLE"})
    dataset_error: AgentError | None = None
    policy_error: AgentError | None = None
    planner: object | None = None

    def error(self, stage: str, code: str, message: str, exc: Exception) -> AgentError:
        if isinstance(exc, (ToolIntegrityError, EventValidationError)):
            message = str(exc)
        # Dependency exceptions can contain credentials, URIs and queries.
        return AgentError(code=code, stage=stage, message=self.store.redact_text(message),
                          exception_type=type(exc).__name__)

    def identify_inputs(self) -> None:
        try:
            self.store.dataset_identity = read_dataset_identity(self.config.dataset_dir)
            expected = self.config.expected_dataset_sha256
            if expected and self.store.dataset_identity.manifest_sha256 != expected:
                raise ToolIntegrityError("Dataset manifest does not match the configured SHA-256.")
        except Exception as exc:
            self.dataset_error = self.error("validate_event", "DATASET_IDENTITY_ERROR",
                                            "The canonical dataset identity could not be verified.", exc)
        try:
            self.store.policy_sha256 = sha256(self.config.policy_path.read_bytes())
            if self.config.expected_policy_sha256 and self.store.policy_sha256 != self.config.expected_policy_sha256:
                raise ToolIntegrityError("Recovery policy does not match the configured SHA-256.")
        except Exception as exc:
            self.policy_error = self.error("compute_recovery", "POLICY_IDENTITY_ERROR",
                                           "The recovery policy identity could not be verified.", exc)

    def open_tools(self) -> MaritimeTools:
        if self.dataset_error:
            raise _StageFailure(self.dataset_error)
        identity = self.store.dataset_identity
        assert identity is not None
        self.repository = self.repository_factory(self.config)
        self.tools = MaritimeTools(self.config.dataset_dir, self.repository, identity, self.config.backend)
        self.tools.verify_identity()
        return self.tools

    def read_policy(self) -> dict:
        if self.policy_error:
            raise _StageFailure(self.policy_error)
        self.verify_policy()
        policy = policy_at(self.config.policy_path)
        self.verify_policy()
        return policy

    def verify_policy(self) -> None:
        if sha256(self.config.policy_path.read_bytes()) != self.store.policy_sha256:
            raise ToolIntegrityError("The recovery policy changed during the run.")

    def enter(self, name: str) -> AgentState:
        self.nodes.append(NodeTransition(node=name, entered_at=utc_now()))
        if self.registry and self.session_id and self.session_owner and name not in {
                "finalize_response", "handle_failure", "save_clarification"}:
            try:
                self.registry.reserve(self.session_id, self.session_owner, "controller_steps")
            except SessionError as exc:
                return {"current_stage": name, "errors": [AgentError(
                    code=exc.code, stage=name, message=str(exc),
                )]}
        return {"current_stage": name}

    @contextmanager
    def tool_call(self, stage: str, artifact: Artifact, payload, code: str, message: str):
        name = artifact.value[0]
        tool_call_id = f"{self.store.run_id}:call-{len(self.tool_calls) + 1:03d}"
        started_at, tick = utc_now(), perf_counter()
        input_ref = None
        error = None
        artifacts = _ToolArtifacts(self.store)
        try:
            if self.registry and self.session_id and self.session_owner:
                self.registry.reserve(self.session_id, self.session_owner, "tool_invocations")
            input_ref = self.store.write(artifact, payload)
            yield artifacts
        except Exception as exc:
            if isinstance(exc, _StageFailure):
                error = exc.error
            elif isinstance(exc, SessionError):
                error = AgentError(code=exc.code, stage=stage, message=str(exc))
            else:
                error = self.error(stage, "ENGINE_INTEGRITY_ERROR" if isinstance(exc, ToolIntegrityError)
                                   else code, message, exc)
            raise _StageFailure(error) from exc
        finally:
            self.tool_calls.append(ToolCall(
                tool_call_id=tool_call_id, tool=name, started_at=started_at, ended_at=utc_now(),
                duration_seconds=perf_counter() - tick, status="FAILED" if error else "SUCCEEDED",
                input_evidence_id=input_ref.evidence_id if input_ref else None,
                output_evidence_id=artifacts.output_ref.evidence_id if artifacts.output_ref else None,
                error=error,
            ))


def _interpret_notice(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("interpret_notice")
    if result.get("errors"):
        return result
    try:
        with run.tool_call("interpret_notice", Artifact.INTERPRETER_INPUT, {"notice": state["notice"]},
                           "INTERPRETER_FAILURE", "The configured interpreter did not return a valid result.") as call:
            run.model_call = {"status": "STARTED", "attempts": []}
            try:
                if run.registry and run.session_id and run.session_owner:
                    attempt_limit = getattr(getattr(run.interpreter, "config", None), "max_attempts", 0)
                    if attempt_limit:
                        run.registry.reserve(run.session_id, run.session_owner, "model_attempts", attempt_limit)
                if hasattr(run.interpreter, "interpret_with_telemetry"):
                    parsed, run.model_call = run.interpreter.interpret_with_telemetry(state["notice"])
                else:
                    parsed = run.interpreter.interpret(state["notice"])
                    run.model_call = getattr(run.interpreter, "last_call", {"status": "NOT_APPLICABLE"})
                interpretation = NoticeInterpretation.model_validate(parsed)
            except Exception as exc:
                run.model_call = getattr(exc, "telemetry", run.model_call)
                call.output(Artifact.INTERPRETATION, {
                    "schema_version": "3.0", "interpretation": None,
                    "model_call": run.model_call, "error_type": type(exc).__name__,
                })
                raise
            call.output(Artifact.INTERPRETATION, {
                "schema_version": "3.0", "interpretation": interpretation.model_dump(mode="json"),
                "model_call": run.model_call,
            })
            if interpretation.errors:
                raise _StageFailure(AgentError(
                    code="INTERPRETATION_ERROR", stage="interpret_notice",
                    message="The interpreter reported errors. See the interpretation evidence.",
                ))
            result["interpretation"] = interpretation
            if state.get("session_id"):
                result["event_ids"] = [str(uuid5(UUID(state["session_id"]),
                                                   f'{state.get("turn_id", "turn")}:event:{index + 1}'))
                                        for index in range(len(interpretation.events))]
                result["model_call_history"] = [*state.get("model_call_history", []), {
                    "turn_id": state.get("turn_id"), "kind": "INITIAL_NOTICE", **run.model_call,
                }]
    except _StageFailure as exc:
        result["errors"] = [exc.error]
    return result


def _validate_event(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("validate_event")
    if state["errors"] or result.get("errors"):
        if result.get("errors"):
            return result
        return result
    interpretation = None
    events = []
    unresolved = []
    verifications: list[FieldVerification] = []
    unsupported_conditions: list[str] = []
    entity_links: list[Record] = []
    try:
        interpretation = state["interpretation"]
        needs_entities = any(event.target_port_text or event.target_service_text for event in interpretation.events)
        entities = None
        if needs_entities:
            tools = run.open_tools()
            entities = CanonicalEntities(tools.repository)
        events, unresolved = prepare_events(
            interpretation, state["request_id"], state["notice"],
            require_evidence=run.interpreter.mode == "LLM_STRUCTURED_OUTPUT",
            entities=entities, verification_sink=verifications, entity_link_sink=entity_links,
        )
        result["unresolved_fields"] = unresolved
        if interpretation.extracted_preferences or run.interpreter.mode == "LLM_STRUCTURED_OUTPUT":
            try:
                extracted, objective_unresolved = normalize_requested_objectives(interpretation)
                unresolved.extend(objective_unresolved)
                preference_verifications = validate_extracted_preferences(
                    extracted, state["notice"], interpretation.preference_evidence,
                    require_evidence=run.interpreter.mode == "LLM_STRUCTURED_OUTPUT",
                )
                verifications.extend(preference_verifications)
                explicit = state.get("explicit_preference_fields", [])
                merged = state["preferences"].as_dict()
                current = state["preferences"].as_dict()
                for key, value in extracted.items():
                    if key in state.get("session_preference_overrides", {}):
                        continue
                    incoming = RecoveryPreferences.from_mapping({key: value}).as_dict()[key]
                    existing = RecoveryPreferences.from_mapping({key: current[key]}).as_dict()[key]
                    equal = (Decimal(str(incoming)) == Decimal(str(existing))
                             if key == "max_additional_cost_usd" and incoming is not None and existing is not None
                             else incoming == existing)
                    if key in explicit and not equal:
                        unresolved.append(UnresolvedField(
                            field=f"preferences.{key}", code="CONFLICTING_PREFERENCE",
                            question=f"The notice and structured preference conflict on {key}. Which should apply?",
                        ))
                    elif key not in explicit:
                        merged[key] = value
                result["preferences"] = RecoveryPreferences.from_mapping(merged)
                result["unresolved_fields"] = unresolved
            except ValueError as exc:
                result["errors"] = [run.error(
                    "validate_event", "INVALID_PREFERENCE", "The notice contains an unsupported recovery preference.", exc,
                )]
                run.store.write(Artifact.SEMANTIC_VALIDATION, {
                    "schema_version": "1.0", "checks": [item.model_dump(mode="json") for item in verifications],
                    "unresolved_fields": [item.model_dump(mode="json") for item in unresolved],
                })
                return result
        unsupported_conditions = unexplained_conditions(
            interpretation,
            [condition for event in interpretation.events for condition in event.unsupported_conditions],
        )
        if unsupported_conditions:
            result["errors"] = [run.error(
                "validate_event", "UNSUPPORTED_EVENT_TYPE", "The notice includes unsupported operational conditions.",
                EventValidationError("; ".join(unsupported_conditions)),
            )]
            result["unresolved_fields"] = unresolved
            run.store.write(Artifact.SEMANTIC_VALIDATION, {
                "schema_version": "1.0", "checks": [item.model_dump(mode="json") for item in verifications],
                "unresolved_fields": [item.model_dump(mode="json") for item in unresolved],
            })
            return result
        if not unresolved:
            try:
                tools = run.open_tools()
                if entities is None:
                    entities = CanonicalEntities(tools.repository)
                    events, unresolved = prepare_events(
                        interpretation, state["request_id"], state["notice"],
                        entities=entities, entity_link_sink=entity_links,
                    )
                    result["unresolved_fields"] = unresolved
                if not unresolved:
                    scenario = entities.validate(f'{state["request_id"]}-scenario', events)
                    tools.verify_identity()
                    run.store.write(Artifact.SCENARIO, scenario.phase3_payload())
                    result["validated_scenario"] = scenario
            except EntityResolutionIssue as exc:
                unresolved.append(UnresolvedField(
                    event_index=exc.event_index, field=exc.field, code=exc.code,
                    question=exc.question, candidates=exc.candidates,
                ))
                result["unresolved_fields"] = unresolved
        run.store.write(Artifact.SEMANTIC_VALIDATION, {
            "schema_version": "1.0", "checks": [item.model_dump(mode="json") for item in verifications],
            "unresolved_fields": [item.model_dump(mode="json") for item in result.get("unresolved_fields", unresolved)],
        })
    except _StageFailure as exc:
        result["errors"] = [exc.error]
    except CanonicalDataError as exc:
        result["errors"] = [run.error("validate_event", "CANONICAL_DATA_FAILURE",
                                     "Canonical entity data failed integrity checks.", exc)]
    except EventValidationError as exc:
        result["errors"] = [run.error("validate_event", "INVALID_EVENT", "Invalid event.", exc)]
    except Exception as exc:
        result["errors"] = [run.error("validate_event", "CANONICAL_VALIDATION_FAILURE",
                                     "Canonical validation failed. Check the operational repository.", exc)]
    finally:
        if interpretation is not None:
            normalized_events = []
            for index, event in enumerate(events):
                row = dict(event)
                if index < len(interpretation.events):
                    original = interpretation.events[index]
                    row["target_port_text"] = original.target_port_text
                    row["target_service_text"] = original.target_service_text
                    for key in ("target_country_hint", "target_region_hint", "target_location_type",
                                "operation_scope_status"):
                        value = getattr(original, key)
                        if value is not None:
                            row[key] = value
                    if original.excluded_operations:
                        row["excluded_operations"] = original.excluded_operations
                    if original.duration_components or original.duration_value is not None:
                        row["source_duration_quantity"] = {
                            "value": original.duration_value, "unit": original.duration_unit,
                            "components": [part.model_dump(mode="json") for part in original.duration_components],
                        }
                    if original.delay_components or original.delay_value is not None:
                        row["source_delay_quantity"] = {
                            "value": original.delay_value, "unit": original.delay_unit,
                            "components": [part.model_dump(mode="json") for part in original.delay_components],
                        }
                normalized_events.append(row)
            unresolved_rows = result.get("unresolved_fields", unresolved)
            canonical = result.get("validated_scenario")
            if result.get("errors"):
                readiness = "REJECT"
            elif unresolved_rows:
                readiness = "CLARIFY"
            elif canonical is not None:
                readiness = "READY"
            else:
                readiness = "VERIFICATION_REQUIRED"
            run.store.write(Artifact.NORMALIZED_INTERPRETATION, {
                "schema_version": "1.0", "events": normalized_events, "entity_links": entity_links,
                "canonical_events": ([item.model_dump(mode="json") for item in canonical.events]
                                     if canonical is not None else []),
                "extracted_preferences": interpretation.extracted_preferences,
                "requested_objectives": interpretation.requested_objectives,
                "effective_preferences": result.get("preferences", state["preferences"]).as_dict(),
                "unresolved_fields": [item.model_dump(mode="json") for item in unresolved_rows],
                "unsupported_conditions": unsupported_conditions,
                "assistant_directed_instructions": interpretation.assistant_directed_instructions,
                "semantic_verification": [item.model_dump(mode="json") for item in verifications],
                "execution_readiness": readiness,
            })
    return result


def _analyze_impact(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("analyze_impact")
    if result.get("errors"):
        return result
    scenario = state["validated_scenario"]
    assert run.tools is not None
    try:
        with run.tool_call("analyze_impact", Artifact.PHASE3_INPUT, {
            "scenario": scenario.phase3_payload(), "investigation": "full",
            "repository_backend": run.config.backend,
        }, "PHASE3_FAILURE", "Phase 3 could not establish affected shipment membership.") as call:
            run.tools.verify_identity()
            run.engine_executions["phase3_explicit"] = {"mode": "full", "status": "NO_RESULT"}
            raw = run.tools.analyze(scenario)
            run.engine_executions["phase3_explicit"]["status"] = "RETURNED"
            evidence_id = call.output(Artifact.PHASE3_OUTPUT, raw)
            result["phase3_evidence_id"] = evidence_id
            impact = run.tools.summarize_impact(scenario, raw, evidence_id)
            result.update(affected_shipment_ids=[row.shipment_id for row in impact.records],
                          impacts=impact.records, phase3_impact_signature=impact.signature,
                          impact_summary=impact.summary, claims=impact.claims)
    except _StageFailure as exc:
        result["errors"] = [exc.error]
    return result


def _compute_recovery(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("compute_recovery")
    if result.get("errors"):
        return result
    scenario = state["validated_scenario"]
    assert run.tools is not None
    try:
        with run.tool_call("compute_recovery", Artifact.PHASE4_INPUT, {
            "scenario": scenario.phase3_payload(), "preferences": state["preferences"].as_dict(),
            "explicit_phase3_evidence_id": state["phase3_evidence_id"], "repository_backend": run.config.backend,
        }, "PHASE4_FAILURE", "Phase 4 recovery could not be established. Review the execution evidence.") as call:
            policy = run.read_policy()
            run.tools.verify_identity()
            run.engine_executions["phase4_ranked"] = {"status": "NO_RESULT"}
            embedded = {"mode": "targeted" if run.config.backend == "neo4j" else "full",
                        "status": "UNCONFIRMED", "agrees_with_explicit_phase3": None}
            run.engine_executions["phase3_embedded_in_phase4"] = embedded
            raw = run.tools.recover(scenario, policy, state["preferences"])
            run.engine_executions["phase4_ranked"]["status"] = "RETURNED"
            embedded.update(status="RETURNED", investigation=run.tools.repository.last_investigation)
            evidence_id = call.output(Artifact.PHASE4_OUTPUT, raw)
            result["phase4_evidence_id"] = evidence_id
            run.verify_policy()
            try:
                recovery = run.tools.summarize_recovery(
                    scenario, state["phase3_impact_signature"], state["impacts"],
                    raw, policy, state["preferences"], evidence_id,
                )
            except EmbeddedImpactMismatch:
                embedded["agrees_with_explicit_phase3"] = False
                raise
            embedded["agrees_with_explicit_phase3"] = True
            result.update(recovery=recovery.records, recovery_summary=recovery.summary,
                          claims=state["claims"] + recovery.claims)
    except _StageFailure as exc:
        result["errors"] = [exc.error]
    return result


def _planner_action_summaries(trace: list[Record], limit: int = 8) -> list[Record]:
    """Keep planner context compact; raw provider telemetry stays in evidence/trace only."""
    fields = ("action_id", "action", "tool_name", "shipment_id", "port_id", "direction",
              "admission", "observation_id")
    return [{key: row[key] for key in fields if key in row} for row in trace[-limit:]]


def _planner_observation_summaries(observations: list[Record], limit: int = 8) -> list[Record]:
    """Expose compact verified facts while keeping complete bounded artifacts out of prompt context."""
    summaries = []
    for row in observations[-limit:]:
        facts = row.get("facts", {})
        if row.get("tool_name") == "inspect_shipment_route" and isinstance(facts, dict):
            legs = facts.get("legs", [])
            compact_facts = {"shipment_id": facts.get("shipment_id"), "plan_id": facts.get("plan_id"),
                             "legs": [{key: leg.get(key) for key in
                                       ("sequence", "service_id", "origin_port_id", "destination_port_id")}
                                      for leg in legs[:12]]}
        elif row.get("tool_name") == "inspect_connected_services" and isinstance(facts, list):
            compact_facts = [{key: service.get(key) for key in
                              ("service_id", "origin_port_id", "destination_port_id",
                               "departure_frequency_days", "transit_days", "min_transfer_hours")}
                             for service in facts[:24]]
        else:
            compact_facts = facts if isinstance(facts, (str, int, float, bool, type(None))) else {}
        summaries.append({key: row.get(key) for key in
                          ("observation_id", "tool_name", "status", "completeness", "scope", "missing_fields")}
                         | {"facts": compact_facts,
                            "limits": {"truncated": row.get("limits", {}).get("truncated", False)}})
    return summaries


def _relevant_recovery_constraints(recovery: list[RecoveryRecord]) -> dict[str, list[Record]]:
    """Expose only user constraints that Phase 4 diagnostics show excluded candidates."""
    failure_to_field = {
        "REQUEST_LATEST_ARRIVAL": "latest_arrival",
        "MAX_ADDITIONAL_MODELED_COST": "max_additional_cost_usd",
    }
    relevant: dict[str, list[Record]] = {}
    for row in recovery:
        diagnostics = row.search_diagnostics
        for rejected in diagnostics.get("rejected_candidates", []):
            if rejected.get("stage") != "REQUEST_PREFERENCES":
                continue
            for failure in rejected.get("failure_reasons", []):
                field_name = failure_to_field.get(failure)
                if field_name is None:
                    continue
                evidence = {"shipment_id": row.shipment_id, "constraint_failure": failure}
                bucket = relevant.setdefault(field_name, [])
                if evidence not in bucket:
                    bucket.append(evidence)
    return relevant


def _explicit_investigation_needs_observation(request: str | None,
                                              observations: list[Record]) -> bool:
    """Keep an explicit graph-fact request open until a scoped KG read is recorded."""
    return bool(request and request.strip()) and not observations


def _diagnose_recovery(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    """Choose evidence-driven follow-up actions after authoritative Phase 4 results."""
    run = runtime.context
    result = run.enter("diagnose_recovery")
    if result.get("errors") or run.config.execution_mode != "kg_grounded":
        return result
    from .investigation import (InvestigationPlanner, PlannerInvocationError, action_fingerprint,
                                inspect_connected, inspect_route, validate_action_arguments)
    if run.planner is None:
        if not hasattr(run.interpreter, "_model"):
            return {"errors": [AgentError(code="KG_PLANNER_UNAVAILABLE", stage="diagnose_recovery",
                                          message="KG-grounded mode requires the configured structured LLM.")]}
        run.planner = InvestigationPlanner(run.interpreter._model)
    observations = list(state.get("investigation_observations", []))
    trace = list(state.get("investigation_trace", []))
    scenario = state["validated_scenario"]
    interpretation = state.get("interpretation")
    user_owned_preferences = set(state.get("explicit_preference_fields", []))
    if interpretation is not None:
        user_owned_preferences.update(interpretation.extracted_preferences)
    user_owned_preferences &= {"latest_arrival", "max_additional_cost_usd"}
    declined_constraints = set(state.get("declined_constraint_revisions", []))
    user_owned_preferences -= declined_constraints
    relevant_constraints = {key: value for key, value in
                            _relevant_recovery_constraints(state.get("recovery", [])).items()
                            if key not in declined_constraints}
    allowed_shipments = set(state.get("affected_shipment_ids") or [])
    allowed_ports = {event.target_port_id for event in scenario.events if event.target_port_id}
    for observation in observations:
        facts = observation.get("facts", {})
        if observation.get("tool_name") == "inspect_shipment_route":
            for leg in facts.get("legs", []):
                allowed_ports.update(port for port in (leg.get("origin_port_id"), leg.get("destination_port_id"))
                                     if isinstance(port, str))
        if observation.get("tool_name") == "inspect_connected_services":
            for service in facts if isinstance(facts, list) else []:
                allowed_ports.update(port for port in (service.get("origin_port_id"), service.get("destination_port_id"))
                                     if isinstance(port, str))
    attempted = {json.dumps([row.get("tool_name"), row.get("shipment_id"), row.get("port_id"),
                             row.get("direction")], separators=(",", ":"))
                 for row in trace if row.get("action") == "INVESTIGATE_KG" and
                 row.get("admission") not in {"REJECTED_INVALID_ARGUMENTS", "REJECTED_OUT_OF_SCOPE"}}
    controller_feedback: list[str] = []
    repairs = 0
    investigations = len(observations)
    try:
        assert run.repository is not None
        for index in range(len(trace), run.config.max_planner_attempts):
            if run.registry and run.session_id and run.session_owner:
                run.registry.reserve(run.session_id, run.session_owner, "model_attempts", 1)
            outcomes = [{"shipment_id": row.shipment_id, "decision": row.decision,
                         "recovery_status": row.recovery_status,
                         "reason_code": row.reason_code,
                         "search_completeness_status": row.search_completeness_status,
                         "missing_information": row.missing_information}
                        for row in state.get("recovery", [])]
            action, telemetry = run.planner.choose({
                "scenario_revision": 1,
                "current_user_intent": state.get("investigation_request") or state.get("notice", ""),
                "explicit_investigation_request": state.get("investigation_request"),
                "events": [event.model_dump(mode="json") for event in scenario.events],
                "effective_preferences": state["preferences"].as_dict(),
                "phase3": {"affected_shipments": len(allowed_shipments),
                           "shipment_ids": sorted(allowed_shipments), "summary": state.get("impact_summary", {})},
                "valid_evidence_refs": [state["phase3_evidence_id"], state["phase4_evidence_id"],
                                        *[row["observation_id"] for row in observations]],
                "phase4_outcomes": outcomes, "observations": _planner_observation_summaries(observations),
                "attempted_actions": _planner_action_summaries(trace),
                "controller_feedback": controller_feedback[-2:],
                "allowed_actions": ["inspect_shipment_route", "inspect_connected_services",
                                    "REQUEST_CLARIFICATION", "COMPLETE"],
                "user_owned_fields": sorted(user_owned_preferences),
                "phase4_relevant_user_constraints": relevant_constraints,
                "previously_declined_constraint_revisions": sorted(declined_constraints),
                "allowed_shipment_ids": sorted(allowed_shipments), "allowed_port_ids": sorted(allowed_ports),
                "remaining_planner_attempts": run.config.max_planner_attempts - index,
                "model": getattr(getattr(run.interpreter, "config", None), "model", None),
            })
            run.engine_executions.setdefault("kg_planner", []).append({
                "action_id": f"plan-{index + 1:02d}", **telemetry,
            })
            action_record = {"action_id": f"plan-{index + 1:02d}", **action.model_dump(mode="json"),
                             "telemetry": telemetry}
            try:
                validate_action_arguments(action)
            except ValueError:
                action_record["admission"] = "REJECTED_INVALID_ARGUMENTS"
                trace.append(action_record)
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeatedly supplied incompatible action arguments")
                controller_feedback.append("Rejected action: provide only arguments required by the selected action.")
                continue
            if action.evidence_refs and any(ref not in {row["observation_id"] for row in observations}
                                            | {state["phase3_evidence_id"], state["phase4_evidence_id"]}
                                            for ref in action.evidence_refs):
                action_record["admission"] = "REJECTED_INVALID_EVIDENCE_REFERENCE"
                trace.append(action_record)
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeated invalid evidence references beyond the repair budget")
                controller_feedback.append("Rejected action: cite only an ID listed in valid_evidence_refs.")
                continue
            scope_error = None
            if action.action == "INVESTIGATE_KG":
                if action.tool_name == "inspect_shipment_route":
                    if action.shipment_id is None or action.shipment_id not in allowed_shipments:
                        scope_error = "shipment ID is missing or outside allowed_shipment_ids"
                elif action.tool_name == "inspect_connected_services":
                    if action.port_id is None or action.port_id not in allowed_ports or action.direction is None:
                        scope_error = "port ID or direction is missing or outside allowed_port_ids"
                else:
                    scope_error = "tool is not allowlisted"
            if scope_error:
                action_record["admission"] = "REJECTED_INVALID_TOOL_SCOPE"
                trace.append(action_record)
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeatedly supplied an out-of-scope investigation action")
                controller_feedback.append(
                    f"Rejected investigation: {scope_error}. Select an in-scope shipment route or provide an allowed port and direction."
                )
                continue
            trace.append(action_record)
            if action.action == "COMPLETE":
                if _explicit_investigation_needs_observation(
                        state.get("investigation_request"), observations):
                    trace[-1]["admission"] = "REJECTED_EXPLICIT_INVESTIGATION_UNANSWERED"
                    repairs += 1
                    if repairs > run.config.max_invalid_action_repairs:
                        raise ValueError("Planner attempted to complete an explicit graph investigation without a KG observation")
                    controller_feedback.append(
                        "The explicit graph-fact request has no KG observation yet. Use one in-scope read-only investigation before completing."
                    )
                    continue
                if {row.shipment_id for row in state.get("recovery", [])} != allowed_shipments:
                    raise ValueError("Planner completion would omit an affected shipment")
                trace[-1]["admission"] = "ACCEPTED_ALL_IMPACTED_SHIPMENTS_HAVE_PHASE4_RESULTS"
                break
            if action.action == "REQUEST_CLARIFICATION":
                field = action.clarification_field
                user_fields = user_owned_preferences
                outcomes_show_gap = any(row.recovery_status != "RECOVERED" for row in state.get("recovery", []))
                if field not in {"latest_arrival", "max_additional_cost_usd"} or field not in user_fields:
                    raise ValueError("Clarification must target an explicitly supplied user-owned requirement")
                if field not in relevant_constraints:
                    trace[-1]["admission"] = "REJECTED_CONSTRAINT_NOT_SHOWN_RELEVANT_BY_PHASE4"
                    repairs += 1
                    if repairs > run.config.max_invalid_action_repairs:
                        raise ValueError("Planner repeatedly requested an irrelevant constraint clarification")
                    controller_feedback.append("Rejected clarification: Phase 4 did not show that requirement excluding a candidate.")
                    continue
                if not outcomes_show_gap or state["phase4_evidence_id"] not in action.evidence_refs:
                    raise ValueError("Clarification requires current Phase 4 evidence of an unresolved recovery outcome")
                trace[-1]["admission"] = "ACCEPTED_USER_DECISION_REQUIRED"
                trace[-1]["clarification_field"] = field
                shipment_ids = sorted({item["shipment_id"] for item in relevant_constraints[field]})
                if field == "latest_arrival":
                    question = (f"Phase 4 found replacement candidates for {len(shipment_ids)} affected shipment(s) "
                                "that violate your latest-arrival requirement. Would you like to revise that "
                                "requirement? It will remain in force unless you confirm a change.")
                else:
                    question = (f"Phase 4 found replacement candidates for {len(shipment_ids)} affected shipment(s) "
                                "that exceed your additional-cost limit. Would you like to revise that "
                                "limit? It will remain in force unless you confirm a change.")
                run.store.write_dynamic("agent", "investigation/post-recovery-trace.json",
                                        {"observations": observations, "decision_trace": trace})
                return {"investigation_observations": observations, "investigation_trace": trace,
                        "investigation_status": "CLARIFICATION_REQUIRED",
                        "unresolved_fields": [UnresolvedField(
                            field=f"preferences.{field}", question=question,
                            kind="MISSING", code="USER_DECISION")]}
            if action.action != "INVESTIGATE_KG":
                raise ValueError("Only a scoped KG investigation or grounded COMPLETE is legal after Phase 4")
            if investigations >= run.config.max_kg_investigations:
                raise ValueError("KG investigation call budget is exhausted")
            if action.tool_name == "inspect_shipment_route":
                if action.shipment_id is None or action.shipment_id not in allowed_shipments:
                    raise ValueError("Planner proposed an out-of-scope shipment ID")
                scope = {"shipment_id": action.shipment_id}
                key = action_fingerprint(action)
                call = lambda: inspect_route(run.repository, action.shipment_id, allowed_shipments)
            elif action.tool_name == "inspect_connected_services":
                if action.port_id is None or action.port_id not in allowed_ports or action.direction is None:
                    raise ValueError("Planner proposed an out-of-scope port or missing direction")
                scope = {"port_id": action.port_id, "direction": action.direction}
                key = action_fingerprint(action)
                call = lambda: inspect_connected(run.repository, action.port_id, action.direction, allowed_ports)
            else:
                raise ValueError("Planner action does not name an allowlisted investigation tool")
            if key in attempted:
                trace[-1]["admission"] = "REJECTED_DUPLICATE_TOOL_CALL"
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeated an identical investigation beyond the repair budget")
                controller_feedback.append("Rejected action: this exact tool and argument set was already attempted. Choose a different grounded action.")
                continue
            attempted.add(key)
            if run.registry and run.session_id and run.session_owner:
                run.registry.reserve(run.session_id, run.session_owner, "tool_invocations", 1)
            input_ref = run.store.write_dynamic("agent", f"investigation/action-{index + 1:02d}-input.json",
                                                action.model_dump(mode="json"))
            started_at, tick = utc_now(), perf_counter()
            facts = call()
            observation = {"observation_id": f"obs-{len(observations) + 1:04d}",
                           "action_id": action_record["action_id"], "tool_name": action.tool_name,
                           "scenario_revision": 1, "backend": run.config.backend,
                           "dataset_identity": (run.store.dataset_identity.model_dump(mode="json")
                                                if run.store.dataset_identity else None),
                           "scope": scope, **facts}
            observations.append(observation)
            investigations += 1
            if action.tool_name == "inspect_shipment_route":
                for leg in observation.get("facts", {}).get("legs", []):
                    allowed_ports.update(port for port in (leg.get("origin_port_id"), leg.get("destination_port_id"))
                                         if isinstance(port, str))
            trace[-1]["observation_id"] = observation["observation_id"]
            output_ref = run.store.write_dynamic("agent", f"investigation/observation-{len(observations):04d}.json",
                                                 observation)
            run.tool_calls.append(ToolCall(
                tool_call_id=f"{run.store.run_id}:kg-{len(observations):03d}", tool=action.tool_name,
                started_at=started_at, ended_at=utc_now(), duration_seconds=perf_counter() - tick,
                status=("SUCCEEDED" if observation.get("status") in {"OK", "EMPTY", "INCOMPLETE"} else "FAILED"),
                input_evidence_id=input_ref.evidence_id,
                output_evidence_id=output_ref.evidence_id,
                error=(None if observation.get("status") in {"OK", "EMPTY", "INCOMPLETE"}
                       else AgentError(code=str(observation.get("status")), stage="diagnose_recovery",
                                       message="KG investigation returned a typed failure observation.")),
            ))
        else:
            raise ValueError("Planner attempt budget ended before a grounded terminal decision")
        run.store.write_dynamic("agent", "investigation/post-recovery-trace.json",
                                {"observations": observations, "decision_trace": trace})
        return {"investigation_observations": observations, "investigation_trace": trace,
                "investigation_status": "COMPLETE"}
    except Exception as exc:
        if isinstance(exc, PlannerInvocationError):
            failure = {"action": "PLANNER_CALL_FAILED", "telemetry": exc.telemetry}
            trace.append(failure)
            run.store.write_dynamic("agent", f"investigation/planner-failure-{len(trace):02d}.json", failure)
        return {"investigation_observations": observations, "investigation_trace": trace,
                "investigation_status": "INCOMPLETE",
                "errors": [run.error("diagnose_recovery", "KG_DIAGNOSIS_INCOMPLETE",
                                      run.store.redact_text(str(exc)) or "Planner outcome review failed.", exc)]}


def _investigate_kg(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    """Let the configured model choose bounded, allowlisted reads before Phase 4."""
    run = runtime.context
    result = run.enter("investigate_kg")
    if result.get("errors"):
        return result
    if run.config.execution_mode != "kg_grounded":
        return result
    if run.config.backend != "neo4j" or not hasattr(run.interpreter, "_model"):
        return {"errors": [AgentError(code="KG_PLANNER_UNAVAILABLE", stage="investigate_kg",
                                      message="KG-grounded mode requires the configured structured LLM and Neo4j.")]}
    from .investigation import (InvestigationPlanner, PlannerInvocationError, action_fingerprint,
                                inspect_connected, inspect_route, validate_action_arguments)
    if run.planner is None:
        run.planner = InvestigationPlanner(run.interpreter._model)
    observations = list(state.get("investigation_observations", []))
    trace = list(state.get("investigation_trace", []))
    scenario = state["validated_scenario"]
    allowed_shipments = set(state.get("affected_shipment_ids") or [])
    allowed_ports = {event.target_port_id for event in scenario.events if event.target_port_id}
    attempted: set[str] = set()
    controller_feedback: list[str] = []
    repairs = 0
    investigations = 0
    try:
        assert run.repository is not None
        for index in range(run.config.max_planner_attempts):
            if run.registry and run.session_id and run.session_owner:
                run.registry.reserve(run.session_id, run.session_owner, "model_attempts", 1)
            context = {
                "scenario_revision": 1, "events": [event.model_dump(mode="json") for event in scenario.events],
                "current_user_intent": state.get("investigation_request") or state.get("notice", ""),
                "effective_preferences": state["preferences"].as_dict(),
                "phase3": {"affected_shipments": len(state.get("impacts", [])),
                           "shipment_ids": sorted(allowed_shipments), "summary": state.get("impact_summary", {})},
                "valid_evidence_refs": [state["phase3_evidence_id"],
                                        *[row["observation_id"] for row in observations]],
                "observations": _planner_observation_summaries(observations), "attempted_actions": sorted(attempted),
                "controller_feedback": controller_feedback[-2:],
                "allowed_actions": ["inspect_shipment_route", "inspect_connected_services", "RUN_RECOVERY"],
                "allowed_shipment_ids": sorted(allowed_shipments), "allowed_port_ids": sorted(allowed_ports),
                "remaining_planner_attempts": run.config.max_planner_attempts - index,
                "model": getattr(getattr(run.interpreter, "config", None), "model", None),
            }
            action, telemetry = run.planner.choose(context)
            run.engine_executions.setdefault("kg_planner", []).append({
                "action_id": f"plan-{index + 1:02d}", **telemetry,
            })
            action_record = {"action_id": f"plan-{index + 1:02d}", **action.model_dump(mode="json"),
                             "telemetry": telemetry}
            try:
                validate_action_arguments(action)
            except ValueError:
                action_record["admission"] = "REJECTED_INVALID_ARGUMENTS"
                trace.append(action_record)
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeatedly supplied incompatible action arguments")
                controller_feedback.append("Rejected action: provide only arguments required by the selected action.")
                continue
            if action.evidence_refs and any(ref not in {row["observation_id"] for row in observations}
                                            | {state["phase3_evidence_id"]}
                                            for ref in action.evidence_refs):
                action_record["admission"] = "REJECTED_INVALID_EVIDENCE_REFERENCE"
                trace.append(action_record)
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeated invalid evidence references beyond the repair budget")
                controller_feedback.append("Rejected action: cite only an ID listed in valid_evidence_refs.")
                continue
            trace.append(action_record)
            if action.action == "RUN_RECOVERY":
                break
            if action.action in {"COMPLETE", "STOP_INCOMPLETE"}:
                trace[-1]["admission"] = "REJECTED_PREMATURE_TERMINAL_ACTION"
                repairs += 1
                if repairs > run.config.max_invalid_action_repairs:
                    raise ValueError("Planner repeatedly proposed a terminal action before required Phase 4 recovery")
                controller_feedback.append("Rejected action: Phase 4 recovery is mandatory for this eligible impact; choose RUN_RECOVERY before completion.")
                continue
            if action.tool_name == "inspect_shipment_route":
                if action.shipment_id is None or action.shipment_id not in allowed_shipments:
                    raise ValueError("Planner proposed an out-of-scope shipment ID")
                key = action_fingerprint(action)
                if key in attempted:
                    trace[-1]["admission"] = "REJECTED_DUPLICATE_TOOL_CALL"
                    repairs += 1
                    if repairs > run.config.max_invalid_action_repairs:
                        raise ValueError("Planner repeated an identical investigation beyond the repair budget")
                    controller_feedback.append("Rejected action: this exact tool and argument set was already attempted. Choose a different grounded action.")
                    continue
                attempted.add(key)
                if investigations >= run.config.max_kg_investigations:
                    raise ValueError("KG investigation call budget is exhausted")
                if run.registry and run.session_id and run.session_owner:
                    run.registry.reserve(run.session_id, run.session_owner, "tool_invocations", 1)
                input_ref = run.store.write_dynamic("agent", f"investigation/action-{index + 1:02d}-input.json",
                                                    action.model_dump(mode="json"))
                started_at, tick = utc_now(), perf_counter()
                observation = inspect_route(run.repository, action.shipment_id, allowed_shipments)
                scope = {"shipment_id": action.shipment_id}
            elif action.tool_name == "inspect_connected_services":
                if action.port_id is None or action.port_id not in allowed_ports or action.direction is None:
                    raise ValueError("Planner proposed an out-of-scope port or missing direction")
                key = action_fingerprint(action)
                if key in attempted:
                    trace[-1]["admission"] = "REJECTED_DUPLICATE_TOOL_CALL"
                    repairs += 1
                    if repairs > run.config.max_invalid_action_repairs:
                        raise ValueError("Planner repeated an identical investigation beyond the repair budget")
                    controller_feedback.append("Rejected action: this exact tool and argument set was already attempted. Choose a different grounded action.")
                    continue
                attempted.add(key)
                if investigations >= run.config.max_kg_investigations:
                    raise ValueError("KG investigation call budget is exhausted")
                if run.registry and run.session_id and run.session_owner:
                    run.registry.reserve(run.session_id, run.session_owner, "tool_invocations", 1)
                input_ref = run.store.write_dynamic("agent", f"investigation/action-{index + 1:02d}-input.json",
                                                    action.model_dump(mode="json"))
                started_at, tick = utc_now(), perf_counter()
                observation = inspect_connected(run.repository, action.port_id, action.direction, allowed_ports)
                scope = {"port_id": action.port_id, "direction": action.direction}
            else:
                raise ValueError("Planner action does not name an allowlisted investigation tool")
            observation = {"observation_id": f"obs-{len(observations) + 1:04d}",
                           "action_id": action_record["action_id"], "tool_name": action.tool_name,
                           "scenario_revision": 1, "backend": run.config.backend,
                           "dataset_identity": (run.store.dataset_identity.model_dump(mode="json")
                                                if run.store.dataset_identity else None),
                           "scope": scope, **observation}
            observations.append(observation)
            investigations += 1
            if action.tool_name == "inspect_shipment_route":
                facts = observation.get("facts", {})
                for leg in facts.get("legs", []):
                    allowed_ports.update(port for port in (leg.get("origin_port_id"), leg.get("destination_port_id"))
                                         if isinstance(port, str))
            trace[-1]["observation_id"] = observation["observation_id"]
            output_ref = run.store.write_dynamic("agent", f"investigation/observation-{len(observations):04d}.json",
                                                 observation)
            run.tool_calls.append(ToolCall(
                tool_call_id=f"{run.store.run_id}:kg-{len(observations):03d}", tool=action.tool_name,
                started_at=started_at, ended_at=utc_now(), duration_seconds=perf_counter() - tick,
                status=("SUCCEEDED" if observation.get("status") in {"OK", "EMPTY", "INCOMPLETE"} else "FAILED"),
                input_evidence_id=input_ref.evidence_id,
                output_evidence_id=output_ref.evidence_id,
                error=(None if observation.get("status") in {"OK", "EMPTY", "INCOMPLETE"}
                       else AgentError(code=str(observation.get("status")), stage="investigate_kg",
                                       message="KG investigation returned a typed failure observation.")),
            ))
        else:
            # Recovery still runs as the authoritative next step after bounded investigation.
            trace.append({"action": "BUDGET_EXHAUSTED", "next": "RUN_RECOVERY"})
        run.store.write(Artifact.INVESTIGATION, {"prompt_version": "maritime-kg-investigator-v1",
                         "observations": observations, "decision_trace": trace})
        return {"investigation_observations": observations, "investigation_trace": trace,
                "investigation_status": "READY_FOR_RECOVERY"}
    except Exception as exc:
        if isinstance(exc, PlannerInvocationError):
            failure = {"action": "PLANNER_CALL_FAILED", "telemetry": exc.telemetry}
            trace.append(failure)
            run.store.write_dynamic("agent", f"investigation/planner-failure-{len(trace):02d}.json", failure)
        return {"investigation_observations": observations, "investigation_trace": trace,
                "investigation_status": "BLOCKED",
                "errors": [run.error("investigate_kg", "KG_INVESTIGATION_BLOCKED",
                                      run.store.redact_text(str(exc)) or "KG investigation stopped safely before recovery.", exc)]}


def _respond(state: AgentState, run: _Run, stage: str, status: Status) -> AgentState:
    result = run.enter(stage)
    membership = state["affected_shipment_ids"]
    recovery = state.get("recovery", [])
    errors = state["errors"].copy()
    if run.repository is not None:
        try:
            run.repository.close()
        except Exception as exc:
            errors.append(run.error(stage, "REPOSITORY_CLOSE_FAILURE", "Repository cleanup failed.", exc))
            status = "FAILED"
        finally:
            run.repository = None
    questions = ([item.question for item in state.get("pending_questions", [])]
                 if status == "CLARIFICATION_REQUIRED" and state.get("pending_questions")
                 else [item.question for item in state["unresolved_fields"]])
    summary = "More information is required before impact analysis."
    interpretation = state.get("interpretation")
    unsupported = unexplained_conditions(
        interpretation,
        [condition for event in interpretation.events for condition in event.unsupported_conditions],
    ) if interpretation is not None else []
    if status == "FAILED" and unsupported:
        descriptions = "; ".join(dict.fromkeys(unsupported))
        summary = ("I identified supported disruption events, but cannot evaluate these additional "
                   f"operational conditions: {descriptions}. A reliable recovery recommendation cannot "
                   "account for them, so downstream analysis was stopped.")
    elif status == "FAILED":
        summary = errors[0].message
    elif status == "CLARIFICATION_REQUIRED" and state.get("investigation_status") == "CLARIFICATION_REQUIRED":
        summary = ("Phase 4 evaluated the affected shipments under the current requirements. "
                   "A user decision is needed before any requirement can be changed or recovery can be recomputed.")
    elif status == "COMPLETED":
        summary = "Full-cohort impact analysis found no affected shipments."
        if recovery:
            counts = state["recovery_summary"]["status_counts"]
            summary = "Affected shipments by recovery status: " + ", ".join(
                f"{key} ({value})" for key, value in sorted(counts.items())
            ) + "."
    kg_observations = state.get("investigation_observations", []) if run.config.execution_mode == "kg_grounded" else []
    kg_claims = []
    kg_summaries = []
    for offset, observation in enumerate(kg_observations, 1):
        relative_path = f"investigation/observation-{offset:04d}.json"
        reference = next((ref for ref in run.store.refs if ref.relative_path == relative_path), None)
        facts = observation.get("facts", {})
        if observation.get("tool_name") == "inspect_shipment_route" and isinstance(facts, dict):
            legs = facts.get("legs", [])
            services = [row.get("service_id") for row in legs if row.get("service_id")]
            kg_summaries.append(
                f"KG route inspection found {len(legs)} existing legs for {facts.get('shipment_id')}; "
                f"services: {', '.join(services[:6]) or 'none returned'}. This describes graph relationships, not a validated alternative."
            )
            summary_facts = {"shipment_id": facts.get("shipment_id"), "leg_count": len(legs),
                             "service_ids": services[:16], "status": observation.get("status"),
                             "completeness": observation.get("completeness")}
        elif observation.get("tool_name") == "inspect_connected_services":
            services = facts if isinstance(facts, list) else []
            ids = [row.get("service_id") for row in services if row.get("service_id")]
            kg_summaries.append(
                f"KG connection inspection at {observation.get('scope', {}).get('port_id')} "
                f"returned {len(services)} modeled service connection(s) ({', '.join(ids[:6]) or 'none'}); "
                "real-world schedules and residual capacity are not represented."
            )
            summary_facts = {"scope": observation.get("scope"), "service_count": len(services),
                             "service_ids": ids[:16], "status": observation.get("status"),
                             "completeness": observation.get("completeness"),
                             "missing_fields": observation.get("missing_fields", [])}
        else:
            continue
        if reference is not None:
            kg_claims.append(Claim(evidence_id=reference.evidence_id, evidence_pointer="/",
                                   facts=summary_facts))
    if kg_summaries:
        summary += " " + " ".join(kg_summaries)
    limitations = []
    if unsupported:
        limitations.append("The system cannot evaluate all operational conditions in this notice.")
    if run.interpreter.mode == "MOCK_STRUCTURED_INPUT":
        limitations.append("This development run used pre-supplied structured interpretation.")
    if any(row.decision == "REPORT_SEARCH_INCONCLUSIVE" for row in recovery):
        limitations.append("Search limits leave route availability and objective ordering uncertain.")
    if any(row.decision == "REPORT_SCOPED_NON_RECOVERY" for row in recovery):
        limitations.append("Non-recovery applies to the declared search scope and effective request constraints.")
    if any(row.decision == "UNSCORABLE" for row in recovery):
        limitations.append("Some engine outcomes have no corroborated semantic decision.")
    telemetry = "NOT_APPLICABLE"
    if run.interpreter.mode == "LLM_STRUCTURED_OUTPUT":
        telemetry = "AVAILABLE" if (
            run.model_call.get("status") == "SUCCEEDED" and run.model_call.get("usage_metadata") is not None
        ) else "PARTIAL"
    execution = ExecutionMetadata(
        run_id=state["run_id"], request_id=state["request_id"], status=status,
        interpreter=run.interpreter.identity, interpretation_mode=run.interpreter.mode,
        repository_backend=run.config.backend, dataset_identity=run.store.dataset_identity,
        policy_sha256=run.store.policy_sha256, started_at=run.started_at, ended_at=utc_now(),
        elapsed_seconds=perf_counter() - run.started_tick, nodes=run.nodes, tool_calls=run.tool_calls,
        engine_executions=run.engine_executions,
        model_call=({"status": "SESSION_CALLS", "calls": state.get("model_call_history", [])}
                    if state.get("session_id") else run.model_call),
        llm_telemetry=telemetry,
    )
    run.store.write(Artifact.TRACE, {
        "execution": execution.model_dump(mode="json"), "errors": [error.model_dump() for error in errors],
        "session": ({"session_id": state.get("session_id"), "turn_id": state.get("turn_id"),
                     "action_id": run.session_action_id, "input_fingerprint": state.get("input_fingerprint"),
                     "configuration_identity": run.session_config_identity}
                    if state.get("session_id") else None),
    })
    scenario = state.get("validated_scenario")
    response = AgentResponse(
        status=status, events=list(scenario.events) if scenario else [],
        unresolved_fields=state["unresolved_fields"], clarification_request=questions,
        affected_shipment_ids=membership, impacts=state.get("impacts", []),
        impact_summary=state.get("impact_summary"), recovery=recovery, recovery_summary=state.get("recovery_summary"),
        claims=[*state.get("claims", []), *kg_claims], summary=summary, limitations=limitations,
        execution=execution, errors=errors, evidence_refs=run.store.refs.copy(),
    )
    ref = run.store.write(Artifact.RESPONSE, response.model_dump(mode="json"))
    run.store.finish()
    result.update(execution_status=status, clarification_request=questions,
                  errors=errors, final_response=AgentResponse.model_validate(run.store.read(ref)),
                  session_evidence_refs=[*state.get("session_evidence_refs", []), *run.store.refs])
    return result


def _request_clarification(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    if not run.session_id:
        return _respond(state, run, "request_clarification", "CLARIFICATION_REQUIRED")
    continuation = interrupt({
        "kind": "REPLY_OR_REPLACE_REQUEST",
        "session_id": run.session_id,
        "questions": [item.model_dump(mode="json") for item in state.get("pending_questions", [])],
    })
    result = run.enter("request_clarification")
    if result.get("errors"):
        return result
    next_turn_id = str(uuid4())
    if not isinstance(continuation, dict):
        return {"errors": [AgentError(code="INVALID_CONTINUATION", stage="request_clarification",
                                      message="Continuation must be a typed reply or complete request.")]}
    if continuation.get("mode") == "REPLY":
        reply = continuation.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            return {"errors": [AgentError(code="INVALID_CONTINUATION", stage="request_clarification",
                                          message="A nonempty clarification reply is required.")]}
        fingerprint = hashlib.sha256(json.dumps({"mode": "REPLY", "reply": reply}, sort_keys=True).encode()).hexdigest()
        return {
            "turn_id": next_turn_id, "input_fingerprint": fingerprint, "pending_reply": reply,
            "continuation_mode": "REPLY", "current_stage": "interpret_followup",
            "user_turns": [*state.get("user_turns", []), {
                "turn_id": next_turn_id, "reply": reply, "created_at": utc_now(),
            }],
        }
    if continuation.get("mode") != "REPLACE_REQUEST":
        return {"errors": [AgentError(code="INVALID_CONTINUATION", stage="request_clarification",
                                      message="Unsupported continuation mode.")]}
    try:
        request = AgentRequest.model_validate(continuation.get("request"),
                                              context={"max_request_bytes": run.config.max_request_bytes})
    except Exception:
        return {"errors": [AgentError(code="INVALID_CONTINUATION", stage="request_clarification",
                                      message="A complete corrected request is required.")]}
    run.store.write(Artifact.REQUEST, request.payload())
    fingerprint = hashlib.sha256(json.dumps(request.payload(), sort_keys=True).encode()).hexdigest()
    return {
        "run_id": run.store.run_id, "request_id": str(uuid4()), "turn_id": next_turn_id,
        "input_fingerprint": fingerprint, "notice": request.notice, "initial_notice": request.notice,
        "preferences": request.preferences, "explicit_preference_fields": sorted(request.explicit_preference_fields),
        "continuation_mode": "REPLACE_REQUEST", "current_stage": "resume_interpretation", "errors": [], "unresolved_fields": [],
        "affected_shipment_ids": None, "event_ids": [], "session_preference_overrides": {},
        "declined_constraint_revisions": [],
        "field_provenance": state.get("field_provenance", []), "pending_questions": [],
        "user_turns": [*state.get("user_turns", []), {
            "turn_id": next_turn_id, "request": request.payload(), "created_at": utc_now(),
        }],
    }


def _save_clarification(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    if not runtime.context.session_id:
        return {}
    questions = _build_pending_questions(state)
    question_text = [question.question for question in questions]
    response_state = {**state, "pending_questions": questions, "clarification_request": question_text}
    result = _respond(response_state, runtime.context, "save_clarification", "CLARIFICATION_REQUIRED")
    result.update(pending_questions=questions, clarification_request=question_text)
    return result


def _build_pending_questions(state: AgentState) -> list[PendingQuestion]:
    session_id = state.get("session_id")
    event_ids = state.get("event_ids", [])
    questions = []
    for unresolved in state.get("unresolved_fields", []):
        index = unresolved.event_index
        event_id = event_ids[index] if index is not None and index < len(event_ids) else None
        code = unresolved.code or unresolved.kind
        material = f"{event_id or 'session'}:{unresolved.field}:{code}"
        question_id = str(uuid5(UUID(session_id), material)) if session_id else hashlib.sha256(material.encode()).hexdigest()[:24]
        question = unresolved.question
        if unresolved.field == "event_confirmation":
            question = "Did an active maritime disruption occur? Describe what happened, or say there was no disruption."
        if unresolved.candidates:
            labels = []
            for candidate in unresolved.candidates[:5]:
                identity = candidate.get("port_id") or candidate.get("service_id") or candidate.get("candidate_id")
                name = candidate.get("name") or identity
                geography = ", ".join(str(candidate[key]) for key in ("country", "region") if candidate.get(key))
                labels.append(f"{name} ({identity})" + (f", {geography}" if geography else ""))
            question = f"{question} Candidates: " + "; ".join(labels) + ". Reply with a name or ID to confirm."
        questions.append(PendingQuestion(
            question_id=question_id, field=unresolved.field, event_id=event_id, event_index=index,
            kind=unresolved.kind, question=question, candidates=unresolved.candidates,
        ))
    return questions


def _fast_followup(state: AgentState, reply: str) -> FollowUpInterpretation | None:
    normalized = " ".join(reply.casefold().strip().strip(" .,!?:;").split())
    if normalized in {"cancel", "cancel session", "stop", "stop this session", "end session"}:
        return FollowUpInterpretation(intent="CANCEL_SESSION")
    revision = state.get("pending_constraint_revision")
    if revision:
        if normalized in {"yes", "yes, confirm", "confirm", "i confirm", "apply it", "approve"}:
            return FollowUpInterpretation(intent="UPDATE_PREFERENCE", preference_updates=[{
                "field": revision["field"], "value": revision["proposed_value"],
            }])
        if normalized in {"no", "no, keep the original", "keep the original", "keep the current limit", "do not change it"}:
            return FollowUpInterpretation(intent="IRRELEVANT")
    questions: list[PendingQuestion] = state.get("pending_questions", [])
    if any(question.field == "event_confirmation" for question in questions) and normalized in {
            "no", "no disruption", "there was no disruption", "it did not happen", "it didn't happen",
            "no active disruption", "there was no active disruption", "no disruption occurred",
            "not an active disruption", "none"}:
        return FollowUpInterpretation(intent="NO_AFFIRMATIVE_DISRUPTION")
    exact_id = reply.strip().strip(" .,!?:;").upper()
    entity_questions = [question for question in questions if question.event_id and not question.candidates
                        and question.field in {"target_port_id", "target_service_id"}]
    if len(entity_questions) == 1:
        question = entity_questions[0]
        is_port_code = bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}", exact_id))
        is_service_code = bool(re.fullmatch(r"SVC-[A-Z0-9-]{5,}", exact_id))
        if ((question.field == "target_port_id" and is_port_code)
                or (question.field == "target_service_id" and is_service_code)):
            field_name = "target_port_text" if question.field == "target_port_id" else "target_service_text"
            return FollowUpInterpretation(intent="ANSWER_CLARIFICATION", updates=[{
                "event_id": question.event_id, "field": field_name, "value": exact_id,
            }])
    candidate_questions = [question for question in questions if question.event_id and question.candidates]
    if len(candidate_questions) != 1:
        return None
    question = candidate_questions[0]
    candidates = question.candidates
    selected = _candidate_selected_by_reply(candidates, reply)
    positions = {"first": 0, "1st": 0, "1": 0, "second": 1, "2nd": 1, "2": 1,
                 "third": 2, "3rd": 2, "3": 2, "fourth": 3, "4th": 3, "4": 3, "last": len(candidates) - 1}
    positions.update({f"{phrase} {noun}": index
                      for index, ordinal in enumerate(("first", "second", "third", "fourth"))
                      for phrase in (ordinal, f"the {ordinal}")
                      for noun in ("port", "service", "candidate")})
    if selected is None and normalized in positions and _candidate_list_is_unambiguous(candidates):
        index = positions[normalized]
        if 0 <= index < len(candidates):
            candidate = candidates[index]
            selected = candidate.get("port_id") or candidate.get("service_id") or candidate.get("candidate_id")
    if selected is None and normalized in {"yes", "yes that one", "correct", "confirm"} and len(candidates) == 1:
        candidate = candidates[0]
        selected = candidate.get("port_id") or candidate.get("service_id") or candidate.get("candidate_id")
    if selected:
        return FollowUpInterpretation(intent="CONFIRM_CANDIDATE", candidate_confirmations=[
            {"event_id": question.event_id, "candidate_id": selected},
        ])
    return None


def _candidate_identity(candidate: dict) -> str | None:
    value = candidate.get("port_id") or candidate.get("service_id") or candidate.get("candidate_id")
    return str(value) if value else None


def _candidate_list_is_unambiguous(candidates: list[dict]) -> bool:
    identities = [_candidate_identity(candidate) for candidate in candidates]
    return bool(identities) and all(identities) and len(set(identities)) == len(identities)


def _candidate_selected_by_reply(candidates: list[dict], reply: str) -> str | None:
    """Return an identity only when the reply uniquely names a displayed candidate."""
    normalized = " ".join(reply.casefold().strip().strip(" .,!?:;").split())
    positions = {"first": 0, "1st": 0, "1": 0, "second": 1, "2nd": 1, "2": 1,
                 "third": 2, "3rd": 2, "3": 2, "fourth": 3, "4th": 3, "4": 3,
                 "last": len(candidates) - 1}
    positions.update({form: index
                      for index, ordinal in enumerate(("first", "second", "third", "fourth"))
                      for noun in ("port", "service", "candidate")
                      for form in (f"{ordinal} {noun}", f"the {ordinal} {noun}")
                      })
    if normalized in positions and _candidate_list_is_unambiguous(candidates):
        index = positions[normalized]
        return _candidate_identity(candidates[index]) if 0 <= index < len(candidates) else None
    matches: list[str] = []
    for candidate in candidates:
        candidate_id = _candidate_identity(candidate)
        if not candidate_id:
            continue
        name = " ".join(str(candidate.get("name") or "").casefold().split())
        geography = [" ".join(str(candidate.get(key) or "").casefold().split())
                     for key in ("country", "region") if candidate.get(key)]
        if normalized == candidate_id.casefold() or normalized == name or normalized == f"{name} ({candidate_id.casefold()})":
            matches.append(candidate_id)
            continue
        # A name plus displayed geography is a valid disambiguator. A location
        # explicitly supplied with a name must agree with this candidate.
        if name and name in normalized:
            other_named = [item for item in candidates if item is not candidate and
                           " ".join(str(item.get("name") or "").casefold().split()) == name]
            if not other_named:
                # If a country/region was mentioned, it must match the candidate.
                mentioned = [place for item in candidates for place in
                             (item.get("country"), item.get("region"))
                             if place and " ".join(str(place).casefold().split()) in normalized]
                if not mentioned or all(place in geography for place in mentioned):
                    matches.append(candidate_id)
            elif geography and any(place in normalized for place in geography):
                matches.append(candidate_id)
    return matches[0] if len(set(matches)) == 1 else None


def _explicit_event_confirmation(reply: str) -> bool:
    text = " ".join(reply.casefold().split())
    if re.search(r"\b(?:no|not|never|didn't|did not|isn't|is not)\b.{0,30}\b(?:confirmed|active|occurred|happened)\b", text):
        return False
    return bool(re.search(r"\b(?:confirmed|is active|are active|was active|did occur|has occurred|is happening|are happening)\b", text))


def _declines_user_decision(reply: str) -> bool:
    normalized = " ".join(reply.casefold().strip().strip(" .,!?:;").split())
    normalized = re.sub(r"^no[, ]+", "no ", normalized)
    return normalized in {"no", "no thanks", "no keep the current limit", "keep the current limit",
                          "keep the existing limit", "keep the original", "do not change it",
                          "don't change it", "leave the limit unchanged"}


def _explicit_canonical_entity_update(state: AgentState, reply: str) -> dict | None:
    """Bind a user-written canonical ID through downstream KG validation when no candidates were shown."""
    questions = [question for question in state.get("pending_questions", [])
                 if question.event_id and not question.candidates
                 and question.field in {"target_port_id", "target_service_id"}]
    if len(questions) != 1:
        return None
    question = questions[0]
    pattern = r"\b[A-Z]{2}[A-Z0-9]{3}\b" if question.field == "target_port_id" else r"\bSVC-[A-Z0-9-]{5,}\b"
    matches = {match.group(0) for match in re.finditer(pattern, reply)}
    if len(matches) != 1:
        return None
    return {"event_id": question.event_id,
            "field": "target_port_text" if question.field == "target_port_id" else "target_service_text",
            "value": next(iter(matches))}


def _followup_context(state: AgentState, reply: str, max_bytes: int) -> dict:
    interpretation: NoticeInterpretation = state["interpretation"]
    event_ids = state.get("event_ids", [])
    context = {
        "original_notice": state.get("initial_notice", state.get("notice", "")),
        "prior_turns": state.get("user_turns", [])[-5:-1],
        "accumulated_events": [
            {"event_id": event_ids[index] if index < len(event_ids) else None,
             "fields": event.model_dump(mode="json", exclude_none=True)}
            for index, event in enumerate(interpretation.events)
        ],
        "effective_preferences": state["preferences"].as_dict(),
        "pending_questions": [question.model_dump(mode="json") for question in state.get("pending_questions", [])],
        "latest_reply": reply,
    }
    encoded = json.dumps(context, ensure_ascii=False, sort_keys=True, allow_nan=False)
    if len(encoded.encode("utf-8")) > max_bytes:
        # Keep recent context and never discard active restrictions or pending fields.
        context["prior_turns"] = context["prior_turns"][-2:]
        encoded = json.dumps(context, ensure_ascii=False, sort_keys=True, allow_nan=False)
    if len(encoded.encode("utf-8")) > max_bytes:
        raise ValueError("Relevant clarification context exceeds the configured byte limit.")
    return context


def _related_event_fields(field_name: str) -> set[str]:
    aliases = {
        "target_port_text": {"target_port_text", "target_port_id"},
        "target_port_id": {"target_port_text", "target_port_id"},
        "target_service_text": {"target_service_text", "target_service_id"},
        "target_service_id": {"target_service_text", "target_service_id"},
        "start_time_text": {"start_time_text", "start_time", "end_time", "end_time_text", "time_interval", "event_duration"},
        "start_time": {"start_time_text", "start_time", "end_time", "end_time_text", "time_interval", "event_duration"},
        "end_time_text": {"end_time_text", "end_time"},
        "end_time": {"end_time_text", "end_time"},
        "time_interval": {"time_interval", "start_time", "end_time", "start_time_text", "end_time_text"},
        "event_duration": {"event_duration", "time_interval", "start_time", "end_time", "start_time_text", "end_time_text"},
        "affected_operations": {"affected_operations", "operation_scope_status"},
        "operation_scope_status": {"affected_operations", "operation_scope_status"},
        "duration_value": {"duration", "duration_value", "duration_unit", "duration_components", "duration_hours"},
        "duration_unit": {"duration", "duration_value", "duration_unit", "duration_components", "duration_hours"},
        "duration_components": {"duration", "duration_value", "duration_unit", "duration_components", "duration_hours"},
        "delay_value": {"delay_hours", "delay_value", "delay_unit", "delay_components"},
        "delay_unit": {"delay_hours", "delay_value", "delay_unit", "delay_components"},
        "delay_components": {"delay_hours", "delay_value", "delay_unit", "delay_components"},
    }
    return aliases.get(field_name, {field_name})


def _relaxes_mandatory_constraint(field_name: str, previous, proposed) -> bool:
    if field_name == "max_additional_cost_usd":
        return previous is not None and (proposed is None or Decimal(str(proposed)) > Decimal(str(previous)))
    if field_name == "max_transfers":
        return previous is not None and (proposed is None or int(proposed) > int(previous))
    if field_name == "latest_arrival":
        return previous is not None and (proposed is None or parse_time(proposed) > parse_time(previous))
    return False


def _normalize_followup_event_row(row: dict) -> dict:
    """Normalize an explicitly zoned ISO or written timestamp; leave uncertainty unresolved."""
    for text_field, instant_field in (("start_time_text", "start_time"), ("end_time_text", "end_time")):
        value = row.get(text_field)
        if not isinstance(value, str) or not value.strip():
            continue
        value = re.sub(r"\bat\s+midnight\b", "at 00:00", value, flags=re.IGNORECASE)
        value = re.sub(r"\bat\s+noon\b", "at 12:00", value, flags=re.IGNORECASE)
        try:
            row[instant_field] = iso(parse_time(value))
        except (ScenarioError, ValueError, OverflowError):
            written = re.fullmatch(
                r"(?P<month>[A-Za-z]+)\s+(?P<day>\d{1,2}),?\s+(?P<year>\d{4})"
                r"\s+(?:at\s+)?(?P<hour>\d{1,2}):(?P<minute>\d{2})"
                r"(?::(?P<second>\d{2}))?\s*(?P<zone>UTC|GMT|Z|[+-]\d{2}:?\d{2})",
                value.strip(), re.IGNORECASE,
            )
            if not written:
                continue
            try:
                try:
                    parsed = datetime.strptime(
                        f"{written['month']} {written['day']} {written['year']}", "%B %d %Y",
                    )
                except ValueError:
                    parsed = datetime.strptime(
                        f"{written['month']} {written['day']} {written['year']}", "%b %d %Y",
                    )
                parsed = parsed.replace(
                    hour=int(written["hour"]), minute=int(written["minute"]),
                    second=int(written["second"] or 0),
                )
                zone = written["zone"].upper()
                if zone in {"UTC", "GMT", "Z"}:
                    tz = timezone.utc
                else:
                    sign = 1 if zone[0] == "+" else -1
                    digits = zone[1:].replace(":", "")
                    tz = timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))
                row[instant_field] = iso(parsed.replace(tzinfo=tz))
            except (ValueError, OverflowError):
                # A missing zone or malformed timestamp cannot become executable.
                continue
    return row


def _interpret_followup(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("interpret_followup")
    if result.get("errors"):
        return result
    reply = state.get("pending_reply", "")
    try:
        context = _followup_context(state, reply, run.config.max_followup_context_bytes)
        with run.tool_call("interpret_followup", Artifact.FOLLOWUP_INPUT, context,
                           "FOLLOWUP_INTERPRETER_FAILURE", "Clarification reply could not be interpreted safely.") as call:
            proposed = _fast_followup(state, reply)
            telemetry = {"status": "NOT_REQUIRED", "attempts": [], "attempt_count": 0} if proposed else None
            if proposed is None:
                try:
                    if run.followup_interpreter is None:
                        raise SessionError("FOLLOWUP_INTERPRETER_UNAVAILABLE", "Natural-language follow-up interpretation is not configured.")
                    attempt_limit = getattr(run.followup_interpreter, "max_attempts", None)
                    if attempt_limit is None:
                        attempt_limit = getattr(getattr(run.followup_interpreter, "config", None), "max_attempts", 1)
                    if attempt_limit:
                        run.registry.reserve(run.session_id, run.session_owner, "model_attempts", attempt_limit)
                    proposed, telemetry = run.followup_interpreter.interpret_followup(context)
                    proposed = (proposed if isinstance(proposed, FollowUpInterpretation)
                                else FollowUpInterpretation.model_validate(proposed))
                except Exception as exc:
                    failed_telemetry = getattr(exc, "telemetry", None)
                    if failed_telemetry is not None:
                        run.model_call = failed_telemetry
                        result["model_call_history"] = [*state.get("model_call_history", []), {
                            "turn_id": state.get("turn_id"), "kind": "FOLLOWUP_REPLY", **failed_telemetry,
                        }]
                        call.output(Artifact.FOLLOWUP_OUTPUT, {
                            "schema_version": "1.0", "interpretation": None,
                            "telemetry": failed_telemetry, "error_type": type(exc).__name__,
                        })
                    raise
            explicit_entity_update = _explicit_canonical_entity_update(state, reply)
            if explicit_entity_update and not any(
                    item.event_id == explicit_entity_update["event_id"] and item.field == explicit_entity_update["field"]
                    for item in proposed.updates):
                proposed = FollowUpInterpretation.model_validate({
                    **proposed.model_dump(mode="json"),
                    "updates": [*proposed.model_dump(mode="json")["updates"], explicit_entity_update],
                })
            run.model_call = telemetry or {"status": "NOT_APPLICABLE", "attempts": []}
            call.output(Artifact.FOLLOWUP_OUTPUT, {
                "schema_version": "1.0", "interpretation": proposed.model_dump(mode="json"),
                "telemetry": run.model_call,
            })
        result["followup_interpretation"] = proposed
        result["model_call_history"] = [*state.get("model_call_history", []), {
            "turn_id": state.get("turn_id"), "kind": "FOLLOWUP_REPLY", **run.model_call,
        }]
    except SessionError as exc:
        result["errors"] = [AgentError(code=exc.code, stage="interpret_followup", message=str(exc))]
    except _StageFailure as exc:
        result["errors"] = [exc.error]
    except Exception as exc:
        result["errors"] = [run.error("interpret_followup", "FOLLOWUP_INTERPRETER_FAILURE",
                                      "Clarification reply could not be interpreted safely.", exc)]
    return result


def _apply_followup_updates(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("apply_followup_updates")
    if state.get("errors") or result.get("errors"):
        return result if result.get("errors") else {}
    proposed: FollowUpInterpretation = state["followup_interpretation"]
    if proposed.intent == "CANCEL_SESSION":
        return {"errors": [AgentError(code="USER_CANCELLED", stage="apply_followup_updates",
                                       message="The user stopped this recovery session.")]}
    if proposed.intent == "NO_AFFIRMATIVE_DISRUPTION":
        return {"errors": [AgentError(code="NO_AFFIRMATIVE_DISRUPTION", stage="apply_followup_updates",
                                       message="No active disruption was confirmed; downstream analysis was not run.")]}
    if proposed.intent == "UNSUPPORTED" or proposed.unsupported_conditions:
        return {"errors": [AgentError(code="UNSUPPORTED_FOLLOWUP_CONDITION", stage="apply_followup_updates",
                                       message="The reply adds an operational condition this system cannot represent.")]}
    interpretation: NoticeInterpretation = state["interpretation"]
    event_ids = state.get("event_ids", [])
    pending: list[PendingQuestion] = state.get("pending_questions", [])
    events = list(interpretation.events)
    event_ids = list(event_ids)
    preferences = state["preferences"]
    provenance: list[FieldProvenance] = list(state.get("field_provenance", []))
    reply = state.get("pending_reply", "")
    event_changed = False
    preference_changed = False
    override_map = dict(state.get("session_preference_overrides", {}))
    pending_fields = {(question.event_id, question.field) for question in pending}
    touched: set[tuple[str | None, str]] = set()
    pending_revision = state.get("pending_constraint_revision")
    decision_fields = {item.field for item in state.get("unresolved_fields", [])
                       if item.code == "USER_DECISION" and item.field.startswith("preferences.")}
    if decision_fields and _declines_user_decision(reply):
        cleared = NoticeInterpretation.model_validate({
            **interpretation.model_dump(mode="json"),
            "unresolved_fields": [item.model_dump(mode="json") for item in interpretation.unresolved_fields
                                  if item.field not in decision_fields],
            "missing_information": [item.model_dump(mode="json") for item in interpretation.missing_information
                                    if item.field not in decision_fields],
            "ambiguous_information": [item.model_dump(mode="json") for item in interpretation.ambiguous_information
                                      if item.field not in decision_fields],
        })
        return {"interpretation": cleared, "pending_constraint_revision": None,
                "unresolved_fields": [], "clarification_request": [], "pending_questions": [],
                "investigation_observations": [], "investigation_trace": [],
                "declined_constraint_revisions": sorted(set(state.get("declined_constraint_revisions", [])) |
                                                          {field.removeprefix("preferences.")
                                                           for field in decision_fields}),
                "current_stage": "revalidate_accumulated_request", "followup_progress": True}
    if pending_revision and proposed.intent == "IRRELEVANT":
        negative_reply = " ".join(reply.casefold().strip().strip(" .,!?:;").split())
        if negative_reply in {"no", "no, keep the original", "keep the original", "keep the current limit", "do not change it"}:
            field_path = f"preferences.{pending_revision['field']}"
            unresolved = [item for item in interpretation.unresolved_fields if item.field != field_path]
            cleared = NoticeInterpretation.model_validate({
                **interpretation.model_dump(mode="json"),
                "unresolved_fields": [item.model_dump(mode="json") for item in unresolved],
                "missing_information": [item.model_dump(mode="json") for item in interpretation.missing_information if item.field != field_path],
                "ambiguous_information": [item.model_dump(mode="json") for item in interpretation.ambiguous_information if item.field != field_path],
            })
            return {"interpretation": cleared, "pending_constraint_revision": None,
                    "unresolved_fields": [], "clarification_request": [], "pending_questions": [],
                    "investigation_observations": [], "investigation_trace": [],
                    "current_stage": "revalidate_accumulated_request", "followup_progress": True}
    for update in proposed.preference_updates:
        field_name = update.field
        current = preferences.as_dict()[field_name]
        if _relaxes_mandatory_constraint(field_name, current, update.value):
            if pending_revision and pending_revision.get("field") == field_name:
                continue
            proposed_preferences = preferences.as_dict()
            proposed_preferences[field_name] = update.value
            proposed_value = RecoveryPreferences.from_mapping(proposed_preferences).as_dict()[field_name]
            field_path = f"preferences.{field_name}"
            unresolved = UnresolvedField(field=field_path,
                question=f"This would relax the existing {field_name} limit from {current} to {proposed_value}. Confirm explicitly to apply this change, or reply no to keep the current limit.",
                kind="AMBIGUOUS", code="MANDATORY_CONSTRAINT_REVISION_CONFIRMATION")
            updated_interpretation = NoticeInterpretation.model_validate({
                **interpretation.model_dump(mode="json"),
                "unresolved_fields": [item.model_dump(mode="json") for item in interpretation.unresolved_fields if item.field != field_path] + [unresolved.model_dump(mode="json")],
                "ambiguous_information": [item.model_dump(mode="json") for item in interpretation.ambiguous_information if item.field != field_path] + [unresolved.model_dump(mode="json")],
            })
            return {"interpretation": updated_interpretation,
                    "pending_constraint_revision": {"field": field_name, "previous_value": current,
                                                     "proposed_value": proposed_value},
                    "current_stage": "revalidate_accumulated_request"}
    try:
        for new_event in proposed.new_events:
            question = next((item for item in pending if item.question_id == new_event.question_id
                             and item.field in {"event_confirmation", "events"}), None)
            if question is None:
                raise ValueError("A new event must answer a pending affirmative-event question.")
            if len(events) >= 10:
                raise ValueError("A clarification reply cannot add more than ten events to a session.")
            event_id = str(uuid5(UUID(state["session_id"]),
                                 f'{state["turn_id"]}:affirmed-event:{new_event.question_id}'))
            fields = new_event.model_dump(mode="json", exclude_unset=True, exclude={"question_id"})
            events.append(PartialEvent.model_validate(_normalize_followup_event_row(fields)))
            event_ids.append(event_id)
            event_changed = True
            for field_name, value in fields.items():
                provenance.append(FieldProvenance(event_id=event_id, field=field_name,
                    turn_id=state["turn_id"], reply=reply, new_value=value,
                    intent=proposed.intent))
                touched.add((event_id, field_name))
        for update in proposed.updates:
            if update.event_id not in event_ids:
                raise ValueError("Proposed update references an unknown event.")
            index = event_ids.index(update.event_id)
            related_fields = _related_event_fields(update.field)
            if not any((update.event_id, field) in pending_fields for field in related_fields) and proposed.intent != "CORRECT_FACT":
                raise ValueError("A non-pending event fact requires an explicit correction intent.")
            if update.value is None:
                raise ValueError("A clarification cannot erase an established value; use complete request replacement.")
            previous = getattr(events[index], update.field)
            row = events[index].model_dump(mode="json")
            row[update.field] = update.value
            events[index] = type(events[index]).model_validate(_normalize_followup_event_row(row))
            touched.add((update.event_id, update.field))
            if previous != update.value:
                event_changed = True
                provenance.append(FieldProvenance(
                    event_id=update.event_id, field=update.field, turn_id=state["turn_id"], reply=reply,
                    previous_value=previous, new_value=update.value, intent=proposed.intent,
                ))
        for confirmation in proposed.candidate_confirmations:
            if confirmation.event_id not in event_ids:
                raise ValueError("Candidate confirmation references an unknown event.")
            index = event_ids.index(confirmation.event_id)
            question = next((item for item in pending if item.event_id == confirmation.event_id and item.candidates), None)
            candidate = next((item for item in (question.candidates if question else [])
                              if confirmation.candidate_id in {item.get("port_id"), item.get("service_id"), item.get("candidate_id")}), None)
            if candidate is None:
                raise ValueError("Candidate confirmation is outside the presented KG-backed candidate list.")
            if _candidate_selected_by_reply(question.candidates, reply) != confirmation.candidate_id:
                raise ValueError("Candidate confirmation is ambiguous or is not supported by the user's reply.")
            if events[index].type == "PORT_CLOSURE":
                field_name, mention_field = "target_port_id", "target_port_text"
            else:
                field_name, mention_field = "target_service_id", "target_service_text"
            previous = getattr(events[index], field_name)
            row = events[index].model_dump(mode="json")
            row[field_name], row[mention_field] = confirmation.candidate_id, None
            events[index] = type(events[index]).model_validate(row)
            touched.add((confirmation.event_id, field_name))
            if previous != confirmation.candidate_id:
                event_changed = True
                provenance.append(FieldProvenance(event_id=confirmation.event_id, field=field_name,
                    turn_id=state["turn_id"], reply=reply, previous_value=previous,
                    new_value=confirmation.candidate_id, intent="CONFIRM_CANDIDATE"))
        for update in proposed.preference_updates:
            field_name = update.field
            pending_preference = any(q.field in {field_name, f"preferences.{field_name}"} for q in pending)
            if not pending_preference and proposed.intent not in {"UPDATE_PREFERENCE", "CORRECT_FACT"}:
                raise ValueError("A preference change must answer a pending question or be an explicit revision.")
            previous = preferences.as_dict()[field_name]
            merged = preferences.as_dict()
            merged[field_name] = update.value
            preferences = RecoveryPreferences.from_mapping(merged)
            normalized = preferences.as_dict()[field_name]
            if _relaxes_mandatory_constraint(field_name, previous, normalized):
                if not pending_revision or pending_revision.get("field") != field_name or str(pending_revision.get("proposed_value")) != str(normalized):
                    raise ValueError("A mandatory constraint change lacks explicit user confirmation.")
            if previous != normalized:
                preference_changed = True
                override_map[field_name] = normalized
                provenance.append(FieldProvenance(event_id=None, field=f"preferences.{field_name}",
                    turn_id=state["turn_id"], reply=reply, previous_value=previous,
                    new_value=normalized, intent=proposed.intent,
                    authorization="USER_EXPLICIT_CONFIRMATION" if pending_revision else "USER_REPLY"))
            touched.add((None, f"preferences.{field_name}"))
        if proposed.intent == "CONFIRM_CANDIDATE" and not proposed.candidate_confirmations:
            raise ValueError("Candidate confirmation did not select a presented candidate.")
        pref_values = dict(interpretation.extracted_preferences)
        objectives = list(interpretation.requested_objectives)
        for update in proposed.preference_updates:
            pref_values[update.field] = preferences.as_dict()[update.field]
            if update.field == "objective":
                objectives = []
        event_index_by_id = {event_id: index for index, event_id in enumerate(event_ids)}
        fields_by_index: dict[int, set[str]] = defaultdict(set)
        for event_id, field_name in touched:
            if event_id in event_index_by_id:
                fields_by_index[event_index_by_id[event_id]].update(_related_event_fields(field_name))
        cleaned_events = []
        for index, event in enumerate(events):
            changed_fields = fields_by_index.get(index, set())
            row = event.model_dump(mode="json")
            row["unresolved_fields"] = [field for field in event.unresolved_fields if field not in changed_fields]
            cleaned_events.append(PartialEvent.model_validate(row))
        events = cleaned_events
        answered_question_fields = {
            (event_id, related)
            for event_id, field_name in touched
            for related in _related_event_fields(field_name)
        }
        if proposed.new_events:
            answered_question_fields |= {(None, "event_confirmation"), (None, "events")}
        if _explicit_event_confirmation(reply):
            for question in pending:
                if question.field == "event_confirmation":
                    answered_question_fields.add((question.event_id, "event_confirmation"))
            for index, fields in fields_by_index.items():
                fields.add("event_confirmation")

        def keep_unresolved(item: UnresolvedField) -> bool:
            if item.field.startswith("preferences."):
                return (None, item.field) not in touched
            if item.event_index is not None and item.event_index < len(event_ids):
                event_id = event_ids[item.event_index]
            elif item.event_index is None and len(event_ids) == 1:
                event_id = event_ids[0]
            else:
                event_id = None
            return (event_id, item.field) not in answered_question_fields

        next_interpretation = NoticeInterpretation.model_validate({
            **interpretation.model_dump(mode="json"), "events": events,
            "extracted_preferences": pref_values, "requested_objectives": objectives,
            "unresolved_fields": [item.model_dump(mode="json") for item in interpretation.unresolved_fields if keep_unresolved(item)],
            "missing_information": [item.model_dump(mode="json") for item in interpretation.missing_information if keep_unresolved(item)],
            "ambiguous_information": [item.model_dump(mode="json") for item in interpretation.ambiguous_information if keep_unresolved(item)],
            "unsupported_conditions": interpretation.unsupported_conditions + proposed.unsupported_conditions,
        })
    except Exception as exc:
        return {"errors": [run.error("apply_followup_updates", "INVALID_FOLLOWUP_UPDATE",
                                      "The clarification reply contained an invalid or unsupported update.", exc)]}
    before = {"events": [event.model_dump(mode="json") for event in interpretation.events],
              "preferences": state["preferences"].as_dict()}
    after = {"events": [event.model_dump(mode="json") for event in next_interpretation.events],
             "preferences": preferences.as_dict()}
    progressed = before != after
    no_progress_count = run.registry.record_progress(
        state["session_id"], run.session_owner, progressed, run.config.max_consecutive_no_progress,
    )
    if not progressed and no_progress_count >= run.config.max_consecutive_no_progress:
        return {"errors": [AgentError(code="NO_PROGRESS_LIMIT", stage="apply_followup_updates",
                                       message="Clarification stopped after repeated replies that did not change a validated fact.")]}
    result.update({
        "interpretation": next_interpretation, "event_ids": event_ids, "preferences": preferences,
        "session_preference_overrides": override_map, "field_provenance": provenance,
        "pending_constraint_revision": None,
        "unresolved_fields": [], "clarification_request": [], "pending_questions": [],
        "investigation_observations": [], "investigation_trace": [],
        "followup_progress": progressed, "errors": [], "affected_shipment_ids": None,
        "current_stage": "revalidate_accumulated_request",
    })
    return result


def _finalize_response(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "finalize_response", "COMPLETED")


def _handle_failure(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "handle_failure", "FAILED")


def _after_validation(state: AgentState) -> Literal["handle_failure", "save_clarification", "analyze_impact"]:
    if state["errors"]:
        return "handle_failure"
    return "save_clarification" if state["unresolved_fields"] else "analyze_impact"


def _after_clarification(state: AgentState) -> Literal["handle_failure", "interpret_followup", "interpret_notice", "__end__"]:
    # Non-session callers retain the original terminal clarification response.
    if state.get("errors"):
        return "handle_failure"
    if not state.get("session_id"):
        return "__end__"
    return "interpret_followup" if state.get("continuation_mode") == "REPLY" else "interpret_notice"


def _after_followup(state: AgentState) -> Literal["handle_failure", "apply_followup_updates"]:
    return "handle_failure" if state.get("errors") else "apply_followup_updates"


def _after_followup_updates(state: AgentState) -> Literal["handle_failure", "validate_event"]:
    return "handle_failure" if state.get("errors") else "validate_event"


def _after_impact(state: AgentState) -> Literal["handle_failure", "finalize_response", "investigate_kg", "compute_recovery"]:
    if state["errors"]:
        return "handle_failure"
    if not state["affected_shipment_ids"]:
        return "finalize_response"
    return "investigate_kg" if state.get("execution_mode") == "kg_grounded" else "compute_recovery"


def _after_investigation(state: AgentState) -> Literal["handle_failure", "compute_recovery"]:
    return "handle_failure" if state.get("errors") else "compute_recovery"


def _after_recovery(state: AgentState) -> Literal["handle_failure", "diagnose_recovery", "finalize_response"]:
    if state["errors"]:
        return "handle_failure"
    if state.get("execution_mode") == "kg_grounded" and state.get("affected_shipment_ids"):
        return "diagnose_recovery"
    return "finalize_response"


def _after_diagnosis(state: AgentState) -> Literal["handle_failure", "save_clarification", "finalize_response"]:
    if state.get("errors"):
        return "handle_failure"
    if state.get("investigation_status") == "CLARIFICATION_REQUIRED" and state.get("unresolved_fields"):
        return "save_clarification"
    return "finalize_response"


def _compile_graph(checkpointer=None):
    graph = StateGraph(AgentState, context_schema=_Run)
    for node in (_interpret_notice, _validate_event, _request_clarification, _interpret_followup,
                 _apply_followup_updates, _analyze_impact,
                 _investigate_kg, _compute_recovery, _diagnose_recovery,
                 _finalize_response, _handle_failure, _save_clarification):
        graph.add_node(node.__name__.removeprefix("_"), node)
    graph.add_edge(START, "interpret_notice")
    graph.add_edge("interpret_notice", "validate_event")
    graph.add_conditional_edges("validate_event", _after_validation)
    graph.add_edge("save_clarification", "request_clarification")
    graph.add_conditional_edges("request_clarification", _after_clarification)
    graph.add_conditional_edges("interpret_followup", _after_followup)
    graph.add_conditional_edges("apply_followup_updates", _after_followup_updates)
    graph.add_conditional_edges("analyze_impact", _after_impact)
    graph.add_conditional_edges("investigate_kg", _after_investigation)
    graph.add_conditional_edges("compute_recovery", _after_recovery)
    graph.add_conditional_edges("diagnose_recovery", _after_diagnosis)
    for terminal in ("finalize_response", "handle_failure"):
        graph.add_edge(terminal, END)
    return graph.compile(checkpointer=checkpointer)


def _open_repository(config: AgentConfig) -> OperationalRepository:
    return open_maritime_repository(
        config.backend, config.dataset_dir, uri=config.neo4j_uri, database=config.neo4j_database,
        parity_report_path=config.parity_report_path,
    )


class MaritimeAgent:
    def __init__(
        self, config: AgentConfig, interpreter: NoticeInterpreter,
        repository_factory: Callable[[AgentConfig], OperationalRepository] = _open_repository,
        followup_interpreter: FollowUpInterpreter | None = None,
    ):
        self.config = config
        self.interpreter = interpreter
        self.followup_interpreter = followup_interpreter or (
            interpreter if hasattr(interpreter, "interpret_followup") else None
        )
        self._repository_factory = repository_factory
        self._graph = _compile_graph()

    def _session_store(self) -> SessionRegistry:
        return SessionRegistry(self.config.session_store_path)

    def _session_config_identity(self) -> dict:
        from .llm import (
            FOLLOWUP_PROMPT_SHA256, FOLLOWUP_PROMPT_VERSION, FOLLOWUP_SCHEMA_SHA256, FOLLOWUP_SCHEMA_VERSION,
            INTERPRETATION_SCHEMA_VERSION, PROMPT_SHA256, PROMPT_VERSION, PROVIDER_SCHEMA_SHA256,
        )
        from .investigation import (PLANNER_PROMPT_SHA256, PLANNER_PROMPT_VERSION,
                                    PLANNER_SCHEMA_SHA256, PLANNER_SCHEMA_VERSION)
        identity = read_dataset_identity(self.config.dataset_dir).model_dump(mode="json")
        policy_hash = sha256(self.config.policy_path.read_bytes())
        metadata_path = _ROOT / "data/reference/port_entity_metadata_v1.json"
        metadata_hash = sha256(metadata_path.read_bytes()) if metadata_path.exists() else None
        llm_config = getattr(self.interpreter, "config", None)
        llm_values = ({key: value for key, value in vars(llm_config).items() if key != "credential_env"}
                      if llm_config is not None else None)
        return {
            "implementation": "phase6-3C-kg-grounded-v1",
            "implementation_hashes": {
                name: sha256(Path(__file__).with_name(name).read_bytes())
                for name in ("workflow.py", "models.py", "interpretation.py", "entity_linking.py", "tools.py", "llm.py", "sessions.py", "investigation.py")
            },
            "dataset_identity": identity, "policy_sha256": policy_hash,
            "backend": self.config.backend, "execution_mode": self.config.execution_mode,
            "neo4j_database": self.config.neo4j_database,
            "neo4j_endpoint_fingerprint": (sha256(self.config.neo4j_uri.encode())
                                            if self.config.neo4j_uri else None),
            "entity_metadata_sha256": metadata_hash,
            "expected_dataset_sha256": self.config.expected_dataset_sha256,
            "expected_policy_sha256": self.config.expected_policy_sha256,
            "interpreter": getattr(self.interpreter, "identity", type(self.interpreter).__name__),
            "llm_config": llm_values, "prompt_version": PROMPT_VERSION,
            "prompt_sha256": PROMPT_SHA256, "extraction_schema_version": INTERPRETATION_SCHEMA_VERSION,
            "extraction_schema_sha256": PROVIDER_SCHEMA_SHA256,
            "followup_interpreter": getattr(self.followup_interpreter, "identity", None),
            "followup_llm_config": ({key: value for key, value in vars(getattr(self.followup_interpreter, "config", None)).items()
                                     if key != "credential_env"}
                                    if getattr(self.followup_interpreter, "config", None) is not None else None),
            "followup_prompt_version": FOLLOWUP_PROMPT_VERSION,
            "followup_prompt_sha256": FOLLOWUP_PROMPT_SHA256,
            "followup_schema_version": FOLLOWUP_SCHEMA_VERSION,
            "followup_schema_sha256": FOLLOWUP_SCHEMA_SHA256,
            "planner_prompt_version": PLANNER_PROMPT_VERSION,
            "planner_prompt_sha256": PLANNER_PROMPT_SHA256,
            "planner_schema_version": PLANNER_SCHEMA_VERSION,
            "planner_schema_sha256": PLANNER_SCHEMA_SHA256,
        }

    @contextmanager
    def _session_graph(self):
        self.config.checkpoint_store_path.parent.mkdir(parents=True, exist_ok=True)
        manager = SqliteSaver.from_conn_string(str(self.config.checkpoint_store_path))
        checkpointer = manager.__enter__()
        try:
            from inspect import isclass
            from pydantic import BaseModel
            from . import models as agent_models
            from ..recovery_preferences import DiversityMode, RankingObjective, RecoveryPreferences
            allowed = [value for value in vars(agent_models).values()
                       if isclass(value) and value.__module__ == agent_models.__name__
                       and issubclass(value, BaseModel)]
            allowed.extend((RecoveryPreferences, RankingObjective, DiversityMode))
            # Test and CLI entry points can load the same source tree under either
            # `src.maritime` or `maritime`; native checkpoints must accept both.
            try:
                from src.maritime.agent import models as src_models
                from src.maritime.recovery_preferences import (
                    DiversityMode as SrcDiversityMode, RankingObjective as SrcRankingObjective,
                    RecoveryPreferences as SrcRecoveryPreferences,
                )
                allowed.extend(value for value in vars(src_models).values()
                               if isclass(value) and value.__module__ == src_models.__name__
                               and issubclass(value, BaseModel))
                allowed.extend((SrcRecoveryPreferences, SrcRankingObjective, SrcDiversityMode))
            except ImportError:
                pass
            checkpointer.serde = JsonPlusSerializer(allowed_msgpack_modules=allowed)
            yield _compile_graph(checkpointer)
        finally:
            manager.__exit__(None, None, None)

    @staticmethod
    def _thread_config(session_id: str) -> dict:
        return {"configurable": {"thread_id": session_id}, "recursion_limit": 32}

    def _checkpoint_data(self, graph, session_id: str) -> tuple[dict | None, dict | None]:
        snapshot = graph.get_state(self._thread_config(session_id))
        if not snapshot or not snapshot.values:
            return None, None
        values = snapshot.values
        def serializable(value):
            if hasattr(value, "model_dump"):
                return value.model_dump(mode="json")
            if isinstance(value, dict):
                return {str(k): serializable(v) for k, v in value.items()}
            if isinstance(value, (list, tuple)):
                return [serializable(v) for v in value]
            return value
        checkpoint = serializable({key: values[key] for key in (
            "session_id", "turn_id", "input_fingerprint", "run_id", "request_id", "notice", "investigation_request", "current_stage", "interpretation",
            "validated_scenario", "unresolved_fields", "preferences", "affected_shipment_ids", "impacts",
            "recovery", "errors", "session_evidence_refs", "final_response", "user_turns",
            "pending_questions", "event_ids", "field_provenance", "model_call_history",
            "investigation_observations", "investigation_trace", "investigation_status",
        ) if key in values})
        pending = None
        if snapshot.tasks:
            for task in snapshot.tasks:
                if task.interrupts:
                    pending = serializable(task.interrupts[0].value)
                    break
        return checkpoint, pending

    def _session_view(self, graph, session_id: str) -> SessionState:
        checkpoint, pending = self._checkpoint_data(graph, session_id)
        return self._session_store().state_view(session_id, checkpoint, pending)

    def _finish_graph_session(self, graph, session_id: str, owner: str) -> SessionState:
        checkpoint, pending = self._checkpoint_data(graph, session_id)
        if pending is not None:
            status, reason = "WAITING_FOR_USER", "CLARIFICATION_REQUIRED"
        else:
            response = (checkpoint or {}).get("final_response")
            if not response:
                status, reason = "UNCERTAIN", "NO_TERMINAL_CHECKPOINT"
            elif response["status"] == "FAILED":
                codes = {item["code"] for item in response.get("errors", [])}
                blocked = {"UNSUPPORTED_EVENT_TYPE", "INVALID_EVENT", "INVALID_PREFERENCE",
                           "USER_CANCELLED", "NO_AFFIRMATIVE_DISRUPTION", "UNSUPPORTED_FOLLOWUP_CONDITION",
                           "NO_PROGRESS_LIMIT"}
                status = "BLOCKED" if codes & blocked else "FAILED"
                reason = next(iter(codes), "RUN_FAILED")
            else:
                status, reason = "COMPLETED", None
        self._session_store().finish(session_id, owner, status, reason)
        return self._session_view(graph, session_id)

    def start_session(self, request: AgentRequest | dict) -> SessionState:
        validated = request if isinstance(request, AgentRequest) else AgentRequest.model_validate(
            request, context={"max_request_bytes": self.config.max_request_bytes},
        )
        session_id, owner = str(uuid4()), str(uuid4())
        identity = self._session_config_identity()
        budgets = {"turns": self.config.max_session_turns, "controller_steps": self.config.max_controller_steps,
                   "tool_invocations": self.config.max_session_tool_invocations +
                   (self.config.max_kg_investigations if self.config.execution_mode == "kg_grounded" else 0),
                   "model_attempts": self.config.max_session_model_attempts +
                   (self.config.max_planner_attempts if self.config.execution_mode == "kg_grounded" else 0),
                   "no_progress": self.config.max_consecutive_no_progress}
        counters = {"turns": 1, "controller_steps": 0, "tool_invocations": 0, "model_attempts": 0}
        fingerprint = hashlib.sha256(json.dumps(validated.payload(), sort_keys=True).encode()).hexdigest()
        self._session_store().create(session_id, owner, budgets, identity, counters, fingerprint)
        run_id, request_id, turn_id = str(uuid4()), str(uuid4()), str(uuid4())
        run_evidence = RunEvidence(self.config.artifact_root, run_id)
        run = _Run(self.config, self.interpreter, run_evidence, self._repository_factory,
                   session_id=session_id, session_owner=owner, registry=self._session_store(),
                   session_config_identity=identity, session_action_id=str(uuid4()),
                   followup_interpreter=self.followup_interpreter)
        run.identify_inputs()
        initial: AgentState = {
            "session_id": session_id, "turn_id": turn_id, "run_id": run_id, "request_id": request_id,
            "execution_mode": self.config.execution_mode,
            "investigation_request": validated.investigation_request,
            "input_fingerprint": fingerprint, "notice": validated.notice, "preferences": validated.preferences, "current_stage": "start",
            "errors": [], "unresolved_fields": [], "affected_shipment_ids": None,
            "explicit_preference_fields": sorted(validated.explicit_preference_fields), "session_evidence_refs": [],
            "user_turns": [{"turn_id": turn_id, "request": validated.payload(), "created_at": utc_now()}],
            "initial_notice": validated.notice, "field_provenance": [], "pending_questions": [],
            "session_preference_overrides": {}, "declined_constraint_revisions": [], "model_call_history": [],
        }
        run_evidence.write(Artifact.REQUEST, validated.payload())
        try:
            with self._session_graph() as graph, tracing_context(enabled=False):
                graph.invoke(initial, config=self._thread_config(session_id), context=run)
                return self._finish_graph_session(graph, session_id, owner)
        except Exception as exc:
            try:
                self._session_store().finish(session_id, owner, "UNCERTAIN", type(exc).__name__)
            except SessionError:
                pass
            raise
        finally:
            if run.repository is not None:
                run.repository.close()

    def inspect_session(self, session_id: str) -> SessionState:
        with self._session_graph() as graph:
            return self._session_view(graph, session_id)

    def mark_uncertain_session(self, session_id: str, expected_revision: int) -> SessionState:
        """Explicitly close an abandoned RUNNING thread without retrying any tool action."""
        self._session_store().mark_uncertain(session_id, expected_revision)
        return self.inspect_session(session_id)

    def resume_session(self, session_id: str, continuation: AgentRequest | dict | str) -> SessionState:
        """Continue with a contextual natural reply or an explicit complete-request replacement."""
        store = self._session_store()
        state = self.inspect_session(session_id)
        if state.status != "WAITING_FOR_USER":
            raise SessionError("SESSION_NOT_WAITING", "Only a session waiting for user input can be resumed.")
        if isinstance(continuation, AgentRequest):
            continuation_payload = {"mode": "REPLACE_REQUEST", "request": continuation.payload()}
        elif isinstance(continuation, str):
            continuation_payload = {"mode": "REPLY", "reply": continuation}
        elif isinstance(continuation, dict) and "notice" in continuation:
            request = AgentRequest.model_validate(
                continuation, context={"max_request_bytes": self.config.max_request_bytes},
            )
            continuation_payload = {"mode": "REPLACE_REQUEST", "request": request.payload()}
        elif isinstance(continuation, dict) and isinstance(continuation.get("reply"), str):
            continuation_payload = {"mode": "REPLY", "reply": continuation["reply"]}
        else:
            raise ValueError("Resume with a natural-language reply or a complete request containing notice.")
        encoded = json.dumps(continuation_payload, ensure_ascii=False).encode("utf-8")
        if len(encoded) > self.config.max_request_bytes:
            raise ValueError(f"Continuation exceeds {self.config.max_request_bytes} UTF-8 bytes.")
        config_identity = self._session_config_identity()
        if state.config_identity != config_identity:
            self._session_store().stop_waiting(session_id, state.revision, "CONFIGURATION_MISMATCH")
            raise SessionError("CONFIGURATION_MISMATCH", "Dataset, policy, backend, entity metadata, interpreter, prompt, schema, or workflow identity changed.")
        fingerprint = hashlib.sha256(json.dumps(continuation_payload, sort_keys=True).encode()).hexdigest()
        owner = str(uuid4())
        record = self._session_store().claim(
            session_id, state.revision, owner, fingerprint,
            {"controller_steps": 0, "tool_invocations": 0, "model_attempts": 0},
            self.config.max_session_turns,
        )
        run_id = str(uuid4())
        run_evidence = RunEvidence(self.config.artifact_root, run_id)
        run = _Run(self.config, self.interpreter, run_evidence, self._repository_factory,
                   session_id=session_id, session_owner=owner, registry=self._session_store(),
                   session_config_identity=config_identity, session_action_id=str(uuid4()))
        run.followup_interpreter = self.followup_interpreter
        run.identify_inputs()
        try:
            with self._session_graph() as graph, tracing_context(enabled=False):
                graph.invoke(Command(resume=continuation_payload), config=self._thread_config(session_id), context=run)
                return self._finish_graph_session(graph, session_id, owner)
        except Exception as exc:
            try:
                self._session_store().finish(session_id, owner, "UNCERTAIN", type(exc).__name__)
            except SessionError:
                pass
            raise
        finally:
            if run.repository is not None:
                run.repository.close()

    def run(self, request: AgentRequest | dict) -> AgentResponse:
        if isinstance(request, AgentRequest):
            explicit_preference_fields = request.explicit_preference_fields
            payload = request.payload()
        else:
            payload = request
            raw_preferences = payload.get("preferences") if isinstance(payload, dict) else None
            explicit_preference_fields = (
                set(raw_preferences) - {"schema_version"} if isinstance(raw_preferences, dict)
                else ({"objective", "top_k", "max_additional_cost_usd", "max_transfers", "latest_arrival", "diversity_mode"}
                      if isinstance(raw_preferences, RecoveryPreferences) else set())
            )
        try:
            request_size = len(dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise ValueError("request must contain valid JSON data") from exc
        if request_size > self.config.max_request_bytes:
            raise ValidationError.from_exception_data(AgentRequest.__name__, [{
                "type": "value_error", "loc": ("notice",), "input": payload,
                "ctx": {"error": ValueError(f"request exceeds {self.config.max_request_bytes} UTF-8 bytes")},
            }])
        validated = AgentRequest.model_validate(
            payload, context={"max_request_bytes": self.config.max_request_bytes},
        )
        run_id, request_id = str(uuid4()), str(uuid4())
        store = RunEvidence(self.config.artifact_root, run_id)
        run = _Run(self.config, self.interpreter, store, self._repository_factory)
        run.identify_inputs()
        store.write(Artifact.REQUEST, validated.payload())
        initial: AgentState = {
            "run_id": run_id, "request_id": request_id, "notice": validated.notice,
            "investigation_request": validated.investigation_request,
            "execution_mode": self.config.execution_mode,
            "preferences": validated.preferences, "current_stage": "start", "errors": [],
            "unresolved_fields": [], "affected_shipment_ids": None,
            "explicit_preference_fields": sorted(explicit_preference_fields),
        }
        try:
            with tracing_context(enabled=False):
                return self._graph.invoke(initial, context=run)["final_response"]
        finally:
            if run.repository is not None:
                run.repository.close()
