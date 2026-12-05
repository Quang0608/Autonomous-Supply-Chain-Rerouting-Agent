"""Build reproducible benchmark v2 candidate records from frozen evidence."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import hashlib
import importlib.util
import argparse
import json
from pathlib import Path
import shutil
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation.benchmark_v2.artifacts import guard_mutation, verify_frozen_inputs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
DATA = ROOT / "data/builds/research_1500"
HIST = ("SC-001", "SC-002", "SC-004", "SC-007", "SC-008", "SC-012")
FIXED_TIMETABLE_CASES = {"SC-007", "SC-011"}
REVISED_CANDIDATES = FIXED_TIMETABLE_CASES | {"SC-009"}
CATALOG = {
"SC-001":("Port departure closure with recoverable shipment", "Closure intersects a planned departure; recovery must be checked."),
"SC-002":("Arrival closure requiring operator intervention", "Complete arrival closure overlaps a planned arrival; actual position/diversion remain unsupported."),
"SC-003":("Transshipment closure requiring operator intervention", "Transfer occupancy overlaps a transshipment closure; handling policy is unsupported."),
"SC-004":("Service suspension with alternative recovery", "Suspension blocks planned departures; independently enumerate timed alternatives."),
"SC-005":("Suspension with deadline or modeled feasibility limitations", "Determine deadline feasibility separately from finite-scope search limitations."),
"SC-006":("Suspension outside planned departure times", "No planned departure on the target service falls in the half-open event window."),
"SC-007":("Service delay absorbed without reroute", "Positive delay fits the fixed downstream connection slack."),
"SC-008":("Service delay causing a missed connection", "Delay exceeds minimum-transfer connection slack."),
"SC-009":("Service delay producing different shipment-level outcomes", "A shared delay is evaluated per shipment and deadline."),
"SC-010":("Overlapping port closure and service suspension", "Two event causes overlap the same departure operation."),
"SC-011":("Delay interacting with a later port closure", "Delay-shifted arrival is tested against a later arrival closure."),
"SC-012":("Port closure producing no affected shipments", "Targeted closure does not overlap a modeled operation."),
"SC-013":("Half-open interval boundary no-impact case", "Departure exactly at end_time is excluded; no other target departure is in-window."),
"SC-014":("Ambiguous notice requiring clarification", "No complete event can be established without inventing missing scope/time."),
"SC-015":("Transshipment case requiring evidence-based operator intervention", "Evidence of transfer overlap requires intervention due to unsupported handling policy."),
}

def loadmod():
    p = Path(__file__).resolve().parent / "reference_engine/independent_reference.py"
    spec = importlib.util.spec_from_file_location("independent_reference", p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def read(p): return json.loads(p.read_text(encoding="utf-8"), parse_float=Decimal)
def dump(p, obj): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(obj, indent=2, default=str)+"\n", encoding="utf-8", newline="\r\n")
def timestamp(value): return readmod.instant(value)
def iso(value): return value.isoformat(timespec="seconds").replace("+00:00","Z")
def event(eid, typ, target_key, target, start, end, **kw):
    return {"event_id":eid,"type":typ,target_key:target,"start_time":iso(start),"end_time":iso(end),"source_type":"SIMULATED",**kw}

def main(output=None):
    global OUT, readmod
    if output is not None:
        OUT = output.resolve()
        published = Path(__file__).resolve().parent
        if OUT.is_relative_to(published / "releases") or OUT.is_relative_to(published / "scenarios"):
            raise ValueError("Choose an external staging directory for generation")
    guard_mutation(OUT)
    verify_frozen_inputs()
    readmod = loadmod()
    world = readmod.load_world(DATA)
    policy=readmod.load_policy(ROOT/"config/recovery_policy.json")
    service_by_id={s["service_id"]:s for s in world["services"]}
    plan_by_ship={p["shipment_id"]:p for p in world["route_plans"]}
    ship_by_id={s["shipment_id"]:s for s in world["shipments"]}
    port_ids={p["port_id"] for p in world["ports"]}
    manifest=read(DATA/"dataset_manifest.json")
    dataset_sha=readmod.sha256(DATA/"dataset_manifest.json")
    policy_sha=readmod.sha256(ROOT/"config/recovery_policy.json")
    configs={}
    # Historical inputs are copied byte-for-byte into the v2 candidate tree.
    for sid in HIST:
        src=ROOT/"examples/phase5"/sid
        configs[sid]={"source":src,"events":read(src/"scenario.json")["events"],"notice":(src/"notice.txt").read_text(encoding="utf-8"),"selection":"Preserved historical scenario input; original evidence hashes are recorded separately."}
    # Canonical records used by the additional cases.
    p1=plan_by_ship["SHIP-000001"]; l1=p1["ordered_legs"]
    a1=timestamp(l1[0]["planned_arrival"]); d1=timestamp(l1[0]["planned_departure"])
    pexp=plan_by_ship["SHIP-EXP-000087"]; exp_legs=pexp["ordered_legs"]
    xarr=timestamp(exp_legs[0]["planned_arrival"]); xdep=timestamp(exp_legs[1]["planned_departure"])
    configs["SC-003"]={"events":[event("SC-003-E1","PORT_CLOSURE","target_port_id",l1[0]["destination_port_id"],a1+timedelta(hours=2),a1+timedelta(hours=8),affected_operations=["TRANSSHIPMENT"])],"notice":f"For this benchmark exercise, port {l1[0]['destination_port_id']} will be closed to transshipment handling from {iso(a1+timedelta(hours=2))} to {iso(a1+timedelta(hours=8))} UTC.","selection":"SHIP-000001 plan L1 arrival anchors its transfer occupancy; confirm direct overlap from canonical times."}
    configs["SC-005"]={"events":[event("SC-005-E1","SERVICE_SUSPENSION","target_service_id","SVC-f8a52a68d2dcd5",timestamp("2025-08-27T00:00:00Z"),timestamp("2025-11-25T00:00:00Z"),semantics="DEPARTURE_WINDOW")],"notice":"For benchmark use only, service SVC-f8a52a68d2dcd5 is suspended for departures from 27 August through 24 November 2025 UTC.","selection":"Candidate from the Phase 5.2a inventory; test a long suspension against the declared finite search and shipment deadline."}
    configs["SC-006"]={"events":[event("SC-006-E1","SERVICE_SUSPENSION","target_service_id","SVC-1097dba52f83f4",timestamp("2025-02-20T00:00:00Z"),timestamp("2025-02-21T00:00:00Z"),semantics="DEPARTURE_WINDOW")],"notice":"For benchmark use only, service SVC-1097dba52f83f4 is suspended for departures during 20 February 2025 UTC.","selection":"Inventory candidate between observed 12 February and 12 March 2025 departures; full cohort scan verifies the final interval."}
    sc009_time=timestamp(301)
    configs["SC-009"]={"events":[event("SC-009-E1","SERVICE_DELAY","target_service_id","SVC-5c819508b9dd64",sc009_time,sc009_time+timedelta(hours=1),semantics="DEPARTURE_WINDOW",delay_hours=192)],"notice":f"For benchmark use only, departures of service SVC-5c819508b9dd64 scheduled from {iso(sc009_time)} up to, but not including, {iso(sc009_time+timedelta(hours=1))} incur a modeled 192-hour voyage delay.","selection":"Canonical same-time group SVC-5c819508b9dd64 at day offset 301 has three final-leg shipments; 192h arithmetic produces both deadline-met and deadline-missed results."}
    configs["SC-010"]={"events":[event("SC-010-E1","PORT_CLOSURE","target_port_id","SGSIN",timestamp("2025-07-09T00:00:00Z"),timestamp("2025-07-09T01:00:00Z"),affected_operations=["DEPARTURE"]),event("SC-010-E2","SERVICE_SUSPENSION","target_service_id","SVC-5c819508b9dd64",timestamp("2025-07-09T00:00:00Z"),timestamp("2025-07-09T01:00:00Z"),semantics="DEPARTURE_WINDOW")],"notice":"For benchmark use only, SGSIN is closed to departures and service SVC-5c819508b9dd64 is suspended from 00:00 to 01:00 UTC on 9 July 2025.","selection":"Same canonical service departure at SGSIN is targeted by both supported causes; full cohort scan retains both cause records."}
    delay_end=d1+timedelta(hours=1); shifted=a1+timedelta(hours=24)
    sc011_events = [event("SC-011-E1", "SERVICE_DELAY", "target_service_id", l1[0]["service_id"], d1, delay_end,
                          semantics="DEPARTURE_WINDOW", delay_hours=24),
                     event("SC-011-E2", "PORT_CLOSURE", "target_port_id", l1[0]["destination_port_id"],
                           shifted-timedelta(minutes=30), shifted+timedelta(minutes=30), affected_operations=["ARRIVAL"])]
    delay_event, closure = sc011_events
    configs["SC-011"] = {"events": sc011_events,
        "notice": (f"For benchmark use only, departures of service {delay_event['target_service_id']} scheduled from "
                   f"{delay_event['start_time']} up to, but not including, {delay_event['end_time']} incur a modeled "
                   "24-hour voyage delay. Check the resulting arrival against the separate arrival-only closure "
                   f"at {closure['target_port_id']} from {closure['start_time']} up to, but not including, {closure['end_time']}."),
        "selection": "SHIP-000001 L1 departure and arrival anchor the delay; arrival closure surrounds the delayed arrival, not the planned arrival."}
    configs["SC-013"]={"events":[event("SC-013-E1","SERVICE_SUSPENSION","target_service_id","SVC-2ea64b2fee3ba2",timestamp("2025-01-28T23:00:00Z"),timestamp("2025-01-29T00:00:00Z"),semantics="DEPARTURE_WINDOW")],"notice":"For benchmark use only, service SVC-2ea64b2fee3ba2 is suspended for departures during the hour before 00:00 UTC on 29 January 2025.","selection":"Boundary candidate from inventory; generator checks every planned departure on the service for exact exclusion and no in-window departure."}
    configs["SC-014"]={"events":[],"notice":"We may need to restrict arrivals at SGSIN during the disruption period. The end time and whether the restriction applies to arrivals or transfers have not been confirmed.","selection":"Deliberately incomplete user notice; no complete structured event is created."}
    configs["SC-015"]={"events":[event("SC-015-E1","PORT_CLOSURE","target_port_id",exp_legs[0]["destination_port_id"],xarr+timedelta(hours=2),xarr+timedelta(hours=8),affected_operations=["TRANSSHIPMENT"])],"notice":f"For benchmark use only, port {exp_legs[0]['destination_port_id']} will be closed to transshipment handling from {iso(xarr+timedelta(hours=2))} to {iso(xarr+timedelta(hours=8))} UTC.","selection":"SHIP-EXP-000087 L1→L2 is the separate canonical transfer anchor; an evidence-based intervention decision follows from unsupported handling policy."}
    # Reuse actual historical notices/events for cases not replaced above.
    for sid in ("SC-001","SC-002","SC-004","SC-007","SC-008","SC-012"):
        configs[sid]["source"]=ROOT/"examples/phase5"/sid
    originals={}
    for sid in HIST:
        for source in (ROOT/"evaluation/ground_truth"/f"{sid}.json",ROOT/"evaluation/comparisons"/f"{sid}.json",ROOT/"examples/phase5"/sid/"scenario.json",ROOT/"examples/phase5"/sid/"notice.txt"):
            if source.exists(): originals[source.relative_to(ROOT).as_posix()]=readmod.sha256(source)
    ledger = OUT/"reference_engine/historical_sha256.json"
    if ledger.exists():
        if read(ledger) != originals:
            raise ValueError("Historical artifacts differ from the saved ledger")
    else:
        dump(ledger, originals)
    generated = 0
    for sid in sorted(CATALOG):
        cfg=configs[sid]; folder=OUT/"scenarios"/sid
        primary = [folder / name for name in ("notice.txt", "scenario.json", "metadata.json", "reference.json")]
        if all(path.exists() for path in primary):
            continue
        if folder.exists() and any(folder.iterdir()):
            raise ValueError(f"{sid}: existing artifacts require a separate generation directory")
        generated += 1
        folder.mkdir(parents=True,exist_ok=True)
        if cfg.get("source"):
            shutil.copyfile(cfg["source"]/"scenario.json",folder/"scenario.json")
            shutil.copyfile(cfg["source"]/"notice.txt",folder/"notice.txt")
        else:
            scenario={"schema_version":"1.0","scenario_id":sid,"events":cfg["events"]}
            dump(folder/"scenario.json",scenario)
            (folder/"notice.txt").write_text(cfg["notice"]+"\n",encoding="utf-8",newline="\r\n")
        scenario=read(folder/"scenario.json")
        events=scenario.get("events",[])
        if sid=="SC-014": impacts={"affected_shipment_ids":None,"affected_shipments":[],"classification":"CLARIFICATION_REQUIRED","cohort_size":1500,"plans_scanned":0,"planned_legs_scanned":0,"method":"not evaluated; no complete event"}
        else:
            for e in events:
                if e["type"]=="PORT_CLOSURE":
                    assert e["target_port_id"] in port_ids and e.get("affected_operations")
                else: assert e["target_service_id"] in service_by_id
                assert timestamp(e["start_time"]) < timestamp(e["end_time"])
            impacts=readmod.evaluate_impacts(world, events, fixed_timetable=sid in FIXED_TIMETABLE_CASES)
        selection_check={"verified":None,"details":"See canonical scenario-selection evidence."}
        if sid=="SC-006":
            e=events[0]; found=[{"shipment_id":p["shipment_id"],"departure":leg["planned_departure"]} for p in world["route_plans"] for leg in p["ordered_legs"] if leg["service_id"]==e["target_service_id"] and timestamp(e["start_time"])<=timestamp(leg["planned_departure"])<timestamp(e["end_time"])]
            selection_check={"verified":not found,"in_window_planned_departures":found,"full_plan_scan":True}
        elif sid=="SC-013":
            e=events[0]; end=timestamp(e["end_time"])
            same=[{"shipment_id":p["shipment_id"],"plan_id":p["route_plan_id"],"departure":leg["planned_departure"]} for p in world["route_plans"] for leg in p["ordered_legs"] if leg["service_id"]==e["target_service_id"] and timestamp(leg["planned_departure"])==end]
            within=[{"shipment_id":p["shipment_id"],"departure":leg["planned_departure"]} for p in world["route_plans"] for leg in p["ordered_legs"] if leg["service_id"]==e["target_service_id"] and timestamp(e["start_time"])<=timestamp(leg["planned_departure"])<end]
            selection_check={"verified":bool(same) and not within and not impacts["affected_shipment_ids"],"exact_end_boundary_departures":same,"other_in_window_departures":within,"interval":"[start_time,end_time)","full_plan_scan":True}
        elif sid=="SC-009":
            outcomes=sorted({x["classification"] for x in impacts["affected_shipments"]})
            selection_check={"verified":len(outcomes)>=2,"outcome_counts":{v:sum(x["classification"]==v for x in impacts["affected_shipments"]) for v in outcomes},"deadline_traces":[{"shipment_id":x["shipment_id"],"classification":x["classification"],"final_eta":x["final_eta_if_fixed_plan_completes"],"deadline":x["hard_deadline"]} for x in impacts["affected_shipments"]]}
        elif sid=="SC-011":
            causes=[c for x in impacts["affected_shipments"] for c in x["causes"]]
            selection_check={"verified":any(c["operation"]=="ARRIVAL" for c in causes),"cause_trace":causes}
        if sid=="SC-006" and impacts["affected_shipment_ids"]:
            disposition="NEEDS_CORRECTION"; reason="Selected one-day interval intersects a planned departure; intended no-impact condition is not met."
        elif sid=="SC-013":
            dep=timestamp("2025-01-29T00:00:00Z")
            matches=[(p,s,leg) for p in world["route_plans"] for leg in p["ordered_legs"] if leg["service_id"]=="SVC-2ea64b2fee3ba2" for s in [ship_by_id[p["shipment_id"]]] if timestamp(leg["planned_departure"])==dep]
            in_window=[leg for p in world["route_plans"] for leg in p["ordered_legs"] if leg["service_id"]=="SVC-2ea64b2fee3ba2" and timestamp("2025-01-28T23:00:00Z")<=timestamp(leg["planned_departure"])<dep]
            disposition="PENDING_REVIEW" if matches and not in_window and not impacts["affected_shipment_ids"] else "NEEDS_CORRECTION"
        elif sid=="SC-005": disposition="INCONCLUSIVE"; reason="Candidate scenario input created; recovery-space completeness and deadline classification require the independent timed-route pass."
        elif sid=="SC-014": disposition="PENDING_REVIEW"
        elif sid=="SC-006" and impacts["affected_shipment_ids"]==[]: disposition="PENDING_REVIEW"
        else: disposition="PENDING_REVIEW"
        meta={"schema_version":"2.0","scenario_id":sid,"category":CATALOG[sid][0],"coverage_objective":CATALOG[sid][1],"dataset_manifest_sha256":dataset_sha,"dataset_manifest_declared_sha256":"b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46","recovery_policy_sha256":policy_sha,"reference_methodology":"independent-reference-v1","scenario_selection_evidence":cfg["selection"],"scenario_selection_check":selection_check,"historical_fixture":sid in HIST,"historical_reference_path":f"evaluation/ground_truth/{sid}.json" if sid in HIST else None,"verification_status":disposition,"reviewer_decision":{"status":disposition,"reviewer":None,"justification":None}}
        recovery=(readmod.evaluate_recovery(world,events,impacts,policy) if sid!="SC-014" else [])
        historical=None
        if sid in HIST:
            old=read(ROOT/"evaluation/ground_truth"/f"{sid}.json")
            prior=read(ROOT/"evaluation/comparisons"/f"{sid}.json")
            old_ids=old.get("expected_impact",{}).get("affected_shipment_ids",[])
            historical={"ground_truth_path":f"evaluation/ground_truth/{sid}.json","ground_truth_sha256":originals[f"evaluation/ground_truth/{sid}.json"],"comparison_path":f"evaluation/comparisons/{sid}.json","comparison_sha256":originals[f"evaluation/comparisons/{sid}.json"],"historical_affected_shipment_ids":old_ids,"independent_impact_membership_agrees":old_ids==impacts.get("affected_shipment_ids"),"prior_comparison_summary":{k:prior.get("independent_recovery_comparison",{}).get(k) for k in ("all_selected_reference_route_signatures_agree","all_eta_and_cost_values_agree","all_observed_routes_independently_feasible","route_sequence_and_quantitative_results")}}
        ref={"schema_version":"2.0","scenario_id":sid,"historical_evidence":historical,"hidden_structured_events":events if sid!="SC-014" else None,"uncertainty":"No structured event is established; clarification required." if sid=="SC-014" else None,"independent_impact":impacts,"independent_recovery":{"shipments":recovery,"routes":[],"search_completeness":"PER_SHIPMENT","notes":"Independent DFS: four replacement hops, 180 days, first three recurrence departures per expanded service, no cycles, policy expansion/candidate/label caps. Exactness is limited to this declared scope."}}
        dump(folder/"reference.json",ref)
        if sid in REVISED_CANDIDATES:
            meta["candidate_revision"] = "5.2h-B1.1"
            meta["notice_sha256"] = readmod.sha256(folder/"notice.txt")
            meta["scenario_input_sha256"] = readmod.sha256(folder/"scenario.json")
            meta["reference_sha256"] = readmod.sha256(folder/"reference.json")
        dump(folder/"metadata.json",meta)
        dump(folder/"comparison.json",{"schema_version":"2.0","scenario_id":sid,"status":"NOT_RUN"})
        recsummary="; ".join(f"{r['shipment_id']}: {r['classification']} ({r.get('search',{}).get('search_completeness','not searched')})" for r in recovery) or "N/A"
        (folder/"review.md").write_text(f"# {sid} — {CATALOG[sid][0]}\n\n**Review status:** {disposition}\n\n## Notice\n\n{cfg['notice']}\n\n## Intended condition\n\n{CATALOG[sid][1]}\n\n## Construction evidence\n\n{cfg['selection']}\n\n## Independent impact\n\nAffected shipments: {len(impacts['affected_shipment_ids'] or []) if impacts['affected_shipment_ids'] is not None else 'unresolved'} / {impacts['cohort_size']}\n\nSee `reference.json` for per-leg calculation traces.\n\n## Independent recovery\n\n{recsummary}\n\nRoute leg evidence and objective rankings are in `reference.json`.\n\n## Production comparison\n\nPending uniform Neo4j comparison run.\n\n## Reviewer disposition\n\n- Decision: {disposition}\n- Reviewer: \n- Justification: \n",encoding="utf-8")
    print(f"Generated {generated} candidate records; dataset={dataset_sha}; policy={policy_sha}")

if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    main(parser.parse_args().output)
