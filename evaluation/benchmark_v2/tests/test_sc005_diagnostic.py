import copy
from pathlib import Path
import shutil

import pytest

from evaluation.benchmark_v2 import build_reports
from evaluation.benchmark_v2.diagnostics import sc005_diagnostic as diag
from evaluation.benchmark_v2.reference_engine import independent_reference as ref


def service(name="AB", origin="A", destination="B", **changes):
    return {
        "service_id": name, "origin_port_id": origin, "destination_port_id": destination,
        "departure_frequency_days": 1, "transit_days": 1, "min_transfer_hours": 0,
        "cargo_classes": ["GENERAL"], "capacity_teu": 10, "cost_per_teu_usd": 4,
        **changes,
    }


def fixture(deadline, suspension_end, services=None, **policy_changes):
    shipment = {
        "shipment_id": "S1", "route_plan_id": "P1", "destination_port_id": "B",
        "cargo_class": "GENERAL", "cargo_teu": 1, "release_day": 0,
        "delivery_deadline": deadline,
    }
    plan = {"shipment_id": "S1", "route_plan_id": "P1", "ordered_legs": [{
        "origin_port_id": "A", "destination_port_id": "B", "service_id": "AB",
        "planned_departure": 0, "planned_arrival": 1, "modeled_cost_usd": 4,
    }]}
    events = [{
        "event_id": "E1", "type": "SERVICE_SUSPENSION", "target_service_id": "AB",
        "start_time": ref.utc(ref.instant(0)), "end_time": ref.utc(ref.instant(suspension_end)),
    }]
    world = {"shipments": [shipment], "route_plans": [plan],
             "services": services if services is not None else [service()]}
    policy = {
        "departure_anchor_day": 0, "departures_per_service": 3, "max_hops": 4,
        "horizon_days": 6, "max_expansions": 50, "max_candidates": 50,
        "max_labels_per_port": 50, **policy_changes,
    }
    return world, events, policy


def analyze(inputs, lookahead=7):
    world, events, policy = inputs
    shipment, = world["shipments"]
    plan, = world["route_plans"]
    impact, = ref.evaluate_impacts(world, events)["affected_shipments"]
    outgoing = {}
    for edge in world["services"]:
        outgoing.setdefault(edge["origin_port_id"], []).append(edge)
    return diag.analyze_shipment(world, outgoing, shipment, plan, impact, events,
                                 policy, lookahead, None)


@pytest.mark.parametrize(("deadline", "slack"), [(3, "24.000000000000"), (2, "0.000000000000")])
def test_delayed_recovery_passes_including_deadline_equality(deadline, slack):
    row = analyze(fixture(deadline, suspension_end=1))
    assert row["revised_eta"] == "2025-01-03T00:00:00.000000Z"
    assert row["delay_vs_original_hours"] == "24.000000000000"
    assert row["deadline_slack_hours"] == slack
    assert "FEASIBLE_WITHIN_BASE_POLICY" in row["diagnostic_classifications"]
    assert row["fixed_plan_eta_after_disruption"] is None


def test_complete_base_scope_proves_deadline_failure():
    row = analyze(fixture(2, suspension_end=2))
    a, b = (row["modes"][name] for name in ("A", "B"))
    assert a["earliest_observed_eta"] is None
    assert b["earliest_observed_eta"] == "2025-01-04T00:00:00.000000Z"
    route = b["routes_by_objective"]["EARLIEST_ETA"][0]
    assert route["deadline_slack_hours"] == "-24.000000000000"
    assert "hard deadline" not in route["validated_constraints"]
    assert "DEADLINE_BLOCKED_WITHIN_BASE_SCOPE" in row["diagnostic_classifications"]


@pytest.mark.parametrize(("deadline", "deadline_blocked"), [(4, False), (3, True)])
def test_fourth_departure_reveals_a_timed_route(deadline, deadline_blocked):
    row = analyze(fixture(deadline, suspension_end=3))
    assert row["modes"]["A"]["earliest_observed_eta"] is None
    assert row["modes"]["B"]["earliest_observed_eta"] is None
    assert all(leg["blocked_by_event_ids"] == ["E1"]
               for leg in row["outgoing_departures"][0]["first_three_departures"])
    assert row["modes"]["C_relaxed"]["earliest_observed_eta"] == "2025-01-05T00:00:00.000000Z"
    assert row["modes"]["C_relaxed"]["search"]["mode"] == "sc005-expanded-departure-diagnostic-v1"
    assert "EXCLUDED_BY_RECURRENCE_LOOKAHEAD" in row["diagnostic_classifications"]
    assert ("DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE" in row["diagnostic_classifications"]) == deadline_blocked
    assert (row["modes"]["C_hard"]["earliest_observed_eta"] is None) == deadline_blocked


