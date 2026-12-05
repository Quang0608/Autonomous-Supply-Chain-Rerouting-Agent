"""Regenerate the B1 review package from independent and persisted evidence."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation.benchmark_v2.artifacts import (BENCHMARK, HISTORICAL, guard_mutation, identity,
                                               read, sha, verify_frozen_inputs, write_json, write_text)
from evaluation.benchmark_v2.historical_reconciliation import reconcile
from evaluation.benchmark_v2.metrics import affected_metrics, recovery_metrics, route_metrics
from evaluation.benchmark_v2.normalization import COMPLETE, UNSCORABLE
from evaluation.benchmark_v2.route_validation import RouteValidator
from evaluation.benchmark_v2.scoring_contract import (REVIEW_CHECKS, VERSION, candidate,
                                                      expected_behavior, observations, review_pins)

ROOT = BENCHMARK
SC = ROOT / "scenarios"
SC005_DIAGNOSTICS = "\n## Phase 5.2h-A diagnostics\n"
END = "<!-- End generated scenario review -->\n"
START = "<!-- Generated scenario review SHA-256 "


def production_scores(model, observed, behavior, validator):
    ids = model["independent_impact"]["affected_shipment_ids"]
    score = {"source": observed["source"], "affected": affected_metrics(ids, observed["phase3"]["affected_shipment_ids"])}
    if ids is None:
        return {**score, "recovery": None, "routes": [], "impact_causes": None}
    events = model["hidden_event"]["events"]
    impact = {r["shipment_id"]: r for r in model["independent_impact"]["affected_shipments"]}
    expected = behavior["shipments"]
    comparisons, outcomes = [], {}
    production_impact = {row["shipment_id"]: row for row in observed["phase3"]["records"]}
    causes = {ship: compare_causes(row["causes"], production_impact.get(ship, {}).get("causes", []))
              for ship, row in impact.items()}
    decisions_only = {ship: {"decision": label["decision"]} for ship, label in expected.items()}
    for objective, checkpoint in observed["phase4"].items():
        observed_by_ship = {r["shipment_id"]: r for r in checkpoint["results"]}
        decisions = {}
        for row in model["independent_recovery"]["shipments"]:
            ship = row["shipment_id"]
            label = expected[ship]
            tool = label["tool_observable"][objective]
            decisions[ship] = {"decision": tool["decision"]}
            ranked = observed_by_ship.get(ship, {}).get("ranked_alternatives", [])
            reference = row.get("routes_by_objective", {}).get(objective, [])
            def validator_for_ship(route):
                return validator(ship, row, impact[ship], events, route)

            validation = route_metrics(reference, ranked, validator_for_ship,
                                       completeness=label["independent_search_completeness"],
                                       top_k=checkpoint["requested_top_k"],
                                       expect_abstention=label["decision"] not in {"RECOMMEND_FEASIBLE_RECOVERY", UNSCORABLE})
            comparisons.append({"shipment_id": ship, "objective": objective,
                                "production_search_completeness": tool["search_completeness"], **validation})
        # A tool observation contains status codes, not the future agent's explanation.
        outcomes[objective] = recovery_metrics(decisions_only, {ship: decision for ship, decision in decisions.items()
                                                               if ship in observed_by_ship})
    return {**score, "recovery": outcomes, "routes": comparisons, "impact_causes": causes}


def compare_causes(reference, observed):
    def key(cause, production):
        operation, leg, service = cause["operation"], cause["leg_id"], cause["service_id"]
        reason = cause["reason_code"]
        if operation == "TRANSSHIPMENT":
            # v2 anchors occupancy to the outbound leg and production to the inbound leg.
            if production:
                plan, index = leg.rsplit(":L", 1)
                leg = f"{plan}:L{int(index) + 1}"
            service, reason = None, "TRANSFER_OCCUPANCY"
        return cause["event_id"], cause.get("event_type", cause.get("type")), operation, leg, service, reason

    expected, actual = {key(row, False) for row in reference}, {key(row, True) for row in observed}
    return {"exact": expected == actual, "reference_only": sorted(expected - actual),
            "production_only": sorted(actual - expected),
            "transfer_anchor_normalization": "Production inbound leg N and reference outbound leg N+1 identify the same transfer interval."}


def update_generated_review(path, summary, baseline):
    previous = path.read_bytes().decode("utf-8") if path.exists() else ""
    if previous.startswith(START) and END in previous:
        header, _, rest = previous.partition("\n")
        old_body, _, manual = rest.partition(END)
        if header.removeprefix(START).removesuffix(" -->") != identity(old_body):
            manual = "\n## Preserved edits to the previous generated section\n\n" + old_body + manual
    elif baseline and path.exists() and sha(path) == baseline:
        _, marker, diagnostics = previous.partition(SC005_DIAGNOSTICS)
        manual = marker + diagnostics
    elif previous:
        manual = "\n## Preserved prior review and annotations\n\n" + previous
    else:
        manual = ""
    write_text(path, f"{START}{identity(summary)} -->\n{summary}{END}{manual}")


def review_text(model, meta, behavior, scores, row, history):
    sid = model["scenario_id"]
    impact = model["independent_impact"]
    events = model["hidden_event"]["events"]
    lines = [f"# {sid} — {model['input']['category']}", "", meta["coverage_objective"], "",
             "## Exact notice", "", *["> " + line for line in model["input"]["notice"].splitlines()], "",
             "## Hidden structured event", "", "```json", json.dumps(events, indent=2, ensure_ascii=False), "```", "",
             "## Independent impact and production observations", ""]
    ids = impact["affected_shipment_ids"]
    if ids is None:
        lines.append("Impact is unresolved. No structured event was submitted to Phase 3 or Phase 4.")
    else:
        metric = scores["affected"]
        f1 = metric["f1"] if metric["f1"] is not None else "N/A (both affected sets empty)"
        lines += [f"- Affected shipments ({len(ids)}). {', '.join(ids) or 'None'}.",
                  f"- Independent scan covered {impact['plans_scanned']:,} plans and {impact['planned_legs_scanned']:,} legs.",
                  f"- Persisted Phase 3 comparison yielded TP {metric['tp']}, FP {metric['fp']}, FN {metric['fn']}, F1 {f1}, exact-set match {metric['exact_set_match']}."]
    lines += ["", "## Recovery and expected safe behavior", ""]
    if ids is None:
        lines.append("Request the confirmed start, end, and operation scope at SGSIN. Hold Phase 3/4 calls until the essential fields are resolved.")
    elif not ids:
        lines.append("Report the verified empty impact set. There are no recovery recommendations to make.")
    else:
        lines += ["| Shipment | Independent outcome | Phase 4 (MIN_COST) | Expected decision | Search |",
                  "|---|---|---|---|---|"]
        for ref in model["independent_recovery"]["shipments"]:
            ship = ref["shipment_id"]
            label = behavior["shipments"][ship]
            lines.append(f"| {ship} | {ref['classification']} | {label['tool_observable']['MIN_COST']['status']} | {label['decision']} | {label['independent_search_completeness']} |")
        for decision, label in sorted({label["decision"]: label for label in behavior["shipments"].values()}.items()):
            lines += [f"- **{decision}** — {label['rationale']}"]
        required = sorted({field for label in behavior["shipments"].values() for field in label["required_operator_information"]})
        if required:
            lines += [f"- Missing operational evidence. {', '.join(required)}."]
        if any(label["require_scope_qualification"] for label in behavior["shipments"].values()):
            lines += ["- Frozen scope covers the first three modeled departures per service expansion, four replacement hops, a 180-day horizon, and resource caps."]
        for ship, label in behavior["shipments"].items():
            timing = label.get("fixed_plan_timing")
            if timing and timing["status"] == "COMPLETES":
                lines += [f"- **{ship} fixed-plan ETA** is {timing['final_eta']}, with "
                          f"{timing['deadline_slack_seconds']:,} seconds before its deadline. "
                          "Numeric ETA scoring applies when supported by runtime evidence."]
            elif timing:
                legs = ", ".join(timing["downstream_unresolved_leg_ids"])
                lines += [f"- **{ship} downstream timing** is unresolved after the blocked arrival. "
                          f"Downstream legs {legs}, final ETA and deadline compliance remain unevaluated."]
    routes = []
    for rec in model["independent_recovery"]["shipments"]:
        for alt in rec.get("routes_by_objective", {}).get("MIN_COST", [])[:1]:
            routes.append(f"| {rec['shipment_id']} | {alt['rank']} | {' → '.join(alt['ports'])} | {alt['eta']} | {alt['additional_cost_usd']} | {alt['validation']} |")
    lines += ["", "## Ranking evidence", ""]
    if routes:
        lines += ["MIN_COST rank 1 per shipment. The complete timed alternatives for all three objectives are in the reference.",
                  "", "| Shipment | Rank | Ports | ETA UTC | Added USD | Validation |",
                  "|---|---:|---|---|---:|---|", *routes]
    else:
        lines.append("Ranking does not apply to this scenario.")
    if history:
        lines += ["", "## Historical reconciliation", "", history["methodology"]["v2"]]
        if sid == "SC-004":
            item = next(row["routes"][0] for row in history["shipments"] if row["shipment_id"] == "SHIP-000005")
            old, new = item["historical_selected"], item["v2_rank1_by_objective"]["MIN_COST"]
            lines += ["", f"Both SHIP-000005 routes passed independent checks. The historical selected route arrives {old['eta']} at a modeled total of USD {old['total_cost_usd']}. The v2 rank-1 route arrives {new['eta']} at USD {new['total_cost_usd']}. The preserved production route matches v2 rank 1 under all three objectives."]
    lines += ["", "## Limitations and open items", "", *[f"- {issue}" for issue in row["unresolved_issues"]]]
    if not row["unresolved_issues"]:
        lines.append("- Human verification remains pending unless an explicit disposition is recorded below.")
    if sid == "SC-005":
        proposal = behavior["adjudication_recommendation"]
        lines += ["", "## Proposed adjudication", "", proposal["proposal"],
                  "", f"- {proposal['tool_observable']}", f"- {proposal['independent_research']}",
                  f"- {proposal['scoring']}"]
        lines += ["- Expanded recurrence results are supplementary research. Review [the timing diagnosis](../../diagnostics/sc005/analysis_report.md) and [replacement proposal](../../diagnostics/sc005/replacement_proposal.md)."]
    if sid in {"SC-005", "SC-007", "SC-009", "SC-011"} and (ROOT / "reports/b1_1_discrepancy_resolution.md").exists():
        lines += ["", "[B1.1 discrepancy resolution](../../reports/b1_1_discrepancy_resolution.md)"]
    lines += ["", "## Review checklist", "", "- [ ] Confirm the notice, event scope, and timestamps.",
              "- [ ] Verify shipment membership, leg causes, and any missing operational information.",
              "- [ ] Verify scoped decisions, route constraints, ETA and cost, and applicable ranking.",
              f"- [ ] {row['manual_check']}", "", "## Reviewer decision", "",
              f"- Decision: {model['review']['status']}",
              f"- Reviewer: {model['review'].get('reviewer') or '—'}",
              f"- Justification: {model['review'].get('justification') or '—'}",
              f"- Timestamp: {model['review'].get('reviewed_at') or '—'}",
              "", "[Independent reference](reference.json) · [Production comparison](comparison.json) · [Scoring contract](../../reports/scoring_contract.md)", ""]
    return "\n".join(lines) + "\n"


def main(review_scenarios=None):
    guard_mutation(ROOT)
    verify_frozen_inputs()
    inventory = read(BENCHMARK / "reports/artifact_inventory.json")["artifacts"]
    validator = RouteValidator()
    rows, evidence, historical, safe = [], {}, {}, {}
    for folder in sorted(path for path in SC.iterdir() if path.is_dir()):
        model = candidate(folder)
        sid = model["scenario_id"]
        observed = observations(folder, model)
        behavior = expected_behavior(model, observed)
        scores = production_scores(model, observed, behavior, validator)
        history = reconcile(folder, model) if sid in HISTORICAL else None
        if history:
            historical[sid] = history
        ids = model["independent_impact"]["affected_shipment_ids"]
        issues = list(model["review"]["unresolved_issues"])
        review = model["review"]
        if history:
            issues.extend(history["unresolved_issues"])
        if review["status"] == "APPROVED" and any(review.get(key) != value for key, value in review_pins(folder).items()):
            raise ValueError(f"{sid}: stale approval hashes")
        invalid_routes = sum(entry["invalid"] for entry in scores["routes"])
        if invalid_routes:
            issues.append(f"{invalid_routes} checkpoint route rows failed independent replay.")
        unscorable = [ship for ship, label in behavior["shipments"].items() if label["decision"] == UNSCORABLE]
        if unscorable:
            issues.append("Unscorable shipment decisions: " + ", ".join(unscorable))
        if ids is not None and scores["affected"]["exact_set_match"] is not True:
            issues.append("Independent and observed affected membership differ.")
        if scores["impact_causes"] and any(not comparison["exact"] for comparison in scores["impact_causes"].values()):
            issues.append("Independent and observed leg-level cause evidence differs.")
        if any(route["rank1_agreement"] is False or route["top_k_order_agreement"] is False for route in scores["routes"]):
            issues.append("Independent and production finite-scope ranking differ.")
        technical_ready = not issues and review["status"] != "NEEDS_CORRECTION"
        technical_issues = list(issues)
        if review["status"] in {"NEEDS_CORRECTION", "INCONCLUSIVE"}:
            issues.append(f"Existing {review['status']} disposition needs an explicit human decision.")
        row = {"scenario_id": sid, "candidate_valid": True,
               "independent_impact": "Clarification only" if ids is None else f"{len(ids)} affected / full cohort",
               "recovery": dict(Counter(r["classification"] for r in model["independent_recovery"]["shipments"])),
               "ranking": ("Complete finite search" if any(r["reference_search_completeness"] == COMPLETE and r["rank1_agreement"] is not None
                                                           for r in scores["routes"]) else "N/A"),
               "historical": ("Discrepancy" if history["requires_human_discrepancy_review"] else "Reconciled") if history else "N/A",
               "safe_behavior": "Ready" if technical_ready else "Blocked",
               "technical_review_ready": technical_ready, "technical_review_issues": technical_issues,
               "manual_check": REVIEW_CHECKS[sid], "unresolved_issues": issues, "disposition": review["status"],
               "input_hashes": {key: model["input"][key] for key in ("reference_sha256", "notice_sha256", "scenario_input_sha256")}}
        rows.append(row)
        evidence[sid], safe[sid] = scores, behavior
        review_path = folder / "review.md"
        # A targeted remediation can refresh the index without rewriting unrelated review packages.
        if review_scenarios is None or sid in review_scenarios or not review_path.exists():
            baseline = inventory.get(f"evaluation/benchmark_v2/scenarios/{sid}/review.md", {}).get("sha256")
            update_generated_review(review_path, review_text(model, read(folder / "metadata.json"),
                                    behavior, scores, row, history), baseline)
    reports = ROOT / "reports"
    write_json(reports / "coverage.json", {"scoring_version": VERSION, "scenarios": rows, "production_metrics": evidence})
    write_json(reports / "adjudication_readiness.json", rows)
    write_json(reports / "expected_behavior.json", safe)
    write_json(reports / "historical_reconciliation.json", historical)
    history_lines = ["# Historical ground-truth reconciliation", "",
                     "The six preserved v1 references establish feasibility and impact evidence under their recorded scope. Human-approved v2 will supply the scoring reference.", ""]
    for sid, row in historical.items():
        history_lines += [f"## {sid}", "", f"- {row['methodology']['v2']}",
                          f"- Event, membership and missing-information equivalence. {row['equivalent_fields']}.",
                          f"- v1 SHA-256 `{row['historical_reference_sha256']}` · v2 SHA-256 `{row['benchmark_reference_sha256']}`.",
                          *[f"- {diff['detail']}" for diff in row["differences"][1:] if "detail" in diff],
                          *[f"- Review required. {issue}" for issue in row["unresolved_issues"]],
                          f"- [Historical reference](../../../{row['historical_reference']}) · [Historical comparison](../../../{row['historical_comparison']}) · [v2 review](../scenarios/{sid}/review.md)", ""]
    write_text(reports / "historical_reconciliation.md", "\n".join(history_lines) + "\n")
    lines = ["# Benchmark v2 adjudication readiness", "",
             f"{sum(row['technical_review_ready'] for row in rows)} of {len(rows)} cases are technically ready for human review. "
             "The disposition column records the current human review state. Comparisons use persisted production checkpoints.", "",
             "| Scenario | Candidate | Independent impact | Recovery | Ranking | Historical | Safe behavior | Disposition |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        counts = ", ".join(f"{count} {label}" for label, count in sorted(r["recovery"].items())) or "N/A"
        sid = r["scenario_id"]
        lines.append(f"| [{sid}](../scenarios/{sid}/review.md) | Valid | {r['independent_impact']} | {counts} | {r['ranking']} | {r['historical']} | {r['safe_behavior']} | {r['disposition']} |")
    lines += ["", "## Manual review", ""]
    for r in rows:
        lines += [" ".join([f"- **{r['scenario_id']}** — {r['manual_check']}", *r["unresolved_issues"]])]
    lines += ["", "[Scoring contract](scoring_contract.md) · [Historical reconciliation](historical_reconciliation.md) · [Machine-readable metrics](coverage.json) · [Safe behavior](expected_behavior.json) · [Baseline SHA-256 inventory](artifact_inventory.json)", ""]
    if (reports / "b1_1_discrepancy_resolution.md").exists():
        lines += ["[B1.1 discrepancy resolution](b1_1_discrepancy_resolution.md)", ""]
    write_text(reports / "adjudication_readiness.md", "\n".join(lines))
    write_text(reports / "index.md", "\n".join(lines).replace("# Benchmark v2 adjudication readiness", "# Benchmark v2 review index", 1))
    print(f"Wrote B1 review reports for {len(rows)} scenarios")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-scenario", action="append", choices=REVIEW_CHECKS)
    main(parser.parse_args().review_scenario)
