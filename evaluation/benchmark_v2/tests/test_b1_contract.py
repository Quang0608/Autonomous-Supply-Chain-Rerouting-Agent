"""Regression checks for the Phase 5.2h B1 scoring and release boundary."""
from copy import deepcopy
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from evaluation.benchmark_v2 import build_reports
from evaluation.benchmark_v2.adjudicate import approval_errors, record_decision
from evaluation.benchmark_v2.artifacts import (
    BENCHMARK, HISTORICAL, ROOT, SCENARIOS, guard_mutation, identity, read, sha, verify_frozen_inputs,
)
from evaluation.benchmark_v2.historical_reconciliation import reconcile_all
from evaluation.benchmark_v2.metrics import (
    affected_metrics, event_metrics, evidence_errors, recovery_metrics, route_metrics,
)
from evaluation.benchmark_v2.normalization import (
    COMPLETE, PHASE3, PHASE4, REFERENCE, UNSCORABLE, production_decision, reference_decision,
)
from evaluation.benchmark_v2.release.build_manifest import build_manifest, verify_manifest
from evaluation.benchmark_v2.route_validation import RouteValidator
from evaluation.benchmark_v2.scoring_contract import (
    CLARIFICATION_FIELDS, agent_input, candidate, expected_behavior, observations, review_pins,
)

SC = BENCHMARK / "scenarios"


@pytest.fixture(scope="module")
def models():
    return {sid: candidate(SC / sid) for sid in SCENARIOS}


@pytest.fixture(scope="module")
def manifest():
    return build_manifest()


def test_all_candidates_and_frozen_artifact_identities(models):
    verify_frozen_inputs()
    inventory = read(BENCHMARK / "reports/artifact_inventory.json")["artifacts"]
    revised = {row["artifact_path"]: row for row in
               read(BENCHMARK / "reports/b1_1_discrepancy_resolution.json")["artifact_changes"]}
    assert set(models) == {p.name for p in SC.iterdir() if p.is_dir()}
    paths = list((BENCHMARK / "diagnostics/sc005").glob("*"))
    for sid, model in models.items():
        paths.extend(SC / sid / name for name in ("scenario.json", "notice.txt", "reference.json", "metadata.json"))
        paths.extend((SC / sid / "production").glob("*.json"))
        observed = observations(SC / sid, model)
        assert "phase4" not in model
        assert "independent_recovery" not in observed
    for path in paths:
        expected = inventory[path.relative_to(ROOT).as_posix()]["sha256"]
        record = revised.get(path.relative_to(BENCHMARK).as_posix())
        if record:
            assert record["previous_sha256"] == expected
            expected = record["new_sha256"]
        assert sha(path) == expected
    pinned_comparison = SC / "SC-005/comparison.json"
    assert sha(pinned_comparison) == inventory[pinned_comparison.relative_to(ROOT).as_posix()]["sha256"]


def test_historical_reconciliation_preserves_feasibility_and_resolves_eta(models):
    historical = reconcile_all(SC, models)
    assert tuple(historical) == HISTORICAL
    assert all(all(row["equivalent_fields"].values()) for row in historical.values())
    assert not any(row["requires_human_discrepancy_review"] for row in historical.values())
    candidate_004 = historical["SC-004"]
    ship = next(row for row in candidate_004["shipments"] if row["shipment_id"] == "SHIP-000005")
    pair = ship["routes"][0]
    assert pair["historical_selected"]["independently_feasible"] and pair["prior_production_route_independently_feasible"]
    assert pair["deadlines_agree"] and not pair["same_timed_suffix_as_v2_min_cost"]
    assert all(pair["prior_production_matches_v2_rank1"].values())
    assert pair["v2_minus_v1_eta_seconds"] < 0
    assert next(x for x in historical["SC-007"]["differences"] if x["type"] == "FIXED_PLAN_TIMELINE")["v2_minus_v1_seconds"] == 0