def test_no_directed_path_and_no_invented_eta():
    row = analyze(fixture(3, 1, services=[service("BA", "B", "A")]))
    assert "NO_DIRECTED_PATH_WITHIN_HOP_BOUND" in row["diagnostic_classifications"]
    assert row["revised_eta"] is None
    assert row["delay_vs_original_hours"] is None
    assert row["deadline_slack_hours"] is None
    assert all(mode["earliest_observed_eta"] is None for mode in row["modes"].values())


def test_compatible_path_can_be_blocked_by_capacity():
    row = analyze(fixture(3, 1, services=[service(capacity_teu=0)]))
    assert "CARGO_OR_CAPACITY_BLOCKED" in row["diagnostic_classifications"]
    assert row["modes"]["C_relaxed"]["earliest_observed_eta"] is None


def test_resource_limit_and_recurrence_limit_are_inconclusive():
    capped = analyze(fixture(2, 1, max_candidates=1))
    assert capped["modes"]["B"]["search"]["search_completeness"] == "SEARCH_LIMIT_REACHED"
    assert "INCONCLUSIVE_SEARCH_LIMIT" in capped["diagnostic_classifications"]
    truncated = analyze(fixture(3, 3), lookahead=3)
    assert truncated["modes"]["C_relaxed"]["search"]["search_completeness"] == "RECURRENCE_LOOKAHEAD_LIMIT_REACHED"
    assert "INCONCLUSIVE_SEARCH_LIMIT" in truncated["diagnostic_classifications"]
    assert "DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE" not in truncated["diagnostic_classifications"]


def test_decimal_hours_preserve_signed_microseconds_and_utc_offsets():
    eta = diag.canonical_time("2025-12-10T19:23:05.280001Z")
    deadline = diag.canonical_time("2025-12-11T03:23:05.280+08:00")
    assert ref.utc(deadline) == "2025-12-10T19:23:05.280000Z"
    assert diag.hours_between(deadline, eta) == "-0.000000000278"


def test_deterministic_diagnostics_without_input_mutation():
    inputs = fixture(3, 3)
    original = copy.deepcopy(inputs)
    first = diag.normalized(analyze(inputs))
    second = diag.normalized(analyze(inputs))
    assert first == second
    assert inputs == original


def test_frozen_baseline_exact_agreement_and_production_hash():
    hashes = diag.verify_inputs()
    world = ref.load_world(diag.DATA)
    events = diag.read(diag.SCENARIO / "scenario.json")["events"]
    frozen = diag.read(diag.SCENARIO / "reference.json")
    impacts = ref.evaluate_impacts(world, events)
    assert diag.normalized(impacts) == diag.normalized(frozen["independent_impact"])
    rows = ref.evaluate_recovery(world, events, impacts, ref.load_policy(diag.POLICY))
    assert diag.normalized(rows) == frozen["independent_recovery"]["shipments"]
    positive, = (row for row in rows if row["classification"] == "FEASIBLE_RECOVERY")
    assert positive["shipment_id"] == "SHIP-000589"
    assert positive["routes"][0]["eta"] == "2025-12-10T19:23:05.280000Z"
    assert positive["routes"][0]["additional_cost_usd"] == "0.00"
    assert diag.verify_inputs() == hashes


def test_report_regeneration_retains_sc005_diagnostics_and_decision(tmp_path, monkeypatch):
    scenario = tmp_path / "scenarios" / "SC-005"
    shutil.copytree(diag.SCENARIO, scenario, ignore=shutil.ignore_patterns("production"))
    review = scenario / "review.md"
    with review.open("a", encoding="utf-8") as file:
        file.write(build_reports.SC005_DIAGNOSTICS + "\nRetain this diagnostic evidence.\n")
    original = review.read_text(encoding="utf-8").partition(build_reports.SC005_DIAGNOSTICS)[2]
    metadata = scenario / "metadata.json"
    before = metadata.read_bytes()
    monkeypatch.setattr(build_reports, "ROOT", tmp_path)
    monkeypatch.setattr(build_reports, "SC", scenario.parent)
    build_reports.main()
    assert review.read_text(encoding="utf-8").partition(build_reports.SC005_DIAGNOSTICS)[2] == original
    assert "- Decision: INCONCLUSIVE" in review.read_text(encoding="utf-8")
    assert metadata.read_bytes() == before


def test_candidate_generation_preserves_existing_sc005(tmp_path, monkeypatch):
    from evaluation.benchmark_v2 import generate_benchmark as generator

    scenario = tmp_path / "scenarios" / "SC-005"
    shutil.copytree(diag.SCENARIO, scenario)
    before = {path.relative_to(scenario): path.read_bytes() for path in scenario.rglob("*") if path.is_file()}
    engine = tmp_path / "reference_engine"
    engine.mkdir()
    shutil.copyfile(ref.__file__, engine / "independent_reference.py")
    monkeypatch.setattr(generator, "OUT", tmp_path)
    monkeypatch.setattr(generator, "CATALOG", {"SC-005": generator.CATALOG["SC-005"]})
    generator.main()
    after = {path.relative_to(scenario): path.read_bytes() for path in scenario.rglob("*") if path.is_file()}
    assert before == after
