import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from contextlib import nullcontext
import gc

from src.maritime.agent.investigation import (
    KG_DATA_CAPABILITIES, PLANNER_PROMPT, InvestigationAction, InvestigationPlanner, PlannerInvocationError,
    action_fingerprint,
    inspect_connected, inspect_route,
    validate_action_arguments,
)
from src.maritime.agent.models import AgentRequest, NoticeInterpretation
from src.maritime.agent.sessions import SessionError
from src.maritime.agent.workflow import (
    _after_diagnosis, _after_impact, _after_recovery, _planner_action_summaries,
    _declines_user_decision, _investigation_request_assessment, _relevant_recovery_constraints,
    _planner_observation_summaries, _compact_phase4_outcomes, _planner_scope_context,
    _user_owned_constraint_fields, _post_recovery_action_names,
    _recovery_diagnosis, _extended_search_policy, _has_unresolved_recovery_outcome,
    _incomplete_investigation_code,
    _separate_unrepresented_information_requests,
)
from src.maritime.agent.interpretation import MockNoticeInterpreter
from src.maritime.agent.llm import SYSTEM_PROMPT
from src.maritime.agent.workflow import AgentConfig, MaritimeAgent
from src.maritime.repository import JsonMaritimeRepository, RepositoryQueryError, UnknownEntityError

ROOT = Path(__file__).resolve().parents[1]


class _Raw:
    response_metadata = {"model_name": "test-model"}
    usage_metadata = {"input_tokens": 4, "output_tokens": 2}


class _Chain:
    def __init__(self, choices):
        self.choices = iter(choices)
        self.contexts = []

    def invoke(self, messages):
        self.contexts.append(messages[-1].content)
        return {"parsed": next(self.choices), "raw": _Raw(), "parsing_error": None}


class _Model:
    def __init__(self, choices):
        self.chain = _Chain(choices)
        self.schemas = []

    def with_structured_output(self, schema, **kwargs):
        self.schemas.append(schema)
        return self.chain


class _PlannerScript:
    def __init__(self, choices):
        self.choices = list(choices)
        self.contexts = []

    def with_structured_output(self, schema, **kwargs):
        script = self
        class Chain:
            def invoke(self, messages):
                context = json.loads(messages[-1].content)
                script.contexts.append(context)
                if script.choices and (not callable(script.choices[0])
                                        or "EXPAND_SEARCH" in context.get("allowed_action_names", [])):
                    proposal = script.choices.pop(0)
                    if callable(proposal):
                        proposal = proposal(context)
                else:
                    allowed = context.get("allowed_action_names", [])
                    observations = context.get("observations", [])
                    request_status = context.get("investigation_request_status", {})
                    if "COMPLETE" in allowed and request_status.get("required") and request_status.get("answered"):
                        proposal = {"action": "COMPLETE", "rationale": "The requested graph fact and Phase 4 outcomes are verified."}
                    elif "STOP_INCOMPLETE" in allowed and any(
                            row.get("status") not in {"OK", "EMPTY"} for row in observations):
                        proposal = {"action": "STOP_INCOMPLETE", "rationale": "The scoped query failed; stop safely."}
                    elif "RUN_RECOVERY" in allowed and observations:
                        proposal = {"action": "RUN_RECOVERY", "rationale": "Use Phase 4 for authoritative recovery."}
                    elif "INVESTIGATE_KG" in allowed and context.get("allowed_tool_targets"):
                        targets = context["allowed_tool_targets"]
                        target = next((item for item in targets
                                       if item.get("tool_name") == "inspect_connected_services"
                                       and item.get("direction") == "OUTBOUND"), targets[0])
                        proposal = {"action": "INVESTIGATE_KG", "tool_name": target["tool_name"],
                                    "shipment_id": target.get("shipment_id"), "port_id": target.get("port_id"),
                                    "direction": target.get("direction"),
                                    "rationale": "Inspect the first verified relevant target."}
                    elif "COMPLETE" in allowed:
                        proposal = {"action": "COMPLETE", "rationale": "Required evidence and Phase 4 outcomes are present."}
                    elif "STOP_INCOMPLETE" in allowed:
                        proposal = {"action": "STOP_INCOMPLETE", "rationale": "No further safe progress is available."}
                    else:
                        proposal = {"action": "RUN_RECOVERY", "rationale": "Run authoritative Phase 4 recovery."}
                return {"parsed": proposal, "raw": _Raw(), "parsing_error": None}
        return Chain()