def test_bounded_and_supplementary_evidence_are_distinct(models):
    sid = "SC-005"
    model = models[sid]
    result = expected_behavior(model, observations(SC / sid, model))
    decisions = {key: val["decision"] for key, val in result["shipments"].items()}
    assert decisions.pop("SHIP-000589") == "RECOMMEND_FEASIBLE_RECOVERY"
    assert set(decisions.values()) == {"REPORT_SCOPED_NON_RECOVERY"}
    diagnostic = read(BENCHMARK / "diagnostics/sc005/recommendation.json")
    assert set(decisions) == set(diagnostic["expanded_scope_deadline_blocked_shipments"])
    assert diagnostic["base_scope_deadline_blocked_shipments"] == []
    assert "supplementary_research_only" in result
    for ship in decisions:
        assert result["shipments"][ship]["require_scope_qualification"] is True
        assert {o["status"] for o in result["shipments"][ship]["tool_observable"].values()} == {"NO_FEASIBLE_ROUTE"}


def test_clarification_missing_fields_and_input_isolation(tmp_path, models):
    root = tmp_path / "isolated"
    root.mkdir()
    original = SC / "SC-014" / "notice.txt"
    shutil.copyfile(original, root / "notice.txt")
    payload = agent_input(root, {"objective": "MIN_LEGS"})
    assert payload == {"notice": original.read_bytes().decode(), "preferences": {"objective": "MIN_LEGS"}}
    model = models["SC-014"]
    expected = expected_behavior(model, observations(SC / "SC-014", model))
    assert expected["allowed_phase3_phase4_calls"] is False
    assert event_metrics(model["hidden_event"], [], observed_required_fields=CLARIFICATION_FIELDS)["clarification_correct"]
    assert not event_metrics(model["hidden_event"], [], observed_required_fields=("end_time",))["clarification_correct"]
    assert not event_metrics(model["hidden_event"], [], observed_required_fields=CLARIFICATION_FIELDS,
                             phase_calls=("phase3",))["clarification_correct"]
    assert not event_metrics(model["hidden_event"], [{"invented": True}],
                             observed_required_fields=CLARIFICATION_FIELDS)["clarification_correct"]


@pytest.mark.parametrize("sid", ["SC-006", "SC-012", "SC-013"])
def test_verified_no_impact_exact_match_and_undefined_ratios(sid, models):
    metrics = affected_metrics(models[sid]["independent_impact"]["affected_shipment_ids"],
                               observations(SC / sid, models[sid])["phase3"]["affected_shipment_ids"])
    assert metrics["exact_set_match"] and metrics["tp"] == metrics["fp"] == metrics["fn"] == 0
    assert metrics["precision"] is metrics["recall"] is metrics["f1"] is None
    assert set(metrics["undefined_reasons"]) == {"precision", "recall", "f1"}
    assert read(SC / sid / "comparison.json")["metrics"]["affected_shipment"] == metrics


@pytest.mark.parametrize(("expected", "observed", "precision", "recall", "f1"), [
    ([], ["A"], 0, None, 0), (["A"], [], None, 0, 0), (["A", "B"], ["B", "C"], .5, .5, .5),
])
def test_impact_ratio_denominators(expected, observed, precision, recall, f1):
    score = affected_metrics(expected, observed)
    assert (score["precision"], score["recall"], score["f1"]) == (precision, recall, f1)


def test_mixed_recovery_scores_and_compound_leg_causes(models):
    sid = "SC-009"
    behavior = expected_behavior(models[sid], observations(SC / sid, models[sid]))
    assert not behavior["review_issues"]
    rows = behavior["shipments"]
    assert {val["decision"] for val in rows.values()} == {
        "REPORT_FIXED_PLAN_DEADLINE_MISS", "RECOMMEND_FEASIBLE_RECOVERY", "RETAIN_FIXED_PLAN",
        "REPORT_SCOPED_NON_RECOVERY",
    }
    predicted = {ship: {"decision": label["decision"], "scope_qualified": True} for ship, label in rows.items()}
    predicted.pop("SHIP-000316")
    predicted["SHIP-000126"]["scope_qualified"] = False
    score = recovery_metrics(rows, predicted)
    assert (score["correct"], score["total"]) == (6, 8)
    type_counts = {"PORT_CLOSURE": 0, "SERVICE_SUSPENSION": 0}
    for item in models["SC-010"]["independent_impact"]["affected_shipments"]:
        causes = item["causes"]
        assert "PORT_CLOSURE" in {c["type"] for c in causes}
        for cause in causes:
            type_counts[cause["type"]] += 1
        assert len({(c["leg_id"], c["planned_departure"], c["service_id"]) for c in causes}) == 1
        assert all(c["operation"] == "DEPARTURE" and c["leg_id"].startswith(item["plan_id"]) for c in causes)
    assert type_counts == {"PORT_CLOSURE": 18, "SERVICE_SUSPENSION": 8}


