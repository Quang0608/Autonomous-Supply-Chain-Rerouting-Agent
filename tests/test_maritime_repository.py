import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from src.maritime.repository import (MaritimeRepositoryError, Neo4jMaritimeRepository,
                                     open_maritime_repository)
from src.maritime.neo4j_benchmark import load_inputs
from src.maritime.supplier import locate_csv

ROOT = Path(__file__).resolve().parents[1]


class RepositoryNormalizationTests(unittest.TestCase):
    def test_required_canonical_record_fails_closed_when_missing_or_invalid(self):
        for value in (None, "", "not-json", "[]"):
            with self.subTest(value=value), self.assertRaises(MaritimeRepositoryError):
                Neo4jMaritimeRepository._decode_record(value, "ServiceLeg")

    def test_ordered_plan_preserves_leg_sequence_and_rejects_gaps(self):
        leg1 = {"leg_id": "P:L1", "service_id": "S-A", "planned_departure": 1.0}
        leg2 = {"leg_id": "P:L2", "service_id": "S-B", "planned_departure": 2.0}
        plan = {"route_plan_id": "P", "ordered_legs": [leg1, leg2]}
        rows = [{"sequence": 1, "canonical_json": json.dumps(leg1)},
                {"sequence": 2, "canonical_json": json.dumps(leg2)}]
        self.assertEqual(Neo4jMaritimeRepository._ordered_plan(json.dumps(plan), rows)["ordered_legs"],
                         [leg1, leg2])
        with self.assertRaisesRegex(MaritimeRepositoryError, "gap"):
            Neo4jMaritimeRepository._ordered_plan(json.dumps(plan), [rows[1]])

    def test_outgoing_query_preserves_parallel_directed_services_in_order(self):
        repo = Neo4jMaritimeRepository.__new__(Neo4jMaritimeRepository)
        repo._outgoing_cache = {}
        queries = []
        def run(query, **parameters):
            queries.append(query)
            return [
            {"record": json.dumps({"service_id": "S-1", "origin_port_id": "A", "destination_port_id": "B"})},
            {"record": json.dumps({"service_id": "S-2", "origin_port_id": "A", "destination_port_id": "B"})},
            ]
        repo._run = run
        services = repo.get_outgoing_services("A")
        self.assertEqual([row["service_id"] for row in services], ["S-1", "S-2"])
        self.assertIn("ORDER BY s.id", queries[0])
        self.assertIn("DEPARTS_FROM", queries[0])

    def test_direction_mismatch_fails_closed(self):
        repo = Neo4jMaritimeRepository.__new__(Neo4jMaritimeRepository)
        repo._outgoing_cache = {}
        repo._run = lambda query, **parameters: [
            {"record": json.dumps({"service_id": "S-1", "origin_port_id": "X", "destination_port_id": "A"})}
        ]
        with self.assertRaisesRegex(MaritimeRepositoryError, "direction mismatch"):
            repo.get_outgoing_services("A")

    def test_neo4j_error_does_not_silently_fall_back_to_json(self):
        with patch.object(Neo4jMaritimeRepository, "connect", side_effect=MaritimeRepositoryError("offline")) as connect:
            with self.assertRaisesRegex(MaritimeRepositoryError, "offline"):
                open_maritime_repository("neo4j", ROOT / "data/builds/research_1500")
            connect.assert_called_once()

    def test_wrong_benchmark_identity_is_rejected_before_connect(self):
        data_dir = ROOT / "data/builds/research_1500"
        inputs = load_inputs(data_dir, locate_csv(ROOT))
        report_path = ROOT / "data/benchmark-results/neo4j_research_1500_parity.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(MaritimeRepositoryError, "target differs"):
            Neo4jMaritimeRepository._validate_parity_report(
                report, inputs, "bolt://127.0.0.1:7687", "neo4j")

    def test_unavailable_neo4j_fails_closed_without_json_fallback(self):
        graph_database = Mock()
        graph_database.driver.side_effect = OSError("connection refused")
        fake_neo4j = Mock(GraphDatabase=graph_database)
        env = {"NEO4J_BENCHMARK_PASSWORD": "test-password"}
        with patch.dict(sys.modules, {"neo4j": fake_neo4j}), patch.dict(os.environ, env, clear=False):
            with self.assertRaisesRegex(MaritimeRepositoryError, "connection refused"):
                open_maritime_repository("neo4j", ROOT / "data/builds/research_1500")
        graph_database.driver.assert_called_once()


if __name__ == "__main__":
    unittest.main()
