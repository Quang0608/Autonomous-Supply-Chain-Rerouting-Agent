"""Deterministic Phase 6.1 LangGraph and its public request entry point."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter
from typing import Callable, Literal
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from ..phase4 import policy_at
from ..repository import open_maritime_repository
from ..recovery_preferences import RecoveryPreferences
from .evidence import Artifact, RunEvidence, sha256, utc_now
from .interpretation import (
    CanonicalEntities, EventValidationError, NoticeInterpreter, prepare_events,
    validate_extracted_preferences,
)
from .models import (
    DEFAULT_MAX_REQUEST_BYTES, AgentError, AgentRequest, AgentResponse, AgentState,
    EvidenceRef, ExecutionMetadata, NodeTransition, NoticeInterpretation, Status, ToolCall,
    UnresolvedField,
)
from .tools import (
    EmbeddedImpactMismatch, MaritimeTools, OperationalRepository, ToolIntegrityError, read_dataset_identity,
)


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

    def __post_init__(self):
        dataset = guard_input_path(self.dataset_dir)
        policy = guard_input_path(self.policy_path)
        output = self.artifact_root.resolve()
        if (output.is_relative_to(dataset)
                or any(output.is_relative_to(_ROOT / directory) for directory in _READ_ONLY)):
            raise ValueError("Evidence directory overlaps protected inputs or repository data.")
        if self.backend not in ("json", "neo4j") or self.max_request_bytes < 1:
            raise ValueError("Invalid backend or request size configuration.")
        object.__setattr__(self, "dataset_dir", dataset)
        object.__setattr__(self, "policy_path", policy)
        object.__setattr__(self, "artifact_root", output)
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
            input_ref = self.store.write(artifact, payload)
            yield artifacts
        except Exception as exc:
            if isinstance(exc, _StageFailure):
                error = exc.error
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
    try:
        with run.tool_call("interpret_notice", Artifact.INTERPRETER_INPUT, {"notice": state["notice"]},
                           "INTERPRETER_FAILURE", "The configured interpreter did not return a valid result.") as call:
            interpretation = NoticeInterpretation.model_validate(run.interpreter.interpret(state["notice"]))
            run.model_call = getattr(run.interpreter, "last_call", {"status": "NOT_AVAILABLE"})
            call.output(Artifact.INTERPRETATION, {
                "schema_version": "2.0", "interpretation": interpretation.model_dump(mode="json"),
                "model_call": getattr(run.interpreter, "last_call", None),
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
    if state["errors"]:
        return result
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
            entities=entities,
        )
        result["unresolved_fields"] = unresolved
        if interpretation.unsupported_conditions:
            result["errors"] = [run.error(
                "validate_event", "UNSUPPORTED_EVENT_TYPE", "The notice includes unsupported operational conditions.",
                EventValidationError("; ".join(interpretation.unsupported_conditions)),
            )]
            return result
        if interpretation.extracted_preferences:
            try:
                extracted = interpretation.extracted_preferences
                validate_extracted_preferences(extracted, state["notice"])
                explicit = state.get("explicit_preference_fields", [])
                for key in explicit:
                    if key in extracted and extracted[key] != state["preferences"].as_dict().get(key):
                        unresolved.append(UnresolvedField(
                            field=f"preferences.{key}",
                            question=f"The notice and structured preference conflict on {key}. Which should apply?",
                        ))
                if not explicit:
                    merged = state["preferences"].as_dict()
                    merged.update(extracted)
                    result["preferences"] = RecoveryPreferences.from_mapping(merged)
                result["unresolved_fields"] = unresolved
            except ValueError as exc:
                result["errors"] = [run.error(
                    "validate_event", "INVALID_PREFERENCE", "The notice contains an unsupported recovery preference.", exc,
                )]
                return result
        if not unresolved:
            tools = run.open_tools()
            scenario = CanonicalEntities(tools.repository).validate(f'{state["request_id"]}-scenario', events)
            tools.verify_identity()
            run.store.write(Artifact.SCENARIO, scenario.phase3_payload())
            result["validated_scenario"] = scenario
    except _StageFailure as exc:
        result["errors"] = [exc.error]
    except EventValidationError as exc:
        result["errors"] = [run.error("validate_event", "INVALID_EVENT", "Invalid event.", exc)]
    except Exception as exc:
        result["errors"] = [run.error("validate_event", "CANONICAL_VALIDATION_FAILURE",
                                     "Canonical validation failed. Check the operational repository.", exc)]
    return result


def _analyze_impact(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    run = runtime.context
    result = run.enter("analyze_impact")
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
    if status == "FAILED":
        summary = errors[0].message
    elif status == "COMPLETED":
        summary = "Full-cohort impact analysis found no affected shipments."
        if recovery:
            counts = state["recovery_summary"]["status_counts"]
            summary = "Affected shipments by recovery status: " + ", ".join(
                f"{key} ({value})" for key, value in sorted(counts.items())
            ) + "."
    limitations = []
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
                  errors=errors, final_response=AgentResponse.model_validate(run.store.read(ref)))
    return result


def _request_clarification(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "request_clarification", "CLARIFICATION_REQUIRED")


def _finalize_response(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "finalize_response", "COMPLETED")


def _handle_failure(state: AgentState, runtime: Runtime[_Run]) -> AgentState:
    return _respond(state, runtime.context, "handle_failure", "FAILED")


def _after_validation(state: AgentState) -> Literal["handle_failure", "request_clarification", "analyze_impact"]:
    if state["errors"]:
        return "handle_failure"
    return "request_clarification" if state["unresolved_fields"] else "analyze_impact"


def _after_impact(state: AgentState) -> Literal["handle_failure", "finalize_response", "compute_recovery"]:
    if state["errors"]:
        return "handle_failure"
    return "compute_recovery" if state["affected_shipment_ids"] else "finalize_response"


def _after_recovery(state: AgentState) -> Literal["handle_failure", "finalize_response"]:
    return "handle_failure" if state["errors"] else "finalize_response"


def _compile_graph():
    graph = StateGraph(AgentState, context_schema=_Run)
    for node in (_interpret_notice, _validate_event, _request_clarification, _analyze_impact,
                 _compute_recovery, _finalize_response, _handle_failure):
        graph.add_node(node.__name__.removeprefix("_"), node)
    graph.add_edge(START, "interpret_notice")
    graph.add_edge("interpret_notice", "validate_event")
    graph.add_conditional_edges("validate_event", _after_validation)
    graph.add_conditional_edges("analyze_impact", _after_impact)
    graph.add_conditional_edges("compute_recovery", _after_recovery)
    for terminal in ("request_clarification", "finalize_response", "handle_failure"):
        graph.add_edge(terminal, END)
    return graph.compile()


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

    def run(self, request: AgentRequest | dict) -> AgentResponse:
        payload = request.payload() if isinstance(request, AgentRequest) else request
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
            "explicit_preference_fields": sorted((payload.get("preferences") or {}).keys())
            if isinstance(payload.get("preferences"), dict) else [],
        }
        try:
            with tracing_context(enabled=False):
                return self._graph.invoke(initial, context=run)["final_response"]
        finally:
            if run.repository is not None:
                run.repository.close()