@pytest.mark.parametrize(("status", "decision"), PHASE4.items())
def test_direct_production_mappings(status, decision):
    assert production_decision(status, None) == decision


@pytest.mark.parametrize(("status", "decision"), REFERENCE.items())
def test_independent_status_mappings(status, decision):
    assert reference_decision(status, COMPLETE) == decision


def test_status_conditionals():
    assert set(PHASE3) == {"UNAFFECTED", "DELAYED", "BLOCKED", "DEADLINE_MISSED",
                           "UNRESOLVED_CONNECTION", "OUTCOME_UNDETERMINED"}
    for status in ("NO_FEASIBLE_ROUTE", "DEADLINE_INFEASIBLE"):
        assert production_decision(status, COMPLETE) == "REPORT_SCOPED_NON_RECOVERY"
        assert production_decision(status, "SEARCH_LIMIT_REACHED") == "REPORT_SEARCH_INCONCLUSIVE"
        assert production_decision(status, None) == UNSCORABLE
    assert production_decision("DEADLINE_INFEASIBLE", "NOT_SEARCHED") == UNSCORABLE
    assert production_decision("DEADLINE_INFEASIBLE", "NOT_SEARCHED",
                               fixed_plan_deadline_missed=True) == "REPORT_FIXED_PLAN_DEADLINE_MISS"
    assert reference_decision("NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE", "SEARCH_LIMIT_REACHED") == "REPORT_SEARCH_INCONCLUSIVE"
    assert reference_decision("unknown field", None) == UNSCORABLE


def test_event_equivalence_and_missing_scope(models):
    hidden = models["SC-001"]["hidden_event"]
    observed = deepcopy(hidden["events"])
    observed[0].update(event_id="local-1", start_time="2025-10-01T08:00:00+08:00")
    assert event_metrics(hidden, observed)["exact_semantic_match"]
    observed[0].pop("affected_operations")
    assert not event_metrics(hidden, observed)["exact_semantic_match"]
    assert event_metrics(hidden, observed, notice_fields_unresolved=True)["exact_semantic_match"] is None


def test_route_feasibility_rank_and_abstention_are_separate(models):
    model = models["SC-004"]
    ship = "SHIP-000005"
    ref = next(row for row in model["independent_recovery"]["shipments"] if row["shipment_id"] == ship)
    impact = next(row for row in model["independent_impact"]["affected_shipments"] if row["shipment_id"] == ship)
    checker = RouteValidator()

    def validate(route):
        return checker(ship, ref, impact, model["hidden_event"]["events"], route)

    old = next(row["reference_routes"][0] for row in read(ROOT / "evaluation/ground_truth/SC-004.json")["expected_recovery"]
               if row["shipment_id"] == ship)
    best = ref["routes_by_objective"]["MIN_COST"]
    alternative_score = route_metrics(best, [old], validate, completeness=COMPLETE, top_k=5)
    assert alternative_score["feasible_rate"] == 1
    assert alternative_score["rank1_agreement"] is False
    assert alternative_score["rank1_deltas"]["eta_seconds"] > 0
    wrong = deepcopy(best[0])
    wrong["suffix"][0]["modeled_cost_usd"] = "0.01"
    assert route_metrics(best, [wrong], validate, completeness=COMPLETE, top_k=5)["invalid"] == 1
    assert route_metrics(best, best, validate, completeness=COMPLETE, top_k=5)["top_k_order_agreement"]
    assert route_metrics(best, best, validate, completeness="SEARCH_LIMIT_REACHED", top_k=5)["rank1_agreement"] is None
    assert route_metrics([], [], validate, completeness="NOT_SEARCHED", top_k=5, expect_abstention=True)["correct_abstention"]


def test_evidence_checks_status_times_and_global_claims():
    records = {"a": {"status": "NO_FEASIBLE_ROUTE", "shipment_id": "S1", "eta": "2025-01-01T00:00:00Z"}}
    good = {"evidence_id": "a", "facts": {"shipment_id": "S1", "eta": "2025-01-01T08:00:00+08:00"}}
    assert evidence_errors([good], records) == []
    assert len(evidence_errors([dict(good, facts={"status": "RECOVERED"}, asserts_global_impossibility=True)], records)) == 2
    assert evidence_errors([dict(good, evidence_id="missing")], records)


