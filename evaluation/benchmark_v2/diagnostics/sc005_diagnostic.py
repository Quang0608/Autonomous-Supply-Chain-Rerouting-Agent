"""Reproduce the SC-005 diagnosis from frozen JSON, one shipment at a time.

Run from the repository root with:
python -m evaluation.benchmark_v2.diagnostics.sc005_diagnostic
"""
from __future__ import annotations

import argparse
from collections import deque
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_EVEN
import json
from pathlib import Path

from ..reference_engine import independent_reference as ref
from ..artifacts import BENCHMARK, guard_mutation, read as read_artifact

BENCHMARK = Path(__file__).resolve().parents[1]
ROOT = BENCHMARK.parents[1]
DATA = ROOT / "data/builds/research_1500"
POLICY = ROOT / "config/recovery_policy.json"
SCENARIO = BENCHMARK / "scenarios/SC-005"
OUTPUT = Path(__file__).resolve().parent / "sc005"
OBJECTIVES = ("MIN_COST", "EARLIEST_ETA", "MIN_LEGS")
EXPANDED_LIMITS = {"max_expansions": 50000, "max_candidates": 100000, "max_labels_per_port": 25000}
COMPLETE = "EXHAUSTIVE_WITHIN_DECLARED_SCOPE"
DEPARTURE_BLOCK = "ACTIVE_DEPARTURE_OR_TRANSSHIPMENT_DISRUPTION"
FROZEN = {
    DATA / "dataset_manifest.json": "b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46",
    POLICY: "93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0",
    SCENARIO / "reference.json": "5c7f11bd75d6772de53ea58141e99a8546d7f7ef1a83adb1ddfe2c268efc88ee",
    SCENARIO / "scenario.json": "6a99e7773a7ea67eb8963f20cdb679b3f461c91a6f7651d0ffe119ef2ed94c1d",
    SCENARIO / "notice.txt": "db2bdd585c518918251c2d73c4570ae6df4c70a4dc92e9c23fc5dcffcb9cca7e",
    SCENARIO / "comparison.json": "1d7e56ed89f997b2524cda2221c6514cadecdb114a4244f8d59ca440f3ae23e8",
}
ORIGINAL_REVIEW_SHA256 = "4674f5bbd8c504d48c28f8d63204df64ce820c3b20a1e22e18d551ccdb9647f6"
ORIGINAL_METADATA_SHA256 = "f91e590d33ca48d2da8539fd761c6efc86b7215c2129c7314bd04a1a380b30ff"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def normalized(value):
    return json.loads(json.dumps(value, default=str))


def write(path, content):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8", newline="\n")
    temporary.replace(path)


def write_json(path, value):
    write(path, json.dumps(value, indent=2, default=str) + "\n")


def canonical_time(value):
    if isinstance(value, (int, float, Decimal)):
        microseconds = (Decimal(str(value)) * 86_400_000_000).to_integral_value(
            rounding=ROUND_HALF_EVEN
        )
        return ref.EPOCH + timedelta(microseconds=int(microseconds))
    return ref.instant(value)


