import json
import math
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
import unittest

from src.maritime.phase3 import load_json
from src.maritime.phase4 import recover_ranked
from src.maritime.recovery_preferences import MAX_TOP_K, RecoveryPreferences

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/phase4/minimal"
POLICY = ROOT / "config/recovery_policy.json"
EPOCH = datetime(2025, 1, 1, tzinfo=timezone.utc)


def parse_day(timestamp):
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return (parsed - EPOCH).total_seconds() / 86400


def disrupted():
    return {"schema_version": "1.0", "scenario_id": "ranked-dynamic-test", "events": [{
        "event_id": "suspend-original", "type": "SERVICE_SUSPENSION", "target_service_id": "S-AB",
        "start_time": "2025-01-02T00:00:00Z", "end_time": "2025-01-02T12:00:00Z",
        "semantics": "DEPARTURE_WINDOW",
    }]}


def independent_exhaustive_oracle(services, start_port, destination, ready_day, deadline_day, objective):
    """Small test-only full enumeration; does not call production search/ranking code."""
    adjacency = {}
    for item in services:
        adjacency.setdefault(item["origin_port_id"], []).append(item)
    for rows in adjacency.values():
        rows.sort(key=lambda item: item["service_id"])
    found = []

    def visit(port, ready, route, seen, cost):
        if port == destination:
            found.append({"service_ids": tuple(item["service_id"] for item in route),
                          "departures": tuple(item["departure_day"] for item in route),
                          "eta": route[-1]["arrival_day"], "cost": round(cost + 1e-9, 2),
                          "legs": len(route)})
            return
        if len(route) == 4:
            return
        for service in adjacency.get(port, []):
            next_port = service["destination_port_id"]
            if next_port in seen:
                continue
            # Independent recurrence implementation for daily services.
            first_day = math.ceil(ready - 1e-12)
            for departure_day in range(first_day, first_day + 3):
                if departure_day > 180:
                    continue
                if service["service_id"] == "S-AB" and 1 <= departure_day < 1.5:
                    continue
                arrival_day = departure_day + service["transit_days"]
                if arrival_day > deadline_day:
                    continue
                visit(next_port, arrival_day + service.get("min_transfer_hours", 0) / 24,
                      route + [{"service_id": service["service_id"],
                                "departure_day": departure_day,
                                "arrival_day": arrival_day}], seen | {next_port},
                      cost + round(service["cost_per_teu_usd"] * 100 + 1e-9) / 100)

    visit(start_port, ready_day, [], {start_port}, 0)
    if objective == "MIN_COST":
        key = lambda item: (item["cost"], item["eta"], item["legs"], item["service_ids"], item["departures"])
    elif objective == "EARLIEST_ETA":
        key = lambda item: (item["eta"], item["cost"], item["legs"], item["service_ids"], item["departures"])
    else:
        key = lambda item: (item["legs"], item["cost"], item["eta"], item["service_ids"], item["departures"])
    return sorted(found, key=key)


class PreferenceValidationTests(unittest.TestCase):
    def test_preferences_are_versioned_strict_and_normalize_timestamps(self):
        prefs = RecoveryPreferences.from_mapping({"schema_version": "1.0", "objective": "EARLIEST_ETA",
                                                  "latest_arrival": "2025-01-03T08:00:00+08:00"})
        self.assertEqual("2025-01-03T00:00:00Z", prefs.latest_arrival)
        self.assertEqual(5, prefs.top_k)
        self.assertEqual("1.0", prefs.as_dict()["schema_version"])

    def test_invalid_preferences_are_rejected_without_bool_as_int(self):
        invalid = [
            {"top_k": True}, {"top_k": 0}, {"top_k": MAX_TOP_K + 1},
            {"max_transfers": True}, {"max_transfers": -1},
            {"max_additional_cost_usd": float("inf")}, {"max_additional_cost_usd": -0.01},
            {"latest_arrival": "2025-01-03T00:00:00"}, {"objective": "FASTEST"},
            {"diversity_mode": "RANDOM"}, {"not_a_preference": 1}, {"schema_version": "99"},
        ]
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValueError):
                RecoveryPreferences.from_mapping(values)


class RankedRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dataset = Path(self.temp.name)
        for name in ("dataset_manifest.json", "ports.json", "services.json", "shipments.json", "route_plans.json"):
            shutil.copyfile(FIXTURE / name, self.dataset / name)
        ports = load_json(self.dataset / "ports.json")
        ports.append({"port_id": "P-F"})
        (self.dataset / "ports.json").write_text(json.dumps(ports), encoding="utf-8")
        services = load_json(self.dataset / "services.json")
        services.extend([
            self.service("S-AC-FAST", "P-A", "P-C", 0.5, 10),
            self.service("S-AC-SLOW", "P-A", "P-C", 3.5, 0.5),
            self.service("S-AF", "P-A", "P-F", 0.1, 0.01),
            self.service("S-FC", "P-F", "P-C", 0.1, 0.01),
        ])
        (self.dataset / "services.json").write_text(json.dumps(services), encoding="utf-8")
        self.policy = json.loads(POLICY.read_text(encoding="utf-8"))

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def service(service_id, origin, destination, transit, cost):
        return {"service_id": service_id, "origin_port_id": origin, "destination_port_id": destination,
                "departure_frequency_days": 1, "transit_days": transit, "min_transfer_hours": 0,
                "cost_per_teu_usd": cost, "capacity_teu": 10,
                "cargo_classes": ["GENERAL_CONTAINER"]}

    def run_ranked(self, **preferences):
        result = recover_ranked(self.dataset, disrupted(), self.policy, preferences=preferences)
        return result, result["ranked_recovery"]["results"][0]

    def test_three_objectives_differ_and_match_independent_exhaustive_oracle(self):
        services = load_json(self.dataset / "services.json")
        cost_result, cost_row = self.run_ranked(objective="MIN_COST", top_k=5)
        _, eta_row = self.run_ranked(objective="EARLIEST_ETA", top_k=5)
        _, legs_row = self.run_ranked(objective="MIN_LEGS", top_k=5)
        self.assertEqual("RECOVERED", cost_row["recovery_status"])
        self.assertEqual("EXHAUSTIVE_WITHIN_DECLARED_SCOPE", cost_row["search_completeness_status"])
        self.assertEqual(["S-AF", "S-FC"], cost_row["ranked_alternatives"][0]["ordered_service_ids"])
        self.assertEqual(["S-AC-FAST"], eta_row["ranked_alternatives"][0]["ordered_service_ids"])
        self.assertEqual("2025-01-02T12:00:00Z", eta_row["ranked_alternatives"][0]["final_eta"])
        self.assertEqual(["S-AC-SLOW"], legs_row["ranked_alternatives"][0]["ordered_service_ids"])
        self.assertEqual(0, legs_row["ranked_alternatives"][0]["replacement_transfer_count"])
        self.assertEqual(1, cost_row["ranked_alternatives"][0]["replacement_transfer_count"])
        self.assertEqual(cost_row["ranked_alternatives"][0]["alternative_id"],
                         cost_result["ranked_recovery"]["results"][0]["ranked_alternatives"][0]["alternative_id"])
        self.assertTrue(all(check["result"] == "PASS"
                            for check in cost_row["ranked_alternatives"][0]["constraint_validation"]))
        self.assertNotEqual(cost_row["ranked_alternatives"][0]["alternative_id"],
                            eta_row["ranked_alternatives"][0]["alternative_id"])
        self.assertNotEqual(eta_row["ranked_alternatives"][0]["alternative_id"],
                            legs_row["ranked_alternatives"][0]["alternative_id"])
        for objective, row in (("MIN_COST", cost_row), ("EARLIEST_ETA", eta_row),
                               ("MIN_LEGS", legs_row)):
            expected = independent_exhaustive_oracle(services, "P-A", "P-C", 1, 6, objective)[:5]
            actual = [{"service_ids": tuple(item["ordered_service_ids"]),
                       "departures": tuple(parse_day(leg["departure_time"])
                                           for leg in item["timed_replacement_legs"]),
                       "eta": (parse_day(item["final_eta"])),
                       "cost": item["modeled_replacement_cost_usd"],
                       "legs": item["replacement_leg_count"]}
                      for item in row["ranked_alternatives"]]
            self.assertEqual(expected, actual, objective)

    def test_timed_departures_remain_distinct_and_top_k_expands(self):
        _, row = self.run_ranked(objective="EARLIEST_ETA", top_k=5)
        same_sequence = [item for item in row["raw_timed_ranked_alternatives"]
                         if item["ordered_service_ids"] == ["S-AC-FAST"]]
        self.assertGreaterEqual(len(same_sequence), 3)
        self.assertEqual(len(same_sequence), len({item["alternative_id"] for item in same_sequence}))
        _, one = self.run_ranked(objective="MIN_COST", top_k=1)
        _, five = self.run_ranked(objective="MIN_COST", top_k=5)
        self.assertEqual(1, one["actual_alternatives_returned"])
        self.assertEqual(5, five["actual_alternatives_returned"])
        direct_services = {item["ordered_service_ids"][0]
                           for item in row["raw_timed_ranked_alternatives"]
                           if len(item["ordered_service_ids"]) == 1}
        self.assertTrue({"S-AC-FAST", "S-AC-SLOW"}.issubset(direct_services))

    def test_delay_propagates_into_downstream_schedule_and_event_evidence(self):
        raw = disrupted()
        raw["events"].append({"event_id": "delay-fast", "type": "SERVICE_DELAY",
                              "target_service_id": "S-AF", "semantics": "DEPARTURE_WINDOW",
                              "start_time": "2025-01-02T00:00:00Z",
                              "end_time": "2025-01-03T00:00:00Z", "delay_hours": 24})
        result = recover_ranked(self.dataset, raw, self.policy,
                                preferences={"objective": "EARLIEST_ETA", "top_k": 10})
        row = result["ranked_recovery"]["results"][0]
        alternative = next(item for item in row["raw_timed_ranked_alternatives"]
                           if item["ordered_service_ids"] == ["S-AF", "S-FC"])
        self.assertEqual("2025-01-04T00:00:00Z", alternative["timed_replacement_legs"][1]["departure_time"])
        self.assertEqual(["delay-fast"], alternative["timed_replacement_legs"][0]["applied_delay_event_ids"])
        self.assertIn("delay-fast", alternative["event_associations"]["applied_delay_event_ids"])

    def test_suspension_end_boundary_allows_departure(self):
        raw = disrupted()
        raw["events"].append({"event_id": "suspend-fast", "type": "SERVICE_SUSPENSION",
                              "target_service_id": "S-AC-FAST", "semantics": "DEPARTURE_WINDOW",
                              "start_time": "2025-01-02T00:00:00Z",
                              "end_time": "2025-01-03T00:00:00Z"})
        result = recover_ranked(self.dataset, raw, self.policy,
                                preferences={"objective": "EARLIEST_ETA", "top_k": 10})
        row = result["ranked_recovery"]["results"][0]
        departures = [parse_day(item["departure_time"])
                      for candidate in row["raw_timed_ranked_alternatives"]
                      for item in candidate["timed_replacement_legs"]
                      if item["service_id"] == "S-AC-FAST"]
        self.assertTrue(departures)
        self.assertGreaterEqual(min(departures), 2)

    def test_optional_budget_transfer_and_arrival_restrictions_narrow_candidates(self):
        _, unrestricted = self.run_ranked(objective="MIN_COST", top_k=MAX_TOP_K)
        _, budgeted = self.run_ranked(objective="MIN_COST", top_k=MAX_TOP_K, max_additional_cost_usd=0)
        self.assertGreater(unrestricted["search_diagnostics"]["raw_feasible_candidate_count"],
                           budgeted["search_diagnostics"]["raw_feasible_candidate_count"])
        self.assertNotIn("S-AC-FAST", [item["ordered_service_ids"][0]
                                        for item in budgeted["raw_timed_ranked_alternatives"]])
        _, no_transfer = self.run_ranked(objective="MIN_COST", top_k=MAX_TOP_K, max_transfers=0)
        self.assertTrue(all(item["replacement_transfer_count"] == 0
                            for item in no_transfer["ranked_alternatives"]))
        _, early = self.run_ranked(objective="EARLIEST_ETA", top_k=10,
                                   latest_arrival="2025-01-03T00:00:00Z")
        self.assertTrue(all(item["final_eta"] <= "2025-01-03T00:00:00Z"
                            for item in early["ranked_alternatives"]))
        self.assertLess(len(early["ranked_alternatives"]), len(unrestricted["ranked_alternatives"]))

    def test_user_restrictions_never_weaken_mandatory_deadline(self):
        shipment = load_json(self.dataset / "shipments.json")[0]
        shipment["delivery_deadline"] = 2
        (self.dataset / "shipments.json").write_text(json.dumps([shipment]), encoding="utf-8")
        _, row = self.run_ranked(objective="MIN_COST", top_k=10,
                                 latest_arrival="2025-01-10T00:00:00Z")
        self.assertTrue(all(item["final_eta"] <= "2025-01-03T00:00:00Z"
                            for item in row["ranked_alternatives"]))

    def test_missing_original_cost_is_operator_required_not_zero(self):
        plan = load_json(self.dataset / "route_plans.json")[0]
        plan.pop("total_cost_usd")
        (self.dataset / "route_plans.json").write_text(json.dumps([plan]), encoding="utf-8")
        _, row = self.run_ranked(objective="MIN_COST", top_k=5)
        self.assertEqual("OPERATOR_INTERVENTION_REQUIRED", row["recovery_status"])
        self.assertEqual("ESSENTIAL_RECOVERY_DATA_MISSING", row["reason_code"])
        self.assertEqual([], row["ranked_alternatives"])

    def test_incomplete_search_is_not_reported_as_complete_or_infeasible(self):
        policy = dict(self.policy, max_expansions=1)
        result = recover_ranked(self.dataset, disrupted(), policy,
                                preferences={"objective": "EARLIEST_ETA", "top_k": 5})
        row = result["ranked_recovery"]["results"][0]
        self.assertEqual("SEARCH_LIMIT_REACHED", row["recovery_status"])
        self.assertEqual("SEARCH_LIMIT_REACHED", row["search_completeness_status"])
        self.assertEqual("BOUNDED_CANDIDATE_DIAGNOSTICS_ONLY", row["ranking_claim"])
        candidate_limited = dict(self.policy, max_candidates=1)
        result = recover_ranked(self.dataset, disrupted(), candidate_limited,
                                preferences={"objective": "MIN_COST", "top_k": 5})
        row = result["ranked_recovery"]["results"][0]
        self.assertEqual("SEARCH_LIMIT_REACHED", row["recovery_status"])
        self.assertIn("MAX_CANDIDATES", row["search_diagnostics"]["limit_reasons"])

    def test_diversity_is_a_separate_shortlist_and_reports_removed_candidates(self):
        _, row = self.run_ranked(objective="EARLIEST_ETA", top_k=5, diversity_mode="ROUTE")
        self.assertGreater(row["diversity_candidates_removed"], 0)
        signatures = [tuple(item["ordered_service_ids"]) for item in row["ranked_alternatives"]]
        self.assertEqual(len(signatures), len(set(signatures)))
        self.assertGreater(len(row["raw_timed_ranked_alternatives"]), len(row["ranked_alternatives"]))

    def test_event_time_change_changes_impacted_and_search_set(self):
        _, affected = self.run_ranked(objective="MIN_COST", top_k=5)
        raw = disrupted()
        raw["events"][0]["start_time"] = "2025-01-05T00:00:00Z"
        raw["events"][0]["end_time"] = "2025-01-06T00:00:00Z"
        result = recover_ranked(self.dataset, raw, self.policy, preferences={"top_k": 5})
        unaffected = result["ranked_recovery"]["results"][0]
        self.assertEqual("RECOVERED", affected["recovery_status"])
        self.assertEqual("UNCHANGED", unaffected["recovery_status"])
        self.assertEqual("NOT_SEARCHED", unaffected["search_completeness_status"])


if __name__ == "__main__":
    unittest.main()