class _PlannerInterpreter:
    mode = "MOCK_STRUCTURED_INPUT"
    identity = "scripted-investigation-test"
    config = SimpleNamespace(model="scripted", max_attempts=0)

    def __init__(self, interpretation, choices):
        self.interpretation = interpretation
        self._model = _PlannerScript(choices)
        self.last_call = {"status": "NOT_APPLICABLE"}

    def interpret(self, notice):
        return self.interpretation


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.repository = JsonMaritimeRepository(ROOT / "tests/fixtures/phase4/minimal")

    def tearDown(self):
        self.repository.close()

    def test_shipment_route_is_scoped_and_relationship_grounded(self):
        result = inspect_route(self.repository, "SHIP-1", {"SHIP-1"})
        self.assertEqual(result["status"], "OK")
        self.assertEqual([row["service_id"] for row in result["facts"]["legs"]], ["S-AB", "S-BC"])
        self.assertIn("HAS_PLAN", result["relationship_evidence"][0])
        self.assertEqual(inspect_route(self.repository, "SHIP-1", set())["status"], "INVALID_INPUT")

    def test_optional_investigation_request_is_bounded_metadata(self):
        ordinary = AgentRequest.model_validate({"notice": "active port closure"})
        self.assertNotIn("investigation_request", ordinary.payload())
        request = AgentRequest.model_validate({"notice": "active port closure",
                                               "investigation_request": "Inspect affected route legs"})
        self.assertEqual(request.payload()["investigation_request"], "Inspect affected route legs")
        with self.assertRaises(Exception):
            AgentRequest.model_validate({"notice": "active port closure", "investigation_request": " "})
        with self.assertRaises(Exception):
            AgentRequest.model_validate({"notice": "active port closure", "investigation_request": "x" * 513})

    def test_connected_services_returns_actual_directional_edges(self):
        result = inspect_connected(self.repository, "P-B", "BOTH", {"P-A", "P-B", "P-C"})
        self.assertEqual(result["status"], "OK")
        self.assertEqual([row["service_id"] for row in result["facts"]], ["S-AB", "S-BC"])
        self.assertEqual(result["scope"], {"port_id": "P-B", "direction": "BOTH"})
        self.assertEqual(inspect_connected(self.repository, "P-X", "BOTH", {"P-B"})["status"], "INVALID_INPUT")

    def test_connected_services_marks_live_facts_unrepresented_even_when_empty(self):
        class EmptyServices:
            def get_connected_services(self, port_id, direction):
                return []
        result = inspect_connected(EmptyServices(), "P-B", "OUTBOUND", {"P-B"})
        self.assertEqual(result["status"], "EMPTY")
        self.assertEqual(result["missing_fields"], [
            "actual next carrier sailing", "real-time residual carrier capacity",
        ])
        self.assertEqual(result["capability_limits"], KG_DATA_CAPABILITIES["not_represented"])

    def test_information_request_is_not_misclassified_as_unsupported_operation(self):
        remaining, unavailable = _separate_unrepresented_information_requests(
            ["actual next sailing time", "carrier capacity available", "change destination to unlisted terminal"],
            "Can you establish the next actual sailing time and residual carrier capacity?",
        )
        self.assertEqual(unavailable, ["actual next sailing time", "carrier capacity available"])
        self.assertEqual(remaining, ["change destination to unlisted terminal"])
        remaining, unavailable = _separate_unrepresented_information_requests(
            ["Tell me the actual next sailing time and carrier capacity available"],
            "Port P-A is disrupted. Tell me the actual next sailing time and carrier capacity available.",
        )
        self.assertEqual(remaining, [])
        self.assertEqual(unavailable, ["Tell me the actual next sailing time and carrier capacity available"])
        remaining, unavailable = _separate_unrepresented_information_requests(
            [], "Port P-A is affected. Please tell me the actual next sailing time and carrier capacity available.",
        )
        self.assertEqual(remaining, [])
        self.assertEqual(unavailable, ["actual_next_carrier_sailing", "real_time_residual_carrier_capacity"])

    def test_interpreter_prompt_treats_recovery_recommendation_as_supported(self):
        self.assertIn("recommend recovery options", SYSTEM_PROMPT)
        self.assertIn("book the replacement sailing now", SYSTEM_PROMPT)
        self.assertIn("not an instruction to execute a carrier booking", SYSTEM_PROMPT)
        self.assertIn("within the recorded deadlines and current constraints", SYSTEM_PROMPT)
        self.assertIn("describes how to evaluate recovery, not an unsupported operation", SYSTEM_PROMPT)

    def test_unrepresented_live_schedule_request_runs_scoped_lookup_and_preserves_recovery(self):
        interpretation = NoticeInterpretation.model_validate({
            "events": [{"type": "SERVICE_SUSPENSION", "target_service_text": "S-AB",
                        "semantics": "DEPARTURE_WINDOW",
                        "start_time": "2025-01-01T00:00:00Z", "end_time": "2025-01-10T00:00:00Z"}],
        })
        planner = _PlannerScript([])
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            config = AgentConfig(self.repository.data_dir, ROOT / "config/recovery_policy.json",
                                 Path(temp) / "runs", backend="neo4j", execution_mode="kg_grounded")
            interpreter = _PlannerInterpreter(interpretation, [])
            interpreter._model = planner
            def repository_factory(cfg):
                repository = JsonMaritimeRepository(cfg.dataset_dir)
                repository.backend = "neo4j"
                return repository
            agent = MaritimeAgent(config, interpreter, repository_factory=repository_factory)
            response = agent.run({
                "notice": "Service S-AB is suspended. Tell me the actual next sailing time and carrier capacity available.",
            })
            del agent
            gc.collect()
        self.assertEqual(response.status, "COMPLETED", response.summary)
        self.assertEqual(len(response.recovery), 1)
        connected = [row for row in response.execution.tool_calls
                     if row.tool == "inspect_connected_services" and row.status == "SUCCEEDED"]
        self.assertEqual(len(connected), 1)
        self.assertIn("actual next sailing times and real-time residual capacity are not represented", response.summary)
        self.assertTrue(any("not represented in the current KG" in row for row in response.limitations))
        self.assertTrue(all(row.get("investigation_request_status", {}).get("reason") == "NO_EXPLICIT_GRAPH_REQUEST"
                            for row in planner.contexts if "investigation_request_status" in row))

    def test_service_context_requires_canonical_endpoint_relationships(self):
        context = self.repository.get_investigation_service_context("S-AB")
        self.assertEqual(context["service"]["service_id"], "S-AB")
        self.assertEqual(context["origin_port"]["port_id"], "P-A")
        self.assertEqual(context["destination_port"]["port_id"], "P-B")
        self.assertEqual(context["verified_relationships"], ["DEPARTS_FROM", "ARRIVES_AT"])
        with self.assertRaises(UnknownEntityError):
            self.repository.get_investigation_service_context("S-MISSING")

    def test_service_disruption_scope_and_planner_action_are_grounded_end_to_end(self):
        interpretation = NoticeInterpretation.model_validate({"events": [{
            "type": "SERVICE_SUSPENSION", "target_service_text": "S-AB",
            "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
            "semantics": "DEPARTURE_WINDOW",
        }]})
        planner = _PlannerScript([])
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            config = AgentConfig(self.repository.data_dir, ROOT / "config/recovery_policy.json",
                                 Path(temp) / "runs", backend="neo4j", execution_mode="kg_grounded")
            interpreter = _PlannerInterpreter(interpretation, [])
            interpreter._model = planner
            def repository_factory(cfg):
                repository = JsonMaritimeRepository(cfg.dataset_dir)
                repository.backend = "neo4j"  # scripted KG integration fixture, not a live database
                return repository
            agent = MaritimeAgent(config, interpreter, repository_factory=repository_factory)
            state = agent.start_session({"notice": "Service S-AB is suspended.",
                                         "investigation_request": "Which alternate connection is grounded at its endpoint?"})
            del agent
            gc.collect()
        response = state.checkpoint["final_response"]
        self.assertEqual(response["status"], "COMPLETED", str(response.get("summary")))
        scope = state.checkpoint["investigation_scope_context"]
        self.assertEqual(scope["affected_service_contexts"][0]["origin_port"]["port_id"], "P-A")
        self.assertEqual(scope["affected_service_contexts"][0]["destination_port"]["port_id"], "P-B")
        self.assertTrue(any(row.get("status") == "SUCCEEDED"
                            and row.get("tool") == "inspect_connected_services"
                            for row in response["execution"]["tool_calls"]))
        self.assertTrue(state.checkpoint["investigation_request_status"]["answered"])
        self.assertEqual([row["tool"] for row in response["execution"]["tool_calls"]
                          if row["tool"] in {"verify_service_endpoint_scope", "inspect_connected_services"}],
                         ["verify_service_endpoint_scope", "inspect_connected_services"])
        self.assertEqual(planner.contexts[0]["allowed_action_names"], ["INVESTIGATE_KG", "RUN_RECOVERY"])
        self.assertEqual(len([row for row in response["execution"]["tool_calls"]
                              if row["tool"] == "inspect_connected_services"]), 1)
        self.assertEqual(planner.contexts[1]["allowed_action_names"], ["RUN_RECOVERY"])

    def test_safe_incomplete_graph_diagnosis_preserves_current_recovery_results(self):
        interpretation = NoticeInterpretation.model_validate({"events": [{
            "type": "PORT_CLOSURE", "target_port_text": "P-A", "affected_operations": ["DEPARTURE"],
            "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
        }]})
        planner = _PlannerScript([])
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            config = AgentConfig(self.repository.data_dir, ROOT / "config/recovery_policy.json",
                                 Path(temp) / "runs", backend="neo4j", execution_mode="kg_grounded",
                                 max_kg_investigations=1)
            interpreter = _PlannerInterpreter(interpretation, [])
            interpreter._model = planner
            def repository_factory(cfg):
                class FailedInvestigationRepository(JsonMaritimeRepository):
                    def get_connected_services(self, port_id, direction):
                        raise RepositoryQueryError("DB_FAILURE", "injected test failure")
                repository = FailedInvestigationRepository(cfg.dataset_dir)
                repository.backend = "neo4j"  # scripted KG integration fixture, not a live database
                return repository
            agent = MaritimeAgent(config, interpreter, repository_factory=repository_factory)
            state = agent.start_session({"notice": "Port P-A is closed.",
                                         "investigation_request": "Which alternate connection exists?"})
            del agent
            gc.collect()
        response = state.checkpoint["final_response"]
        self.assertEqual(response["status"], "FAILED", str(response.get("summary")) + " " + repr(response.get("events")) + " " + repr(response.get("execution", {}).get("tool_calls"))[-700:])
        self.assertEqual(len(response["recovery"]), 1, repr(response))
        self.assertIn("Phase 4 recovery results", response["summary"])
        self.assertIn("Supplementary KG investigation is incomplete", response["summary"])
        self.assertEqual(state.checkpoint.get("investigation_status"), "INCOMPLETE")

    def test_declined_cost_change_finishes_from_current_phase4_without_planner_or_recovery_rerun(self):
        interpretation = NoticeInterpretation.model_validate({"events": [{
            "type": "SERVICE_SUSPENSION", "target_service_text": "S-AB", "semantics": "DEPARTURE_WINDOW",
            "start_time": "2025-01-01T00:00:00Z", "end_time": "2025-01-10T00:00:00Z",
        }]})
        class DecisionPlanner:
            def __init__(self): self.contexts = []
            def with_structured_output(self, schema, **kwargs):
                outer = self
                class Chain:
                    def invoke(self, messages):
                        context = json.loads(messages[-1].content)
                        outer.contexts.append(context)
                        if "REQUEST_CLARIFICATION" in context["allowed_action_names"]:
                            action = {"action": "REQUEST_CLARIFICATION",
                                      "clarification_field": "max_additional_cost_usd",
                                      "clarification_question": "Revise the limit?",
                                      "clarification_reason": "Phase 4 rejected candidates on cost.",
                                      "evidence_refs": [context["valid_evidence_refs"][1]],
                                      "rationale": "The explicitly supplied limit caused no feasible route."}
                        else:
                            action = {"action": "RUN_RECOVERY",
                                      "rationale": "Use Phase 4 for authoritative recovery."}
                        return {"parsed": action, "raw": _Raw(), "parsing_error": None}
                return Chain()
        planner = DecisionPlanner()
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            config = AgentConfig(self.repository.data_dir, ROOT / "config/recovery_policy.json",
                                 Path(temp) / "runs", backend="neo4j", execution_mode="kg_grounded")
            interpreter = _PlannerInterpreter(interpretation, [])
            interpreter._model = planner
            def repository_factory(cfg):
                repository = JsonMaritimeRepository(cfg.dataset_dir)
                repository.backend = "neo4j"
                return repository
            agent = MaritimeAgent(config, interpreter, repository_factory=repository_factory)
            waiting = agent.start_session({
                "notice": "Service S-AB is suspended during the disruption window.",
                "preferences": {"max_additional_cost_usd": 0},
            })
            self.assertEqual(waiting.status, "WAITING_FOR_USER",
                             repr(waiting.checkpoint.get("errors")) + " trace="
                             + repr(waiting.checkpoint.get("investigation_trace"))[-2400:])
            self.assertEqual(waiting.checkpoint["recovery"][0]["recovery_status"], "NO_FEASIBLE_ROUTE")
            phase4_ref = waiting.checkpoint["phase4_evidence_id"]
            first_calls = len(planner.contexts)
            self.assertEqual(first_calls, 2)
            done = agent.resume_session(waiting.session_id, "No, keep the existing limit.")
            self.assertEqual(done.status, "COMPLETED", done.checkpoint.get("errors"))
            self.assertEqual(len(planner.contexts), first_calls)
            self.assertEqual(str(done.checkpoint["preferences"].as_dict()["max_additional_cost_usd"]), "0")
            self.assertEqual(done.checkpoint["phase4_evidence_id"], phase4_ref)
            self.assertEqual(len(done.checkpoint["recovery"]), 1)
            self.assertIn("preserved additional-cost limit of $0.00", done.checkpoint["final_response"]["summary"])
            self.assertEqual(done.checkpoint["user_decision_history"][-1]["decision"], "DECLINED_CHANGE")
            execution = done.checkpoint["final_response"]["execution"]
            self.assertEqual(sum(call.get("tool") == "phase4" for call in execution["tool_calls"]), 1,
                             repr(execution["tool_calls"]))
            self.assertEqual(execution["model_call"]["calls"][-1]["status"], "NOT_REQUIRED")
            del agent
            gc.collect()

    def test_adaptive_cost_preview_survives_restart_and_requires_confirmation(self):
        interpretation = NoticeInterpretation.model_validate({"events": [{
            "type": "SERVICE_SUSPENSION", "target_service_text": "S-AB", "semantics": "DEPARTURE_WINDOW",
            "start_time": "2025-01-01T00:00:00Z", "end_time": "2025-01-10T00:00:00Z",
        }]})

        class CostPlanner:
            def __init__(self, interruption=None):
                self.interruption = interruption

            def with_structured_output(self, schema, **kwargs):
                interruption = self.interruption
                class Chain:
                    def invoke(self, messages):
                        context = json.loads(messages[-1].content)
                        choice = context["allowed_action_names"][0]
                        if interruption == "before" and choice == "EVALUATE_TRADEOFF":
                            raise SystemExit("Injected interruption")
                        action = {"action": choice, "rationale": "Follow current recovery evidence."}
                        if choice in {"EVALUATE_TRADEOFF", "REQUEST_CLARIFICATION"}:
                            action.update(clarification_field="max_additional_cost_usd",
                                          evidence_refs=[context["phase4_diagnosis"]["evidence_id"]])
                        if choice == "REQUEST_CLARIFICATION":
                            action.update(clarification_question="Revise cost?",
                                          clarification_reason="Validated hypothetical gain.")
                        return {"parsed": action, "raw": _Raw(), "parsing_error": None}
                return Chain()

        def repository_factory(cfg):
            repository = JsonMaritimeRepository(cfg.dataset_dir)
            repository.backend = "neo4j"
            return repository

        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            config = AgentConfig(self.repository.data_dir, ROOT / "config/recovery_policy.json",
                                 Path(temp) / "runs", backend="neo4j", execution_mode="adaptive")

            def new_agent(interruption=None):
                interpreter = _PlannerInterpreter(interpretation, [])
                interpreter._model = CostPlanner(interruption)
                return MaritimeAgent(config, interpreter, repository_factory=repository_factory)

            request = {
                "notice": "Service S-AB is suspended during the disruption window.",
                "preferences": {"max_additional_cost_usd": 0},
            }
            waiting = new_agent().start_session(request)
            self.assertEqual(waiting.status, "WAITING_FOR_USER", waiting.checkpoint.get("errors"))
            self.assertEqual(waiting.checkpoint["recovery"][0]["recovery_status"], "NO_FEASIBLE_ROUTE")
            option, = waiting.checkpoint["final_response"]["recovery_tradeoff_options"]
            self.assertTrue(option["offerable"])
            self.assertEqual(option["outcomes"], {"SHIP-1": "RECOVERED"})
            stale = new_agent().resume_session(waiting.session_id, "OPTION-99-MAX-ADDITIONAL-COST-USD")
            self.assertEqual(stale.status, "WAITING_FOR_USER")
            self.assertEqual(stale.checkpoint["phase4_evidence_id"], waiting.checkpoint["phase4_evidence_id"])
            confirmation = new_agent().resume_session(waiting.session_id, option["option_id"])
            self.assertEqual(confirmation.status, "WAITING_FOR_USER", confirmation.checkpoint.get("errors"))
            self.assertEqual(confirmation.checkpoint["preferences"].as_dict()["max_additional_cost_usd"], "0")
            done = new_agent().resume_session(waiting.session_id, "Confirm")
            self.assertEqual(done.status, "COMPLETED", done.checkpoint.get("errors"))
            self.assertEqual(done.checkpoint["scenario_revision"], 2)
            self.assertEqual(done.checkpoint["recovery"][0]["recovery_status"], "RECOVERED")
            self.assertEqual(done.counters["tradeoff_attempts"], 1)
            self.assertEqual(done.checkpoint["final_response"]["recovery_tradeoff_options"], [])
            other = new_agent().start_session(request)
            other_option, = other.checkpoint["final_response"]["recovery_tradeoff_options"]
            self.assertNotEqual(other_option["option_id"], option["option_id"])
            declined = new_agent().resume_session(other.session_id, "No")
            self.assertEqual(declined.status, "COMPLETED", declined.checkpoint.get("errors"))
            self.assertEqual(declined.checkpoint["phase4_evidence_id"], other.checkpoint["phase4_evidence_id"])
            self.assertEqual(declined.checkpoint["preferences"].as_dict()["max_additional_cost_usd"], "0")
            self.assertEqual(declined.counters["tradeoff_attempts"], 1)
            for interruption, expected_previews in [("before", 0), ("after", 1)]:
                with self.subTest(interruption=interruption):
                    interrupted_agent = new_agent(interruption)
                    thread_config = interrupted_agent._thread_config
                    session_ids = []

                    def capture_session(session_id):
                        session_ids.append(session_id)
                        return thread_config(session_id)

                    interrupted_agent._thread_config = capture_session
                    fault = (patch("src.maritime.agent.workflow.option_question",
                                   side_effect=SystemExit("Injected interruption"))
                             if interruption == "after" else nullcontext())
                    with fault, self.assertRaises(SystemExit):
                        interrupted_agent.start_session(request)
                    session_id, = session_ids
                    inspector = new_agent()
                    interrupted = inspector.inspect_session(session_id)
                    self.assertEqual(interrupted.status, "RUNNING")
                    self.assertEqual(interrupted.counters["tradeoff_attempts"], expected_previews)
                    self.assertEqual(len(interrupted.checkpoint.get("recovery_tradeoff_options", [])),
                                     expected_previews)
                    self.assertEqual(interrupted.checkpoint["recovery"][0]["recovery_status"], "NO_FEASIBLE_ROUTE")
                    uncertain = inspector.mark_uncertain_session(session_id, interrupted.revision)
                    self.assertEqual(uncertain.status, "UNCERTAIN")
                    with self.assertRaises(SessionError):
                        inspector.resume_session(session_id, "Confirm")
                    self.assertEqual(inspector.inspect_session(session_id).counters["tradeoff_attempts"],
                                     expected_previews)

    def test_outbound_investigation_uses_bounded_directional_repository_method(self):
        class BoundedOnly:
            def get_connected_services(self, port_id, direction):
                assert (port_id, direction) == ("P-B", "OUTBOUND")
                return [{"service_id": "S-BC"}]

            def get_outgoing_services(self, port_id):
                raise AssertionError("unbounded repository method must not be used")

        result = inspect_connected(BoundedOnly(), "P-B", "OUTBOUND", {"P-B"})
        self.assertEqual(result["status"], "OK")

    def test_service_payload_is_compact_and_marks_row_limit_truncation(self):
        class LargeServices:
            def get_connected_services(self, port_id, direction):
                return [{"service_id": f"S-{i:03d}", "origin_port_id": "P-A", "destination_port_id": "P-B",
                         "large_modeled_field": "x" * 200} for i in range(101)]

        result = inspect_connected(LargeServices(), "P-B", "OUTBOUND", {"P-B"})
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertLessEqual(len(json.dumps(result["facts"], separators=(",", ":")).encode()), 16_000)
        self.assertNotIn("large_modeled_field", result["facts"][0])
        self.assertEqual(len(result["facts"]), 100)

    def test_route_failures_keep_typed_status_and_object_fact_shape(self):
        class MissingShipment:
            def get_shipment(self, shipment_id):
                raise UnknownEntityError("missing")

        class FailedShipment:
            def get_shipment(self, shipment_id):
                raise RepositoryQueryError("offline", failure_kind="DATABASE_FAILURE")

        missing = inspect_route(MissingShipment(), "SHIP-1", {"SHIP-1"})
        failed = inspect_route(FailedShipment(), "SHIP-1", {"SHIP-1"})
        self.assertEqual(missing["status"], "UNKNOWN_ENTITY")
        self.assertEqual(failed["status"], "DATABASE_FAILURE")
        self.assertIsInstance(failed["facts"], dict)

    def test_action_arguments_and_duplicate_fingerprint_are_canonical(self):
        action = InvestigationAction.model_validate({
            "action": "INVESTIGATE_KG", "tool_name": "inspect_shipment_route",
            "shipment_id": "SHIP-1", "rationale": "Read the affected route."})
        validate_action_arguments(action)
        self.assertEqual(action_fingerprint(action), '["inspect_shipment_route","SHIP-1",null,null]')
        incompatible = action.model_copy(update={"port_id": "P-B"})
        with self.assertRaises(ValueError):
            validate_action_arguments(incompatible)

    def test_clarification_action_requires_target_and_routes_to_existing_session_flow(self):
        action = InvestigationAction.model_validate({
            "action": "REQUEST_CLARIFICATION", "clarification_field": "latest_arrival",
            "clarification_question": "Would you like to revise your arrival deadline?",
            "clarification_reason": "Phase 4 found no route within the stated deadline.",
            "evidence_refs": ["phase4"], "rationale": "A user decision is required."})
        validate_action_arguments(action)
        with self.assertRaises(ValueError):
            validate_action_arguments(action.model_copy(update={"port_id": "P-B"}))
        self.assertEqual(_after_diagnosis({"errors": [], "investigation_status": "CLARIFICATION_REQUIRED",
                                           "unresolved_fields": [{"field": "preferences.latest_arrival"}]}),
                         "save_clarification")

    def test_clarification_relevance_requires_matching_phase4_preference_failure(self):
        recovery = [SimpleNamespace(shipment_id="SHIP-1", search_diagnostics={
            "rejected_candidates": [
                {"stage": "MANDATORY", "failure_reasons": ["HARD_DEADLINE"]},
                {"stage": "REQUEST_PREFERENCES", "failure_reasons": ["REQUEST_LATEST_ARRIVAL"]},
            ]}), SimpleNamespace(shipment_id="SHIP-2", search_diagnostics={
                "rejected_candidates": [{"stage": "REQUEST_PREFERENCES",
                                         "failure_reasons": ["MAX_ADDITIONAL_MODELED_COST"]}]})]
        self.assertEqual(_relevant_recovery_constraints(recovery), {
            "latest_arrival": [{"shipment_id": "SHIP-1", "constraint_failure": "REQUEST_LATEST_ARRIVAL"}],
            "max_additional_cost_usd": [{"shipment_id": "SHIP-2",
                                         "constraint_failure": "MAX_ADDITIONAL_MODELED_COST"}],
        })
        self.assertTrue(_declines_user_decision("No, keep the current limit."))
        self.assertTrue(_declines_user_decision("Leave the limit unchanged"))
        self.assertFalse(_declines_user_decision("Yes, revise the limit."))

    def test_effective_explicit_constraint_remains_user_owned_for_clarification(self):
        state = {"explicit_preference_fields": [], "interpretation": None,
                 "preferences": SimpleNamespace(latest_arrival=None, max_additional_cost_usd=0)}
        self.assertEqual(_user_owned_constraint_fields(state), {"max_additional_cost_usd"})

    def test_material_mandatory_constraint_blocks_complete_until_user_decides(self):
        self.assertEqual(_post_recovery_action_names(
            request_unresolved=False, relevant_constraints={"max_additional_cost_usd"},
            outcome_gap=True, targets_available=True, investigation_available=True, cohort_complete=True,
        ), ["REQUEST_CLARIFICATION"])
        self.assertEqual(_post_recovery_action_names(
            request_unresolved=False, relevant_constraints=set(), outcome_gap=False,
            targets_available=False, investigation_available=False, cohort_complete=True,
        ), ["COMPLETE"])

    def test_expanded_search_is_available_only_for_observed_search_limit(self):
        self.assertIn("EXPAND_SEARCH", _post_recovery_action_names(
            request_unresolved=False, relevant_constraints=set(), outcome_gap=True,
            targets_available=False, investigation_available=False, cohort_complete=True,
            search_limit_observed=True, search_expansion_available=True,
        ))
        self.assertNotIn("EXPAND_SEARCH", _post_recovery_action_names(
            request_unresolved=False, relevant_constraints=set(), outcome_gap=True,
            targets_available=False, investigation_available=False, cohort_complete=True,
            search_limit_observed=False, search_expansion_available=False,
        ))
        constrained = _post_recovery_action_names(
            request_unresolved=False, relevant_constraints={"latest_arrival"}, outcome_gap=True,
            targets_available=False, investigation_available=False, cohort_complete=False,
            search_limit_observed=True, search_expansion_available=True,
        )
        self.assertEqual(constrained, ["EXPAND_SEARCH", "REQUEST_CLARIFICATION", "STOP_INCOMPLETE"])
        exhausted = _post_recovery_action_names(
            request_unresolved=False, relevant_constraints=set(), outcome_gap=True,
            targets_available=True, investigation_available=True, cohort_complete=True,
            search_limit_observed=True, search_expansion_available=False,
        )
        self.assertEqual(exhausted, ["STOP_INCOMPLETE"])

    def test_no_reroute_required_is_not_a_recovery_gap_but_search_limits_are(self):
        satisfied = [SimpleNamespace(recovery_status="NO_REROUTE_REQUIRED",
                                     search_completeness_status="EXHAUSTIVE_WITHIN_DECLARED_SCOPE"),
                     SimpleNamespace(recovery_status="RECOVERED",
                                     search_completeness_status="EXHAUSTIVE_WITHIN_DECLARED_SCOPE")]
        self.assertFalse(_has_unresolved_recovery_outcome(satisfied))
        satisfied[0].search_completeness_status = "SEARCH_LIMIT_REACHED"
        self.assertTrue(_has_unresolved_recovery_outcome(satisfied))

    def test_extended_profile_allows_partial_caps_and_rejects_full_or_invalid_caps(self):
        partial = {"max_expansions": 40000, "max_candidates": 2000, "max_labels_per_port": 1000}
        extended, reason = _extended_search_policy(partial)
        self.assertIsNone(reason)
        self.assertEqual(extended, {"max_expansions": 40000, "max_candidates": 4000,
                                    "max_labels_per_port": 2000})
        self.assertIsNone(_extended_search_policy({
            "max_expansions": 40000, "max_candidates": 4000, "max_labels_per_port": 2000})[0])
        self.assertIsNone(_extended_search_policy({
            "max_expansions": 40001, "max_candidates": 1, "max_labels_per_port": 1})[0])

    def test_incomplete_diagnosis_preserves_search_exhaustion_reason(self):
        recovery = [SimpleNamespace(search_completeness_status="SEARCH_LIMIT_REACHED")]
        self.assertEqual(_incomplete_investigation_code(recovery, {}, [], {}), "SEARCH_LIMIT_REACHED")

    def test_recovery_diagnosis_keeps_bounded_search_distinct_from_scoped_nonfeasibility(self):
        rows = [SimpleNamespace(shipment_id="SHIP-LIMIT", recovery_status="SEARCH_LIMIT_REACHED",
                                search_completeness_status="SEARCH_LIMIT_REACHED"),
                SimpleNamespace(shipment_id="SHIP-NONE", recovery_status="NO_FEASIBLE_ROUTE",
                                search_completeness_status="EXHAUSTIVE_WITHIN_DECLARED_SCOPE")]
        diagnosis = _recovery_diagnosis(rows, "phase4-current")
        self.assertEqual(diagnosis["classification"], "BOUNDED_SEARCH_INCOMPLETE")
        self.assertEqual(diagnosis["search_limit_shipment_ids"], ["SHIP-LIMIT"])
        self.assertEqual(diagnosis["scoped_nonfeasibility_shipment_ids"], ["SHIP-NONE"])
        self.assertTrue(diagnosis["actionable_search_expansion"])

    def test_expand_search_action_is_closed_and_argument_free(self):
        action = InvestigationAction.model_validate({
            "action": "EXPAND_SEARCH", "evidence_refs": ["phase4-current"],
            "rationale": "Phase 4 explicitly reports a bounded search limit."})
        validate_action_arguments(action)
        with self.assertRaises(Exception):
            InvestigationAction.model_validate({"action": "EXPAND_SEARCH", "profile": "CUSTOM",
                                                "rationale": "No arbitrary profile."})

    def test_adaptive_mode_runs_evidence_gated_extended_phase4_profile(self):
        interpretation = NoticeInterpretation.model_validate({
            "events": [{"type": "SERVICE_SUSPENSION", "target_service_text": "S-AB",
                        "semantics": "DEPARTURE_WINDOW", "start_time": "2025-01-02T00:00:00Z",
                        "end_time": "2025-01-02T12:00:00Z"}],
        })
        planner = _PlannerScript([
            lambda context: {"action": "STOP_INCOMPLETE", "evidence_refs": [
                context["phase4_diagnosis"]["evidence_id"]],
                "rationale": "The batch extension appears to have no per-shipment target."},
            lambda context: {"action": "EXPAND_SEARCH", "evidence_refs": [
                context["phase4_diagnosis"]["evidence_id"]],
                "rationale": "The current Phase 4 outcome reports a bounded search limit."},
        ])
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            policy_path = Path(temp) / "policy.json"
            policy = json.loads((ROOT / "config/recovery_policy.json").read_text(encoding="utf-8"))
            policy["max_expansions"] = 1
            policy_path.write_text(json.dumps(policy), encoding="utf-8")
            interpreter = _PlannerInterpreter(interpretation, [])
            interpreter._model = planner
            def repository_factory(cfg):
                repository = JsonMaritimeRepository(cfg.dataset_dir)
                repository.backend = "neo4j"
                return repository
            config = AgentConfig(self.repository.data_dir, policy_path, Path(temp) / "runs",
                                 backend="neo4j", execution_mode="adaptive")
            agent = MaritimeAgent(config, interpreter, repository_factory=repository_factory)
            response = agent.run({"notice": "S-AB is suspended for departures during the stated window."})
            trace_ref = next(ref for ref in response.evidence_refs
                             if ref.relative_path.endswith("investigation/post-recovery-trace.json"))
            trace_path = Path(temp) / "runs" / response.execution.run_id / trace_ref.relative_path
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
        expansion = next(row for row in trace["decision_trace"] if row.get("action") == "EXPAND_SEARCH")
        rejected_stop = next(row for row in trace["decision_trace"]
                             if row.get("admission") == "REJECTED_PREMATURE_STOP_SAFE_EXPANSION_AVAILABLE")
        self.assertTrue(rejected_stop["evidence_refs"])
        self.assertEqual(expansion["profile"], "EXTENDED_BOUNDED")
        self.assertEqual(expansion["effective_limits"]["max_expansions"], 2)
        self.assertTrue(expansion.get("result_evidence_id"), trace.get("diagnostic_traceback", repr(expansion)))
        self.assertEqual(planner.contexts[-1]["recovery_profile"], "EXTENDED_BOUNDED")
        self.assertEqual(planner.contexts[-1]["phase4_relevant_user_constraints"], {})
        self.assertEqual(planner.contexts[-1]["scenario_revision"], 1)

    def test_action_schema_rejects_unregistered_tool_and_extra_fields(self):
        with self.assertRaises(Exception):
            InvestigationAction.model_validate({"action": "INVESTIGATE_KG", "tool_name": "run_cypher",
                                                "rationale": "bad"})
        with self.assertRaises(Exception):
            InvestigationAction.model_validate({"action": "RUN_RECOVERY", "rationale": "ok", "cypher": "MATCH"})

    def test_clarification_only_schema_hides_tool_arguments_and_rejects_them(self):
        model = _Model([{"action": "REQUEST_CLARIFICATION", "clarification_field": "max_additional_cost_usd",
                         "clarification_question": "Revise the limit?", "clarification_reason": "Phase 4 evidence.",
                         "evidence_refs": ["phase4-ref"], "rationale": "Ask about the relevant constraint."}])
        planner = InvestigationPlanner(model)
        action, telemetry = planner.choose({
            "allowed_action_names": ["REQUEST_CLARIFICATION"],
            "allowed_tool_targets": [{"tool_name": "inspect_shipment_route", "shipment_id": "SHIP-1"}],
            "allowed_shipment_ids": ["SHIP-1"], "allowed_port_ids": ["P-A"],
        })
        schema = model.schemas[0].model_json_schema()
        self.assertEqual(action.action, "REQUEST_CLARIFICATION")
        self.assertEqual(schema["properties"]["tool_name"]["type"], "null")
        context = json.loads(model.chain.contexts[0])
        self.assertEqual(context["allowed_tool_targets"], [])
        self.assertEqual(context["allowed_shipment_ids"], [])
        self.assertEqual(telemetry["tool_target_signature"], [])

    def test_noninvestigation_action_repair_drops_only_irrelevant_tool_arguments(self):
        class RawWithTarget(_Raw):
            tool_calls = [{"name": "planner", "args": {
                "action": "REQUEST_CLARIFICATION", "shipment_id": "SHIP-1",
                "clarification_field": "max_additional_cost_usd",
                "clarification_question": "Revise the limit?",
                "clarification_reason": "Phase 4 evidence shows the limit is binding.",
                "evidence_refs": ["phase4-ref"], "rationale": "Ask before changing it.",
            }}]
        class BrokenSchemaModel:
            def with_structured_output(self, schema, **kwargs):
                class Chain:
                    def invoke(self, messages):
                        return {"parsed": None, "raw": RawWithTarget(), "parsing_error": ValueError("invalid args")}
                return Chain()
        action, telemetry = InvestigationPlanner(BrokenSchemaModel()).choose({
            "allowed_action_names": ["REQUEST_CLARIFICATION"],
            "allowed_tool_targets": [{"tool_name": "inspect_shipment_route", "shipment_id": "SHIP-1"}],
            "allowed_shipment_ids": ["SHIP-1"], "allowed_port_ids": [],
        })
        self.assertEqual(action.action, "REQUEST_CLARIFICATION")
        self.assertEqual(telemetry["disposition"], "SCHEMA_REPAIRED_IGNORED_TOOL_ARGUMENTS")
        self.assertEqual(telemetry["schema_repair"]["dropped_irrelevant_fields"], ["shipment_id"])

    def test_tradeoff_schema_ignores_premature_question_text_from_live_capture(self):
        raw = SimpleNamespace(tool_calls=[{"args": {
            "action": "EVALUATE_TRADEOFF", "clarification_field": "latest_arrival",
            "clarification_question": "Revise the deadline?", "clarification_reason": "It is binding.",
            "evidence_refs": ["current-phase4"], "rationale": "Evaluate the current rejection.",
        }}], response_metadata={}, usage_metadata=None)

        class Model:
            def with_structured_output(self, *args, **kwargs):
                return SimpleNamespace(invoke=lambda messages: {
                    "raw": raw, "parsed": None, "parsing_error": ValueError("Unexpected question text"),
                })

        action, telemetry = InvestigationPlanner(Model()).choose({"allowed_action_names": ["EVALUATE_TRADEOFF"]})
        validate_action_arguments(action)
        self.assertEqual(action.clarification_field, "latest_arrival")
        self.assertEqual(action.evidence_refs, ["current-phase4"])
        self.assertEqual(telemetry["schema_repair"]["dropped_irrelevant_fields"],
                         ["clarification_question", "clarification_reason"])

    def test_grounded_stale_argument_reaches_deterministic_action_validation(self):
        model = _Model([{"action": "COMPLETE", "shipment_id": "SHIP-1",
                         "rationale": "Complete after recovery."}])
        with self.assertRaises(PlannerInvocationError) as raised:
            InvestigationPlanner(model).choose({
            "allowed_action_names": ["COMPLETE"], "allowed_tool_targets": [],
            "allowed_shipment_ids": ["SHIP-1"], "allowed_port_ids": [],
            })
        self.assertEqual(raised.exception.telemetry["disposition"], "SCHEMA_INVALID")

    def test_planner_recovery_projection_is_compact_and_keeps_shipment_statuses(self):
        rows = [SimpleNamespace(shipment_id=f"SHIP-{index:03d}", recovery_status="NO_FEASIBLE_ROUTE",
                                search_completeness_status="EXHAUSTIVE_WITHIN_DECLARED_SCOPE",
                                reason_code="DEADLINE_OR_COST", decision="A" * 1000,
                                missing_information=["large diagnostics"] * 20)
                for index in range(92)]
        compact = _compact_phase4_outcomes(rows)
        self.assertEqual(len(compact), 92)
        self.assertEqual(compact[0]["shipment_id"], "SHIP-000")
        self.assertNotIn("missing_information", compact[0])
        self.assertLess(len(json.dumps(compact, separators=(",", ":")).encode()), 10_000)
        scope = {"affected_shipments": [{"shipment_id": row.shipment_id, "plan_id": "PLAN-" + row.shipment_id,
                                         "directly_affected": True, "indirectly_affected": False}
                                        for row in rows],
                 "allowed_ports": [{"port_id": "P-A", "relevance": ["confirmed target"]}]}
        planner_scope = _planner_scope_context(scope)
        self.assertNotIn("affected_shipments", planner_scope)

    def test_planner_choice_changes_with_observations_and_keeps_telemetry(self):
        model = _Model([
            {"action": "INVESTIGATE_KG", "tool_name": "inspect_connected_services",
             "port_id": "P-B", "direction": "OUTBOUND", "rationale": "Check the transfer port."},
            {"action": "RUN_RECOVERY", "rationale": "The observed service facts are sufficient for authoritative recovery."},
        ])
        planner = InvestigationPlanner(model)
        first, telemetry = planner.choose({"observations": [], "allowed_action_names": ["INVESTIGATE_KG", "RUN_RECOVERY"],
                                           "allowed_tool_targets": [{"tool_name": "inspect_connected_services",
                                                                     "port_id": "P-B", "direction": "OUTBOUND"}]})
        second, _ = planner.choose({"observations": [{"observation_id": "obs-0001", "status": "EMPTY"}],
                                    "allowed_action_names": ["RUN_RECOVERY"]})
        self.assertEqual(first.action, "INVESTIGATE_KG")
        self.assertEqual(second.action, "RUN_RECOVERY")
        self.assertEqual(telemetry["actual_model"], "test-model")
        self.assertNotEqual(model.chain.contexts[0], model.chain.contexts[1])
        self.assertEqual(model.schemas[0].model_json_schema()["properties"]["action"]["enum"],
                         ["INVESTIGATE_KG", "RUN_RECOVERY"])
        self.assertEqual(model.schemas[1].model_json_schema()["properties"]["action"],
                         {"const": "RUN_RECOVERY", "title": "Action", "type": "string"})

    def test_large_recovery_context_keeps_all_ids_under_planner_limit(self):
        model = _Model([{"action": "COMPLETE", "shipment_id": "SHIP-091",
                         "rationale": "The affected cohort has Phase 4 outcomes."}])
        context = {
            "allowed_action_names": ["COMPLETE"], "allowed_tool_targets": [],
            "allowed_shipment_ids": [f"SHIP-{index:03d}" for index in range(92)],
            "allowed_port_ids": [f"PORT-{index:03d}" for index in range(30)],
            "phase4_outcomes": [{"shipment_id": f"SHIP-{index:03d}", "recovery_status": "NO_FEASIBLE_ROUTE"}
                                for index in range(92)],
            "phase3": {"affected_shipments": 92,
                       "shipment_ids": [f"SHIP-{index:03d}" for index in range(92)]},
        }
        with self.assertRaises(PlannerInvocationError) as raised:
            InvestigationPlanner(model).choose(context)
        self.assertEqual(raised.exception.telemetry["disposition"], "SCHEMA_INVALID")

    def test_explicit_graph_question_is_separate_planner_context(self):
        model = _Model([{"action": "COMPLETE", "rationale": "The graph question was answered."}])
        planner = InvestigationPlanner(model)
        planner.choose({"current_user_intent": "Which service connects these ports?",
                        "explicit_investigation_request": "Which service connects these ports?"})
        self.assertEqual(json.loads(model.chain.contexts[0])["explicit_investigation_request"],
                         "Which service connects these ports?")
        self.assertIn("investigation_request_status", PLANNER_PROMPT)
        scope = {"allowed_port_ids": ["P-A"], "allowed_shipment_ids": ["SHIP-1"],
                 "affected_service_contexts": [{"service_id": "S-DISRUPTED"}]}
        request = "Which alternate connection supports the itinerary?"
        failed = {"observation_id": "obs-fail", "tool_name": "inspect_connected_services",
                  "scope": {"port_id": "P-A", "direction": "OUTBOUND"}, "status": "DATABASE_FAILURE",
                  "completeness": "UNKNOWN", "facts": [{"service_id": "S-OTHER"}]}
        unrelated = {**failed, "observation_id": "obs-unrelated", "scope": {"port_id": "P-X"},
                     "status": "OK", "completeness": "COMPLETE_WITHIN_QUERY_SCOPE"}
        truncated = {**failed, "observation_id": "obs-truncated", "status": "INCOMPLETE",
                     "completeness": "TRUNCATED"}
        relevant = {**failed, "observation_id": "obs-relevant", "status": "OK",
                    "completeness": "COMPLETE_WITHIN_QUERY_SCOPE"}
        self.assertFalse(_investigation_request_assessment(request, [failed], scope)["answered"])
        self.assertFalse(_investigation_request_assessment(request, [unrelated], scope)["answered"])
        self.assertFalse(_investigation_request_assessment(request, [truncated], scope)["answered"])
        self.assertTrue(_investigation_request_assessment(request, [relevant], scope)["answered"])
        self.assertTrue(_investigation_request_assessment(None, [], scope)["answered"])

    def test_langgraph_routes_to_planner_before_and_after_phase4(self):
        state = {"errors": [], "affected_shipment_ids": ["SHIP-1"], "execution_mode": "kg_grounded"}
        self.assertEqual(_after_impact(state), "investigate_kg")
        self.assertEqual(_after_recovery(state), "diagnose_recovery")
        state["execution_mode"] = "deterministic"
        self.assertEqual(_after_impact(state), "compute_recovery")
        self.assertEqual(_after_recovery(state), "finalize_response")

    def test_followup_planner_context_drops_raw_provider_telemetry(self):
        summaries = _planner_action_summaries([{
            "action_id": "plan-01", "action": "INVESTIGATE_KG", "tool_name": "inspect_shipment_route",
            "shipment_id": "SHIP-1", "rationale": "route context", "observation_id": "obs-1",
            "telemetry": {"raw_response": {"large": "provider payload"}},
        }])
        self.assertNotIn("telemetry", summaries[0])
        self.assertNotIn("rationale", summaries[0])
        self.assertEqual(summaries[0]["observation_id"], "obs-1")

    def test_observation_context_keeps_route_facts_bounded(self):
        observation = {"observation_id": "obs-1", "tool_name": "inspect_connected_services",
                       "status": "INCOMPLETE", "completeness": "TRUNCATED", "scope": {"port_id": "P-B"},
                       "facts": [{"service_id": f"S-{i}", "origin_port_id": "P-B",
                                  "destination_port_id": f"P-{i}", "source_reference": "large" * 100}
                                 for i in range(100)],
                       "limits": {"truncated": True}}
        compact = _planner_observation_summaries([observation])[0]
        self.assertEqual(len(compact["facts"]), 24)
        self.assertTrue(compact["limits"]["truncated"])
        self.assertNotIn("source_reference", compact["facts"][0])


if __name__ == "__main__":
    unittest.main()