def hours_between(later, earlier):
    delta = later - earlier
    microseconds = (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    return format((Decimal(microseconds) / 3_600_000_000).quantize(
        Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN
    ), "f")


def compatible(service, shipment):
    capacity = service.get("capacity_teu")
    return (shipment["cargo_class"] in (service.get("cargo_classes") or [])
            and capacity is not None and Decimal(str(shipment["cargo_teu"])) <= Decimal(str(capacity)))


def shortest_path(outgoing, start, destination, *, allow):
    """Complete directed BFS. A shortest path is simple and decides hop reachability."""
    queue = deque([(start, [])])
    visited = {start}
    while queue:
        port, path = queue.popleft()
        if port == destination:
            return path
        for edge in outgoing.get(port, ()):
            next_port = edge["destination_port_id"]
            if next_port not in visited and allow(edge):
                visited.add(next_port)
                queue.append((next_port, path + [edge["service_id"]]))
    return None


def graph_evidence(outgoing, start, shipment, event, hop_bound):
    target = event["target_service_id"]
    destination = shipment["destination_port_id"]
    filters = {
        "directed": lambda s: True,
        "without_suspended_service": lambda s: s["service_id"] != target,
        "cargo_capacity_compatible": lambda s: compatible(s, shipment),
        "compatible_without_suspended_service": lambda s: s["service_id"] != target and compatible(s, shipment),
    }
    paths = {}
    for name, allow in filters.items():
        path = shortest_path(outgoing, start, destination, allow=allow)
        paths[name] = {
            "shortest_service_sequence": path,
            "within_hop_bound": path is not None and len(path) <= hop_bound,
        }
    return {
        "method": "complete directed breadth-first reachability, ignoring timing",
        "max_replacement_hops": hop_bound,
        "cargo_class": shipment["cargo_class"],
        "cargo_teu": shipment["cargo_teu"],
        "paths": paths,
        "all_directed_paths_require_suspended_service": (
            paths["directed"]["shortest_service_sequence"] is not None
            and paths["without_suspended_service"]["shortest_service_sequence"] is None
        ),
    }


class RankedSample:
    """Keep the top five of each objective while streaming expanded candidates."""

    def __init__(self):
        self.pending = []
        self.ranked = {objective: [] for objective in OBJECTIVES}
        self.count = 0
        self.first_departure_etas = {}

    def add(self, route):
        self.count += 1
        self.pending.append(route)
        first = route["suffix"][0]
        key = first["service_id"], first["departure_time"]
        eta = route["eta"]
        self.first_departure_etas[key] = min(self.first_departure_etas.get(key, eta), eta)
        if len(self.pending) == 128:
            self.flush()

    def flush(self):
        for objective, ranked in self.ranked.items():
            self.ranked[objective] = ref.rank_itineraries(ranked + self.pending, objective)[:5]
        self.pending.clear()


def mode_result(ranked, count, stats, original, deadline):
    rankings = {
        objective: [
            {**route, "rank": rank,
             "delay_vs_original_hours": hours_between(ref.instant(route["eta"]), original),
             "deadline_slack_hours": hours_between(deadline, ref.instant(route["eta"])),
             "hours_past_deadline": hours_between(ref.instant(route["eta"]), deadline)
             if ref.instant(route["eta"]) > deadline else None}
            for rank, route in enumerate(ranked[objective], start=1)
        ]
        for objective in OBJECTIVES
    }
    return {"search": stats, "eligible_timed_itineraries_observed": count,
            "earliest_observed_eta": rankings["EARLIEST_ETA"][0]["eta"] if count else None,
            "rankings_provisional": stats["search_completeness"] != COMPLETE,
            "routes_by_objective": rankings}


def classify(modes, graph, departures, deadline):
    a, b, c, d = modes.values()
    categories = []
    if a["earliest_observed_eta"]:
        categories.append("FEASIBLE_WITHIN_BASE_POLICY")
    for hard, relaxed, scope in ((a, b, "BASE"), (c, d, "EXPANDED")):
        eta = relaxed["earliest_observed_eta"]
        if not hard["earliest_observed_eta"] and eta and ref.instant(eta) > deadline:
            if all(x["search"]["search_completeness"] == COMPLETE for x in (hard, relaxed)):
                categories.append(f"DEADLINE_BLOCKED_WITHIN_{scope}_SCOPE")
    if departures and all(all(x["blocked_by_event_ids"] for x in s["first_three_departures"])
                          for s in departures):
        categories.append("DEPARTURE_WINDOW_BLOCKED")
    paths = graph["paths"]
    if not paths["directed"]["within_hop_bound"]:
        categories.append("NO_DIRECTED_PATH_WITHIN_HOP_BOUND")
    elif not paths["cargo_capacity_compatible"]["within_hop_bound"]:
        categories.append("CARGO_OR_CAPACITY_BLOCKED")
    if not b["earliest_observed_eta"] and b["search"]["search_completeness"] == COMPLETE:
        if d["earliest_observed_eta"]:
            categories.append("EXCLUDED_BY_RECURRENCE_LOOKAHEAD")
        elif (d["search"]["search_completeness"] == COMPLETE
              and paths["cargo_capacity_compatible"]["within_hop_bound"]
              and not all(x["first_available_departure_within_horizon"] is False for x in departures)):
            categories.append("TRANSFER_OR_TEMPORAL_BLOCKED")
    if any(x["search"]["search_completeness"] != COMPLETE for x in modes.values()):
        categories.append("INCONCLUSIVE_SEARCH_LIMIT")
    return categories or ["NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE"]


def analyze_shipment(world, outgoing, shipment, plan, impact, events, policy, lookahead, expected):
    event, = events
    index, ready, arrival = ref.blocked_departure_state(shipment, plan, impact["causes"])
    start = plan["ordered_legs"][index]["origin_port_id"]
    deadline = canonical_time(shipment["delivery_deadline"])
    original = canonical_time(plan["ordered_legs"][-1]["planned_arrival"])
    horizon = ready + timedelta(days=policy["horizon_days"])
    graph = graph_evidence(outgoing, start, shipment, event, policy["max_hops"])
    modes = {}
    first_departure_witnesses = {}
    for name, hard, expanded in (("A", True, None), ("B", False, None),
                                 ("C_hard", True, lookahead), ("C_relaxed", False, lookahead)):
        sample = RankedSample()
        routes, stats = ref.enumerate_timed_routes(
            shipment, plan, index, ready, arrival if index else None, world["services"],
            events, {**policy, **EXPANDED_LIMITS} if expanded else policy,
            enforce_deadline=hard, expanded_lookahead=expanded,
            on_candidate=sample.add if expanded else None
        )
        if expanded:
            sample.flush()
            ranked = sample.ranked
            count = sample.count
        else:
            ranked = {obj: ref.rank_itineraries(routes, obj)[:5] for obj in OBJECTIVES}
            count = len(routes)
        modes[name] = mode_result(ranked, count, stats, original, deadline)
        if name == "A" and expected is not None:
            assert normalized(stats) == expected["search"], shipment["shipment_id"]
            for objective in OBJECTIVES:
                baseline_ranked = [
                    {**route, "rank": rank}
                    for rank, route in enumerate(ranked[objective], start=1)
                ]
                assert normalized(baseline_ranked) == expected["routes_by_objective"][objective], shipment["shipment_id"]
        if name == "C_relaxed":
            first_departure_witnesses = sample.first_departure_etas
    departures = []
    for service in outgoing.get(start, ()):
        service_id = service["service_id"]
        first_three = [
            {"departure": ref.utc(dep), "blocked_by_event_ids": ref._event_blocks(
                dep, start, service_id, arrival if index else None, events)}
            for dep in ref._departures(ready, service, {**policy, "departures_per_service": 3})
        ]
        resumption = max(ready, canonical_time(event["end_time"])) if service_id == event["target_service_id"] else ready
        first_available = next(ref._departures(resumption, service, policy))
        eta = first_departure_witnesses.get((service_id, ref.utc(first_available)))
        departures.append({
            "service_id": service_id, "destination_port_id": service["destination_port_id"],
            "frequency_days": service["departure_frequency_days"], "ready": ref.utc(ready),
            "cargo_class_allowed": shipment["cargo_class"] in (service.get("cargo_classes") or []),
            "individual_capacity_teu": service.get("capacity_teu"),
            "cargo_and_capacity_compatible": compatible(service, shipment),
            "first_three_departures": first_three,
            "earliest_available_departure": ref.utc(first_available),
            "first_available_departure_within_horizon": first_available <= horizon,
            "earliest_observed_completion_eta_from_that_departure_C_relaxed": eta,
            "connections_schedulable_from_that_departure_C_relaxed": (
                True if eta else False if modes["C_relaxed"]["search"]["search_completeness"] == COMPLETE else None
            ),
        })
    baseline_found = bool(modes["A"]["earliest_observed_eta"])
    baseline_classification = ("FEASIBLE_RECOVERY" if baseline_found
                               else "SEARCH_INCONCLUSIVE" if modes["A"]["search"]["search_limit_reached"]
                               else "NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE")
    if expected is not None:
        assert baseline_classification == expected["classification"], shipment["shipment_id"]
        assert ref.utc(ready) == expected["earliest_recovery_time"], shipment["shipment_id"]
        assert start == expected["recovery_port_id"], shipment["shipment_id"]
        assert [f'{plan["route_plan_id"]}:L{i+1}' for i in range(index)] == expected["completed_prefix_leg_ids"]
    return {
        "shipment_id": shipment["shipment_id"], "original_eta": ref.utc(original),
        "fixed_plan_eta_after_disruption": None,
        "fixed_plan_blocking_evidence": impact["causes"],
        "hard_deadline": ref.utc(deadline),
        "original_deadline_slack_hours": hours_between(deadline, original),
        "revised_eta": modes["A"]["earliest_observed_eta"],
        "delay_vs_original_hours": (
            hours_between(ref.instant(modes["A"]["earliest_observed_eta"]), original) if baseline_found else None
        ),
        "deadline_slack_hours": (
            hours_between(deadline, ref.instant(modes["A"]["earliest_observed_eta"])) if baseline_found else None
        ),
        "baseline_classification": baseline_classification,
        "recovery_port_id": start, "destination_port_id": shipment["destination_port_id"],
        "recovery_ready": ref.utc(ready), "horizon_end": ref.utc(horizon),
        "graph": graph, "outgoing_departures": departures, "modes": modes,
        "diagnostic_classifications": classify(modes, graph, departures, deadline),
    }

def verify_inputs():
    manifest = read(DATA / "dataset_manifest.json")
    history = read(BENCHMARK / "reference_engine/historical_sha256.json")
    pinned = {**FROZEN, **{DATA / name: digest for name, digest in manifest["canonical_file_sha256"].items()},
              **{ROOT / name: digest for name, digest in history.items()}}
    for path, digest in pinned.items():
        if ref.sha256(path) != digest:
            raise ValueError(f"Frozen evidence hash mismatch: {path}")
    return {path.relative_to(ROOT).as_posix(): digest for path, digest in sorted(pinned.items())}


def run(output, lookahead, resume):
    if output.resolve().is_relative_to(BENCHMARK):
        guard_mutation(BENCHMARK)
        if read_artifact(SCENARIO / "metadata.json")["reviewer_decision"]["status"] == "APPROVED":
            raise ValueError("Preserve approved SC-005 diagnostic evidence in place")
    hashes = verify_inputs()
    scenario = read(SCENARIO / "scenario.json")
    events = scenario["events"]
    world = ref.load_world(DATA)
    policy = ref.load_policy(POLICY)
    reference = read(SCENARIO / "reference.json")
    impacts = ref.evaluate_impacts(world, events)
    assert normalized(impacts) == normalized(reference["independent_impact"])
    expected = {row["shipment_id"]: row for row in reference["independent_recovery"]["shipments"]}
    shipments = {row["shipment_id"]: row for row in world["shipments"]}
    plans = {row["route_plan_id"]: row for row in world["route_plans"]}
    outgoing = {}
    for service in sorted(world["services"], key=lambda row: row["service_id"]):
        outgoing.setdefault(service["origin_port_id"], []).append(service)

    output.mkdir(parents=True, exist_ok=True)
    checkpoint = output / ".checkpoint.json"
    run_key = {
        "inputs": hashes, "lookahead": lookahead,
        "diagnostic_source": ref.sha256(Path(__file__)),
        "reference_engine_source": ref.sha256(Path(ref.__file__)),
    }
    records = {}
    if resume and checkpoint.exists():
        previous = read(checkpoint)
        if previous["run_key"] == run_key:
            records = previous["shipments"]
    for impact in sorted(impacts["affected_shipments"], key=lambda row: row["shipment_id"]):
        shipment_id = impact["shipment_id"]
        if shipment_id not in records:
            records[shipment_id] = normalized(analyze_shipment(
                world, outgoing, shipments[shipment_id], plans[impact["plan_id"]], impact,
                events, policy, lookahead, expected[shipment_id]
            ))
            write_json(checkpoint, {"run_key": run_key, "shipments": records})
        print(shipment_id, ", ".join(records[shipment_id]["diagnostic_classifications"]), flush=True)

    rows = list(records.values())
    recommendation = recommend(rows)
    inventory = {
        **hashes,
        "original_metadata.json": ORIGINAL_METADATA_SHA256,
        "original_review.md": ORIGINAL_REVIEW_SHA256,
    }
    write_json(output / "baseline.json", {
        "event": events[0], "affected_shipment_ids": impacts["affected_shipment_ids"],
        "plans_scanned": impacts["plans_scanned"], "planned_legs_scanned": impacts["planned_legs_scanned"],
        "frozen_policy": policy, "matched_original_reference": True, "sha256": inventory,
        "shipments": [{
            "shipment_id": row["shipment_id"], "original_eta": row["original_eta"],
            "hard_deadline": row["hard_deadline"], "classification": row["baseline_classification"],
            **row["modes"]["A"],
        } for row in rows],
    })
    write_json(output / "per_shipment_analysis.json", {
        "event": events[0], "expanded_lookahead": lookahead,
        "expanded_resource_limits": EXPANDED_LIMITS, "shipments": rows,
    })
    write_json(output / "recommendation.json", recommendation)
    write(output / "analysis_report.md", report(events[0], rows, lookahead, recommendation))
    proposal = find_proposal(world, events[0], impacts["affected_shipments"], shipments, plans, policy)
    if proposal:
        write(output / "replacement_proposal.md", proposal)
    if verify_inputs() != hashes:
        raise ValueError("Input hashes changed during the run")
    checkpoint.unlink()


def recommend(rows):
    deadline_base = [r["shipment_id"] for r in rows
                     if "DEADLINE_BLOCKED_WITHIN_BASE_SCOPE" in r["diagnostic_classifications"]]
    deadline_expanded = [r["shipment_id"] for r in rows
                         if "DEADLINE_BLOCKED_WITHIN_EXPANDED_SCOPE" in r["diagnostic_classifications"]]
    return {
        "recommendation": "PRESERVE_EVENT_REFINE_COVERAGE",
        "coverage_objective": (
            "Distinguish first-three-departure unavailability from deadline infeasibility "
            "under expanded recurrence, and retain a delayed recovery within the hard deadline."
            if deadline_expanded else "Evaluate bounded modeled recovery during a service suspension."
        ),
        "base_scope_deadline_blocked_shipments": deadline_base,
        "expanded_scope_deadline_blocked_shipments": deadline_expanded,
        "human_approval": "PENDING",
    }


def display_hours(value):
    return f"{Decimal(value):.2f}" if value is not None else "N/A"


def route_line(route):
    legs = " / ".join(
        f'{leg["service_id"]} {leg["origin_port_id"]} → {leg["destination_port_id"]}, '
        f'{leg["departure_time"]} → {leg["arrival_time"]} (${leg["modeled_cost_usd"]})'
        for leg in route["suffix"]
    )
    return (f'{legs}. Total ${route["total_cost_usd"]}, additional ${route["additional_cost_usd"]}. '
            f'Checks passed for {", ".join(route["validated_constraints"])}.')


def report(event, rows, lookahead, recommendation):
    stable_notes = [
        "A uses the frozen policy. B removes only the hard deadline. C expands recurrence with and without the deadline.",
        f'C examines up to {lookahead} recurrence departures per service expansion, within the same 180-day horizon.',
        f'C budgets {EXPANDED_LIMITS["max_expansions"]:,} expansions, {EXPANDED_LIMITS["max_candidates"]:,} completed candidates and {EXPANDED_LIMITS["max_labels_per_port"]:,} labels per port per shipment and mode.',
        "The C reachability bound skips branches with no compatible directed walk to the destination in the remaining hops. The independent timed search checks simple paths, cargo, individual capacity, transfer readiness and the half-open suspension.",
        "Model times use UTC at microsecond precision. Canonical original ETA and deadline are converted from decimal days using half-even microsecond rounding. Diagnostic hour differences use integer microseconds and Decimal, serialized to 12 decimal places and displayed to two. Deadline acceptance is inclusive.",
        "Every original fixed itinerary has a suspended departure and no final ETA after disruption. Revised ETA is populated for an on-time baseline recovery. Late otherwise-valid ETAs are labeled by mode.",
    ]
    lines = [
        "# SC-005 deadline and departure diagnosis", "",
        f'The suspension of `{event["target_service_id"]}` on INDMQ → SGSIN covers '
        f'[`{event["start_time"]}`, `{event["end_time"]}`). The independent scan identifies {len(rows)} shipments.',
        "", "## Search scopes", "", *[f"- {note}" for note in stable_notes], "",
        "## Timing comparison", "",
        "| Shipment | Original ETA | Hard deadline | A earliest on-time | B earliest observed | C hard earliest observed | C relaxed earliest observed | Delay (h) | Slack (h) | Diagnostic classifications |",
        "|---|---|---|---|---|---|---|---:|---:|---|",
    ]
    for row in rows:
        modes = row["modes"]
        eta_cells = [((mode["earliest_observed_eta"] or "N/A")
                      + (" (incomplete)" if mode["rankings_provisional"] else "")) for mode in modes.values()]
        source = next((key for key in ("A", "B", "C_hard", "C_relaxed")
                       if modes[key]["earliest_observed_eta"]), None)
        route = modes[source]["routes_by_objective"]["EARLIEST_ETA"][0] if source else {}
        metrics = [f'{display_hours(route.get(key))} ({source})' if source else "N/A"
                   for key in ("delay_vs_original_hours", "deadline_slack_hours")]
        cells = [row["shipment_id"], row["original_eta"], row["hard_deadline"], *eta_cells,
                 *metrics, ", ".join(row["diagnostic_classifications"])]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "## Search completion and itinerary counts", "",
              "Each cell gives retained or streamed candidate count and traversal status.", "",
              "| Shipment | A | B | C hard | C relaxed |", "|---|---|---|---|---|"]
    for row in rows:
        cells = []
        for mode in row["modes"].values():
            stats = mode["search"]
            status = stats.get("limit_hit", stats["search_completeness"])
            cells.append(f'{mode["eligible_timed_itineraries_observed"]} / {status}')
        lines.append("| " + " | ".join([row["shipment_id"], *cells]) + " |")
    lines += ["", "## Graph and departure evidence", "",
              "Per-shipment JSON includes complete directed reachability with and without the suspended service, "
              "shortest compatible graph paths, readiness, first three recurring departures, blocking event IDs, "
              "the first available departure and observed connection feasibility.", "",
              "## Earliest timed witnesses", "",
              "The JSON preserves up to five timed alternatives per objective and mode, with costs, constraints and search diagnostics.", ""]
    for row in rows:
        for name in ("A", "B", "C_hard", "C_relaxed"):
            mode = row["modes"][name]
            ranked = mode["routes_by_objective"]["EARLIEST_ETA"]
            if ranked:
                qualifier = "earliest observed" if mode["rankings_provisional"] else "earliest"
                lines.append(f'- **{row["shipment_id"]} / {name} ({qualifier})**. {route_line(ranked[0])}')
    lines += ["", "## Recommendation", "", recommendation["coverage_objective"],
              "", "Preserve the original event and baseline labels. Human approval is pending.", ""]
    return "\n".join(lines)


