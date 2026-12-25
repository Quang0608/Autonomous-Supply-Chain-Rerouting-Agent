"""Deterministic Phase 6.1 LangGraph and its public request entry point."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from json import dumps
import hashlib
import json
from pathlib import Path
from time import perf_counter
from typing import Callable, Literal
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import ValidationError

from ..phase4 import policy_at
from ..repository import open_maritime_repository
from ..recovery_preferences import RecoveryPreferences
from .evidence import Artifact, RunEvidence, sha256, utc_now
from .interpretation import (
    CanonicalDataError, CanonicalEntities, EntityResolutionIssue, EventValidationError,
    NoticeInterpreter, normalize_requested_objectives, prepare_events, unexplained_conditions,
    validate_extracted_preferences,
)
from .models import (
    DEFAULT_MAX_REQUEST_BYTES, AgentError, AgentRequest, AgentResponse, AgentState,
    EvidenceRef, ExecutionMetadata, FieldVerification, NodeTransition, NoticeInterpretation, Record, Status, ToolCall,
    UnresolvedField,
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
    neo4j_uri: str | None = field(default=None, repr=False)
    neo4j_database: str | None = None
    parity_report_path: Path | None = None
    expected_dataset_sha256: str | None = None
    expected_policy_sha256: str | None = None
    max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES
    session_store_path: Path | None = None
    checkpoint_store_path: Path | None = None
    max_session_turns: int = 4
    max_controller_steps: int = 8
    max_session_tool_invocations: int = 4
    max_session_model_attempts: int = 8

    def __post_init__(self):
        dataset = guard_input_path(self.dataset_dir)
        policy = guard_input_path(self.policy_path)
        output = self.artifact_root.resolve()
        if (output.is_relative_to(dataset)
                or any(output.is_relative_to(_ROOT / directory) for directory in _READ_ONLY)):
            raise ValueError("Evidence directory overlaps protected inputs or repository data.")
        if (self.backend not in ("json", "neo4j") or self.max_request_bytes < 1
                or min(self.max_session_turns, self.max_controller_steps,
                       self.max_session_tool_invocations, self.max_session_model_attempts) < 1):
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
    questions = [item.question for item in state["unresolved_fields"]]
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
    elif status == "COMPLETED":
        summary = "Full-cohort impact analysis found no affected shipments."
        if recovery:
            counts = state["recovery_summary"]["status_counts"]
            summary = "Affected shipments by recovery status: " + ", ".join(
                f"{key} ({value})" for key, value in sorted(counts.items())
            ) + "."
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
        model_call=run.model_call,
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
        claims=state.get("claims", []), summary=summary, limitations=limitations,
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
        "kind": "COMPLETE_CORRECTED_REQUEST_REQUIRED",
        "session_id": run.session_id,
        "questions": state.get("clarification_request", []),
        "unresolved_fields": [item.model_dump(mode="json") for item in state.get("unresolved_fields", [])],
    })
    result = run.enter("request_clarification")
    if result.get("errors"):
        return result
    request = AgentRequest.model_validate(continuation, context={"max_request_bytes": run.config.max_request_bytes})
    run.store.write(Artifact.REQUEST, request.payload())
    next_turn_id = str(uuid4())
    fingerprint = hashlib.sha256(json.dumps(request.payload(), sort_keys=True).encode()).hexdigest()
    return {
        "run_id": run.store.run_id, "request_id": str(uuid4()), "turn_id": next_turn_id,
        "input_fingerprint": fingerprint, "notice": request.notice,
        "preferences": request.preferences, "explicit_preference_fields": sorted(request.explicit_preference_fields),
        "current_stage": "resume_interpretation", "errors": [], "unresolved_fields": [],
        "affected_shipment_ids": None,
        "user_turns": [*state.get("user_turns", []), {
            "turn_id": next_turn_id, "request": request.payload(), "created_at": utc_now(),
        }],
    }


def _save_clarification(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    if not runtime.context.session_id:
        return {}
    return _respond(state, runtime.context, "save_clarification", "CLARIFICATION_REQUIRED")


def _finalize_response(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "finalize_response", "COMPLETED")


def _handle_failure(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "handle_failure", "FAILED")


def _after_validation(state: AgentState) -> Literal["handle_failure", "save_clarification", "analyze_impact"]:
    if state["errors"]:
        return "handle_failure"
    return "save_clarification" if state["unresolved_fields"] else "analyze_impact"


def _after_clarification(state: AgentState) -> Literal["handle_failure", "interpret_notice", "__end__"]:
    # Non-session callers retain the original terminal clarification response.
    if state.get("errors"):
        return "handle_failure"
    return "interpret_notice" if state.get("session_id") else "__end__"


def _after_impact(state: AgentState) -> Literal["handle_failure", "finalize_response", "compute_recovery"]:
    if state["errors"]:
        return "handle_failure"
    return "compute_recovery" if state["affected_shipment_ids"] else "finalize_response"


def _after_recovery(state: AgentState) -> Literal["handle_failure", "finalize_response"]:
    return "handle_failure" if state["errors"] else "finalize_response"


def _compile_graph(checkpointer=None):
    graph = StateGraph(AgentState, context_schema=_Run)
    for node in (_interpret_notice, _validate_event, _request_clarification, _analyze_impact,
                 _compute_recovery, _finalize_response, _handle_failure, _save_clarification):
        graph.add_node(node.__name__.removeprefix("_"), node)
    graph.add_edge(START, "interpret_notice")
    graph.add_edge("interpret_notice", "validate_event")
    graph.add_conditional_edges("validate_event", _after_validation)
    graph.add_edge("save_clarification", "request_clarification")
    graph.add_conditional_edges("request_clarification", _after_clarification)
    graph.add_conditional_edges("analyze_impact", _after_impact)
    graph.add_conditional_edges("compute_recovery", _after_recovery)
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
    ):
        self.config = config
        self.interpreter = interpreter
        self._repository_factory = repository_factory
        self._graph = _compile_graph()

    def _session_store(self) -> SessionRegistry:
        return SessionRegistry(self.config.session_store_path)

    def _session_config_identity(self) -> dict:
        from .llm import INTERPRETATION_SCHEMA_VERSION, PROMPT_SHA256, PROMPT_VERSION, PROVIDER_SCHEMA_SHA256
        identity = read_dataset_identity(self.config.dataset_dir).model_dump(mode="json")
        policy_hash = sha256(self.config.policy_path.read_bytes())
        metadata_path = _ROOT / "data/reference/port_entity_metadata_v1.json"
        metadata_hash = sha256(metadata_path.read_bytes()) if metadata_path.exists() else None
        llm_config = getattr(self.interpreter, "config", None)
        llm_values = ({key: value for key, value in vars(llm_config).items() if key != "credential_env"}
                      if llm_config is not None else None)
        return {
            "implementation": "phase6-3A-native-checkpoint-v1",
            "implementation_hashes": {
                name: sha256(Path(__file__).with_name(name).read_bytes())
                for name in ("workflow.py", "models.py", "interpretation.py", "entity_linking.py", "tools.py")
            },
            "dataset_identity": identity, "policy_sha256": policy_hash,
            "backend": self.config.backend, "neo4j_database": self.config.neo4j_database,
            "neo4j_endpoint_fingerprint": (sha256(self.config.neo4j_uri.encode())
                                            if self.config.neo4j_uri else None),
            "entity_metadata_sha256": metadata_hash,
            "expected_dataset_sha256": self.config.expected_dataset_sha256,
            "expected_policy_sha256": self.config.expected_policy_sha256,
            "interpreter": getattr(self.interpreter, "identity", type(self.interpreter).__name__),
            "llm_config": llm_values, "prompt_version": PROMPT_VERSION,
            "prompt_sha256": PROMPT_SHA256, "extraction_schema_version": INTERPRETATION_SCHEMA_VERSION,
            "extraction_schema_sha256": PROVIDER_SCHEMA_SHA256,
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
            from ..recovery_preferences import RecoveryPreferences
            allowed = [value for value in vars(agent_models).values()
                       if isclass(value) and value.__module__ == agent_models.__name__
                       and issubclass(value, BaseModel)]
            allowed.append(RecoveryPreferences)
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
            "session_id", "turn_id", "input_fingerprint", "run_id", "request_id", "notice", "current_stage", "interpretation",
            "validated_scenario", "unresolved_fields", "preferences", "affected_shipment_ids", "impacts",
            "recovery", "errors", "session_evidence_refs", "final_response", "user_turns",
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
                status = "BLOCKED" if codes & {"UNSUPPORTED_EVENT_TYPE", "INVALID_EVENT", "INVALID_PREFERENCE"} else "FAILED"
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
                   "tool_invocations": self.config.max_session_tool_invocations,
                   "model_attempts": self.config.max_session_model_attempts}
        counters = {"turns": 1, "controller_steps": 0, "tool_invocations": 0, "model_attempts": 0}
        fingerprint = hashlib.sha256(json.dumps(validated.payload(), sort_keys=True).encode()).hexdigest()
        self._session_store().create(session_id, owner, budgets, identity, counters, fingerprint)
        run_id, request_id, turn_id = str(uuid4()), str(uuid4()), str(uuid4())
        run_evidence = RunEvidence(self.config.artifact_root, run_id)
        run = _Run(self.config, self.interpreter, run_evidence, self._repository_factory,
                   session_id=session_id, session_owner=owner, registry=self._session_store(),
                   session_config_identity=identity, session_action_id=str(uuid4()))
        run.identify_inputs()
        initial: AgentState = {
            "session_id": session_id, "turn_id": turn_id, "run_id": run_id, "request_id": request_id,
            "input_fingerprint": fingerprint, "notice": validated.notice, "preferences": validated.preferences, "current_stage": "start",
            "errors": [], "unresolved_fields": [], "affected_shipment_ids": None,
            "explicit_preference_fields": sorted(validated.explicit_preference_fields), "session_evidence_refs": [],
            "user_turns": [{"turn_id": turn_id, "request": validated.payload(), "created_at": utc_now()}],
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

    def resume_session(self, session_id: str, corrected_request: AgentRequest | dict) -> SessionState:
        """Resume only with a complete corrected request; natural-language patching is deferred."""
        store = self._session_store()
        state = self.inspect_session(session_id)
        if state.status != "WAITING_FOR_USER":
            raise SessionError("SESSION_NOT_WAITING", "Only a session waiting for user input can be resumed.")
        request = corrected_request if isinstance(corrected_request, AgentRequest) else AgentRequest.model_validate(
            corrected_request, context={"max_request_bytes": self.config.max_request_bytes},
        )
        config_identity = self._session_config_identity()
        if state.config_identity != config_identity:
            self._session_store().stop_waiting(session_id, state.revision, "CONFIGURATION_MISMATCH")
            raise SessionError("CONFIGURATION_MISMATCH", "Dataset, policy, backend, entity metadata, interpreter, prompt, schema, or workflow identity changed.")
        fingerprint = hashlib.sha256(json.dumps(request.payload(), sort_keys=True).encode()).hexdigest()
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
        run.identify_inputs()
        try:
            with self._session_graph() as graph, tracing_context(enabled=False):
                graph.invoke(Command(resume=request.payload()), config=self._thread_config(session_id), context=run)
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
