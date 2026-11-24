import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maritime.neo4j_benchmark import (  # noqa: E402
    BenchmarkInputError, _expected_graph, _guard_target, canonical_node_properties,
    leg_properties, load_inputs,
)
from maritime.supplier import locate_csv  # noqa: E402


class Neo4jBenchmarkTests(unittest.TestCase):
    def test_canonical_properties_preserve_scalar_types_and_encode_nested_values(self):
        props = canonical_node_properties({"service_id": "S1", "frequency": 7.0,
                                           "enabled": False, "tags": ["a", "b"],
                                           "metadata": {"x": 1}, "optional": None}, "service_id")
        self.assertEqual(props["id"], "S1")
        self.assertIs(type(props["frequency"]), float)
        self.assertIs(type(props["enabled"]), bool)
        self.assertEqual(props["tags"], ["a", "b"])
        self.assertEqual(json.loads(props["metadata_json"]), {"x": 1})
        self.assertNotIn("optional", props)
        self.assertEqual(json.loads(props["canonical_json"])["optional"], None)

    def test_planned_leg_has_schedule_cost_transfer_and_order_fields(self):
        props = leg_properties("P1", 2, {"service_id": "S1", "origin_port_id": "A",
                                         "destination_port_id": "B", "planned_departure": 3.0,
                                         "planned_arrival": 5.5, "min_transfer_hours": 12.0,
                                         "modeled_cost_usd": 8.25})
        self.assertEqual((props["id"], props["sequence"], props["service_id"]), ("P1:L2", 2, "S1"))
        self.assertEqual((props["depart_day"], props["arrive_day"], props["cost_usd"]), (3.0, 5.5, 8.25))
        self.assertEqual(props["min_transfer_hours"], 12.0)

    def test_target_guard_rejects_development_and_remote_endpoints(self):
        for uri in ("bolt://127.0.0.1:7687", "bolt://example.com:7688", "http://127.0.0.1:7688"):
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                _guard_target(uri, "neo4j")
        with self.assertRaises(ValueError):
            _guard_target("bolt://127.0.0.1:7688", "system")

    def test_frozen_inputs_and_expected_graph_are_complete(self):
        data_dir = ROOT / "data/builds/research_1500"
        source = locate_csv(ROOT)
        try:
            inputs = load_inputs(data_dir, source)
        except FileNotFoundError as exc:
            self.skipTest(f"authorized AlMahri source CSV unavailable: {exc}")
        graph = _expected_graph(inputs)
        self.assertEqual(graph["counts"]["Port"], 6779)
        self.assertEqual(graph["counts"]["ServiceLeg"], 122)
        self.assertEqual(graph["counts"]["Shipment"], 1500)
        self.assertEqual(graph["counts"]["RoutePlan"], 1500)
        self.assertEqual(graph["counts"]["PlannedLeg"], 2936)
        self.assertEqual(graph["relationship_counts"]["suppliesTo"], 16640)
        self.assertEqual(graph["relationship_counts"]["USES_SERVICE"], 2936)

    def test_changed_canonical_file_hash_is_rejected(self):
        data_dir = ROOT / "data/builds/research_1500"
        source = locate_csv(ROOT)
        try:
            with tempfile.TemporaryDirectory() as temp:
                copied = Path(temp)
                for name in ("dataset_manifest.json", "ports.json", "services.json", "shipments.json", "route_plans.json"):
                    shutil.copy2(data_dir / name, copied / name)
                with (copied / "ports.json").open("a", encoding="utf-8") as stream:
                    stream.write(" ")
                with self.assertRaisesRegex(BenchmarkInputError, "hashes"):
                    load_inputs(copied, source)
        except FileNotFoundError as exc:
            self.skipTest(f"authorized AlMahri source CSV unavailable: {exc}")


if __name__ == "__main__":
    unittest.main()