def find_proposal(world, event, impacts, shipments, plans, policy):
    """Try windows covering two recurrences from each affected planned departure."""
    target = next(s for s in world["services"] if s["service_id"] == event["target_service_id"])
    for impact in sorted(impacts, key=lambda row: row["shipment_id"]):
        shipment = shipments[impact["shipment_id"]]
        plan = plans[impact["plan_id"]]
        start = ref.instant(impact["causes"][0]["planned_departure"])
        end = start + timedelta(days=2 * float(target["departure_frequency_days"]))
        candidate = {**event, "event_id": "SC-005-PROPOSAL-E1", "start_time": ref.utc(start), "end_time": ref.utc(end)}
        causes = ref.event_causes(shipment, plan, [candidate], {target["service_id"]: target})
        index, ready, arrival = ref.blocked_departure_state(shipment, plan, causes)
        args = (shipment, plan, index, ready, arrival if index else None, world["services"], [candidate], policy)
        hard, stats = ref.enumerate_timed_routes(*args)
        if hard or stats["search_completeness"] != COMPLETE:
            continue
        relaxed, relaxed_stats = ref.enumerate_timed_routes(*args, enforce_deadline=False)
        if not relaxed or relaxed_stats["search_completeness"] != COMPLETE:
            continue
        witness = ref.rank_itineraries(relaxed, "EARLIEST_ETA")[0]
        deadline = canonical_time(shipment["delivery_deadline"])
        if ref.instant(witness["eta"]) <= deadline:
            continue
        cohort = ref.evaluate_impacts(world, [candidate])
        original = canonical_time(plan["ordered_legs"][-1]["planned_arrival"])
        return "\n".join([
            "# Optional SC-005 replacement proposal", "",
            "This separate candidate would place the deadline contrast inside the frozen first-three-departure scope. "
            "The recommendation is to preserve the existing event. Any replacement requires explicit human approval.", "",
            f'- Shipment `{shipment["shipment_id"]}` and service `{target["service_id"]}` '
            f'({target["origin_port_id"]} → {target["destination_port_id"]}).',
            f'- Proposed `SERVICE_SUSPENSION` with `DEPARTURE_WINDOW` semantics '
            f'in [`{ref.utc(start)}`, `{ref.utc(end)}`).',
            f'- Original ETA `{ref.utc(original)}`, hard deadline `{ref.utc(deadline)}`. '
            f'The cohort scan finds {len(cohort["affected_shipment_ids"])} affected shipments.',
            f'- Mode A exhausts {stats["expansions"]} expansions with zero on-time candidates. '
            f'Mode B exhausts {relaxed_stats["expansions"]} expansions with {len(relaxed)} candidates. '
            f'The earliest misses the deadline by {display_hours(hours_between(ref.instant(witness["eta"]), deadline))} hours.',
            f'- Earliest Mode B timed itinerary. {route_line(witness)}', "",
        ])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--lookahead", type=int, default=181)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not 3 <= args.lookahead <= 1000:
        parser.error("lookahead must be between 3 and 1000")
    run(args.output, args.lookahead, args.resume)


if __name__ == "__main__":
    main()
