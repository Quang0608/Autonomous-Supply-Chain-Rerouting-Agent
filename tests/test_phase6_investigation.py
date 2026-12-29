import json
from pathlib import Path
import unittest

from src.maritime.agent.investigation import (
    InvestigationAction, InvestigationPlanner, inspect_connected, inspect_route,
)
from src.maritime.agent.models import AgentRequest
from src.maritime.agent.workflow import (
    _after_impact, _after_recovery, _planner_action_summaries, _planner_observation_summaries,
)
from src.maritime.repository import JsonMaritimeRepository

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
