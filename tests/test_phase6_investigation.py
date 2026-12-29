import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from src.maritime.agent.investigation import (
    PLANNER_PROMPT, InvestigationAction, InvestigationPlanner, action_fingerprint, inspect_connected, inspect_route,
    validate_action_arguments,
)
from src.maritime.agent.models import AgentRequest
from src.maritime.agent.workflow import (
    _after_diagnosis, _after_impact, _after_recovery, _planner_action_summaries,
    _declines_user_decision, _explicit_investigation_needs_observation, _relevant_recovery_constraints,
    _planner_observation_summaries,
)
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

    def with_structured_output(self, schema, **kwargs):
        assert schema is InvestigationAction
        return self.chain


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

    def test_outbound_investigation_uses_bounded_directional_repository_method(self):
        class BoundedOnly:
            def get_connected_services(self, port_id, direction):
                assert (port_id, direction) == ("P-B", "OUTBOUND")
                return [{"service_id": "S-BC"}]

            def get_outgoing_services(self, port_id):
                raise AssertionError("unbounded repository method must not be used")

        result = inspect_connected(BoundedOnly(), "P-B", "OUTBOUND", {"P-B"})
        self.assertEqual(result["status"], "OK")

    def test_service_payload_limit_is_checked_after_provenance_annotations(self):
        class LargeServices:
            def get_connected_services(self, port_id, direction):
                return [{"service_id": f"S-{i:03d}", "large_modeled_field": "x" * 200}
                        for i in range(100)]

        result = inspect_connected(LargeServices(), "P-B", "OUTBOUND", {"P-B"})
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertLessEqual(len(json.dumps(result["facts"], separators=(",", ":")).encode()), 16_000)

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

    def test_action_schema_rejects_unregistered_tool_and_extra_fields(self):
        with self.assertRaises(Exception):
            InvestigationAction.model_validate({"action": "INVESTIGATE_KG", "tool_name": "run_cypher",
                                                "rationale": "bad"})
        with self.assertRaises(Exception):
            InvestigationAction.model_validate({"action": "RUN_RECOVERY", "rationale": "ok", "cypher": "MATCH"})

    def test_planner_choice_changes_with_observations_and_keeps_telemetry(self):
        model = _Model([
            {"action": "INVESTIGATE_KG", "tool_name": "inspect_connected_services",
             "port_id": "P-B", "direction": "OUTBOUND", "rationale": "Check the transfer port."},
            {"action": "RUN_RECOVERY", "rationale": "The observed service facts are sufficient for authoritative recovery."},
        ])
        planner = InvestigationPlanner(model)
        first, telemetry = planner.choose({"observations": []})
        second, _ = planner.choose({"observations": [{"observation_id": "obs-0001", "status": "EMPTY"}]})
        self.assertEqual(first.action, "INVESTIGATE_KG")
        self.assertEqual(second.action, "RUN_RECOVERY")
        self.assertEqual(telemetry["actual_model"], "test-model")
        self.assertNotEqual(model.chain.contexts[0], model.chain.contexts[1])

    def test_explicit_graph_question_is_separate_planner_context(self):
        model = _Model([{"action": "COMPLETE", "rationale": "The graph question was answered."}])
        planner = InvestigationPlanner(model)
        planner.choose({"current_user_intent": "Which service connects these ports?",
                        "explicit_investigation_request": "Which service connects these ports?"})
        self.assertEqual(json.loads(model.chain.contexts[0])["explicit_investigation_request"],
                         "Which service connects these ports?")
        self.assertIn("explicit_investigation_request", PLANNER_PROMPT)
        self.assertIn("when no allowed port", PLANNER_PROMPT)
        self.assertTrue(_explicit_investigation_needs_observation("Which service is connected?", []))
        self.assertFalse(_explicit_investigation_needs_observation(
            "Which service is connected?", [{"observation_id": "obs-1"}]))
        self.assertFalse(_explicit_investigation_needs_observation(None, []))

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