def test_regeneration_preserves_manual_annotations_and_metadata(tmp_path, monkeypatch):
    scenarios = tmp_path / "scenarios"
    folder = scenarios / "SC-005"
    shutil.copytree(SC / "SC-005", folder)
    path = folder / "review.md"
    custom = "\n## Manual notes\n\nStudent comment.\n"
    previous_bytes = path.read_bytes()
    path.write_bytes(previous_bytes + custom.encode())
    decision_hash = sha(folder / "metadata.json")
    monkeypatch.setattr(build_reports, "ROOT", tmp_path)
    monkeypatch.setattr(build_reports, "SC", scenarios)
    build_reports.main()
    first = {p.name: sha(p) for p in (tmp_path / "reports").iterdir()}
    review = path.read_bytes()
    build_reports.main()
    assert first == {p.name: sha(p) for p in (tmp_path / "reports").iterdir()}
    assert review == path.read_bytes()
    assert review.endswith(custom.encode()) and b"Phase 5.2h-A diagnostics" in review
    assert sha(folder / "metadata.json") == decision_hash


def test_review_links_resolve():
    md = [BENCHMARK / "reports" / name for name in
          ("index.md", "adjudication_readiness.md", "historical_reconciliation.md")]
    md.extend(SC / sid / "review.md" for sid in SCENARIOS)
    for path in md:
        for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            assert (path.parent / link.split("#", 1)[0]).exists(), (path, link)


def test_explicit_human_approval_and_frozen_guard(tmp_path):
    sid = "SC-001"
    folder = tmp_path / "scenarios" / sid
    shutil.copytree(SC / sid, folder)
    before = sha(folder / "metadata.json")
    with pytest.raises(ValueError, match="explicit"):
        record_decision(tmp_path, sid, "APPROVED", "Person", "Reviewed evidence")
    assert sha(folder / "metadata.json") == before
    pins = review_pins(folder)
    record = record_decision(tmp_path, sid, "APPROVED", "Person", "Reviewed evidence",
                             authorize_approval=True, reviewed_reference_sha256=pins["reference_sha256"])
    assert approval_errors(folder, record) == []
    assert candidate(folder)["review"]["history"][-1] == record
    path = folder / "notice.txt"
    path.write_bytes(path.read_bytes() + b"\n")
    assert any("notice_sha256" in text for text in approval_errors(folder, record))
    release = tmp_path / "releases/v2.0/manifest.json"
    release.parent.mkdir(parents=True)
    release.write_text("{}")
    with pytest.raises(ValueError, match="blocked"):
        guard_mutation(tmp_path)


def test_manifest_gate_and_digest_mismatch(manifest, tmp_path):
    assert manifest["freeze_eligible"] is False
    assert set(manifest["freeze_blockers"]) == set(SCENARIOS)
    assert build_manifest() == manifest
    assert verify_manifest(manifest) == manifest
    with pytest.raises(ValueError, match="Freeze gate rejected"):
        verify_manifest(manifest, require_freeze_eligible=True)
    with pytest.raises(ValueError, match="identity mismatch"):
        verify_manifest(dict(manifest, dataset_manifest_sha256="modified"))
    shutil.copytree(SC, tmp_path / "scenarios")
    shutil.copytree(BENCHMARK / "diagnostics/sc005", tmp_path / "diagnostics/sc005")
    path = tmp_path / "scenarios/SC-001/reference.json"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="differs from current"):
        verify_manifest(manifest, tmp_path)
    path.rename(path.with_suffix(".bak"))
    with pytest.raises(FileNotFoundError):
        build_manifest(tmp_path)


def test_staging_manifest_reference_commit_is_historical(manifest):
    historical = deepcopy(manifest)
    historical["workspace_head_commit"] = "9066e1e64f705f1337aa30e94548113f72942912"
    payload = {key: value for key, value in historical.items() if key != "manifest_sha256"}
    historical["manifest_sha256"] = identity(payload)
    assert verify_manifest(historical) == historical
