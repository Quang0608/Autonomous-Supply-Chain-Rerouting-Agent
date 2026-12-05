"""Independent Phase 5.2g impact and finite-scope route reference calculations.

This module reads canonical records only. It deliberately does not import the
production Phase 3/4 analyzers or route validator.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path

EPOCH = datetime(2025, 1, 1, tzinfo=timezone.utc)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def instant(value):
    if isinstance(value, (int, float, Decimal)):
        return EPOCH + timedelta(days=float(value))
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"timezone required: {value}")
    return dt.astimezone(timezone.utc)


def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z").rstrip("0").replace(".Z", "Z")


def inside(t, start, end):
    return start <= t < end


def overlaps(a, b, start, end):
    return a < end and start < b


def load_world(dataset: Path):
    records = {name: json.loads((dataset / f"{name}.json").read_text(encoding="utf-8"), parse_float=Decimal)
               for name in ("ports", "services", "shipments", "route_plans")}
    return records


def event_causes(shipment, plan, events, service_by_id, *, fixed_timetable=False):
    """Reconstruct planned and propagated effects from explicit interval rules."""
    legs = plan["ordered_legs"]
    causes = []
    actual_arrival = None
    propagated_delay = timedelta(0)
    for i, leg in enumerate(legs):
        dep, planned_arr = instant(leg["planned_departure"]), instant(leg["planned_arrival"])
        delta = sum((Decimal(str(e["delay_hours"])) for e in events
                     if e["type"] == "SERVICE_DELAY" and e.get("target_service_id") == leg["service_id"]
                     and inside(dep, instant(e["start_time"]), instant(e["end_time"]))), Decimal(0))
        applied_delay = timedelta(seconds=float(delta * Decimal(3600)))
        actual_arrival = planned_arr + propagated_delay + applied_delay
        blocking = False
        arrival_blocked = False
        for event in events:
            start, end = instant(event["start_time"]), instant(event["end_time"])
            typ = event["type"]
            common = {"leg_id": f'{plan["route_plan_id"]}:L{i+1}', "leg_index": i,
                      "service_id": leg["service_id"], "planned_departure": utc(dep),
                      "planned_arrival": utc(planned_arr)}
            if typ == "PORT_CLOSURE":
                ops = event.get("affected_operations", [])
                if "DEPARTURE" in ops and leg["origin_port_id"] == event["target_port_id"] and inside(dep, start, end):
                    blocking = True
                    causes.append({**common, "event_id": event["event_id"], "type": typ,
                                   "operation": "DEPARTURE", "reason_code": "PORT_CLOSURE_DEPARTURE_OVERLAP",
                                   "calculation": f"{utc(dep)} in [{utc(start)}, {utc(end)})"})
                if not blocking and "ARRIVAL" in ops and leg["destination_port_id"] == event["target_port_id"] and inside(actual_arrival, start, end):
                    arrival_blocked = True
                    arrival_field = "modeled_arrival_before_closure_handling" if fixed_timetable else "actual_arrival"
                    causes.append({**common, "event_id": event["event_id"], "type": typ,
                                   "operation": "ARRIVAL", "reason_code": "PORT_CLOSURE_ARRIVAL_OVERLAP",
                                   arrival_field: utc(actual_arrival), "calculation": f"{utc(actual_arrival)} in [{utc(start)}, {utc(end)})"})
                if i and "TRANSSHIPMENT" in ops and leg["origin_port_id"] == event["target_port_id"]:
                    inbound = actual_arrival if actual_arrival is not None else instant(legs[i-1]["planned_arrival"])
                    inbound = instant(legs[i-1]["planned_arrival"]) + propagated_delay
                    if overlaps(inbound, dep, start, end):
                        causes.append({**common, "event_id": event["event_id"], "type": typ,
                                       "operation": "TRANSSHIPMENT", "reason_code": "PORT_CLOSURE_TRANSSHIPMENT_OVERLAP",
                                       "occupancy_start": utc(inbound), "occupancy_end": utc(dep),
                                       "calculation": f"[{utc(inbound)}, {utc(dep)}) intersects [{utc(start)}, {utc(end)})"})
            elif leg["service_id"] == event.get("target_service_id") and inside(dep, start, end):
                if typ == "SERVICE_SUSPENSION":
                    blocking = True
                    causes.append({**common, "event_id": event["event_id"], "type": typ,
                                   "operation": "DEPARTURE", "reason_code": "SERVICE_SUSPENSION_DEPARTURE_OVERLAP",
                                   "calculation": f"{utc(dep)} in [{utc(start)}, {utc(end)})"})
                elif typ == "SERVICE_DELAY" and Decimal(str(event["delay_hours"])) > 0:
                    causes.append({**common, "event_id": event["event_id"], "type": typ,
                                   "operation": "DEPARTURE", "reason_code": "SERVICE_DELAY_DEPARTURE_OVERLAP",
                                   "delay_hours": str(event["delay_hours"]),
                                   "calculation": f"{utc(dep)} in [{utc(start)}, {utc(end)}); delay={event['delay_hours']}h"})
        if blocking or (fixed_timetable and arrival_blocked):
            break
        if i + 1 < len(legs):
            nxt = legs[i+1]
            ready = actual_arrival + timedelta(hours=float(nxt.get("min_transfer_hours", 0)))
            next_dep = instant(nxt["planned_departure"])
            if ready > next_dep and delta:
                causes.append({"event_id": next((e["event_id"] for e in events if e["type"] == "SERVICE_DELAY" and e.get("target_service_id") == leg["service_id"]), ""),
                               "type": "SERVICE_DELAY", "operation": "DOWNSTREAM_CONNECTION",
                               "leg_id": f'{plan["route_plan_id"]}:L{i+2}', "leg_index": i+1,
                               "service_id": nxt["service_id"], "reason_code": "UNRESOLVED_CONNECTION",
                               "actual_inbound_arrival": utc(actual_arrival), "minimum_transfer_hours": nxt.get("min_transfer_hours", 0),
                               "earliest_ready": utc(ready), "fixed_departure": utc(next_dep)})
                break
            elif delta:
                causes.append({"event_id": next((e["event_id"] for e in events if e["type"] == "SERVICE_DELAY" and e.get("target_service_id") == leg["service_id"]), ""),
                               "type": "SERVICE_DELAY", "operation": "DOWNSTREAM_CONNECTION",
                               "leg_id": f'{plan["route_plan_id"]}:L{i+2}', "leg_index": i+1,
                               "service_id": nxt["service_id"], "reason_code": "RECOVERED_CONNECTION",
                               "actual_inbound_arrival": utc(actual_arrival), "minimum_transfer_hours": nxt.get("min_transfer_hours", 0),
                               "earliest_ready": utc(ready), "fixed_departure": utc(next_dep)})
            if ready <= next_dep and not fixed_timetable:
                propagated_delay += applied_delay
    return causes


def fixed_timetable_trace(shipment, plan, causes):
    """Trace a delay on fixed departures until a missed connection or blocked arrival."""
    legs = plan["ordered_legs"]
    timeline = []
    status = "COMPLETES"
    deadline = instant(shipment["delivery_deadline"])
    for index, leg in enumerate(legs):
        departure = instant(leg["planned_departure"])
        planned_arrival = instant(leg["planned_arrival"])
        leg_causes = [cause for cause in causes if cause["leg_index"] == index]
        delay = sum((Decimal(cause["delay_hours"]) for cause in leg_causes if "delay_hours" in cause), Decimal(0))
        projected_arrival = planned_arrival + timedelta(seconds=float(delay * 3600))
        blocked = any(cause["operation"] == "ARRIVAL" for cause in leg_causes)
        row = {"leg_id": f'{plan["route_plan_id"]}:L{index + 1}', "planned_departure": utc(departure),
               "fixed_departure": utc(departure), "planned_arrival": utc(planned_arrival),
               "actual_arrival": None if blocked else utc(projected_arrival), "applied_delay_hours": str(delay),
               "arrival_status": "BLOCKED_BY_ARRIVAL_CLOSURE" if blocked else "MODELED",
               "projected_arrival_before_closure_handling": utc(projected_arrival), "next_connection": None}
        timeline.append(row)
        if blocked:
            status = "UNRESOLVED_AFTER_BLOCKED_ARRIVAL"
            break
        if index + 1 < len(legs):
            following = legs[index + 1]
            transfer = Decimal(str(following.get("min_transfer_hours", 0)))
            ready = projected_arrival + timedelta(seconds=float(transfer * 3600))
            next_departure = instant(following["planned_departure"])
            row["next_connection"] = {"minimum_transfer_hours": str(transfer), "earliest_ready": utc(ready),
                                      "fixed_departure": utc(next_departure),
                                      "slack_seconds": (next_departure - ready).total_seconds()}
            if ready > next_departure:
                status = "MISSED_CONNECTION"
                break
    final_eta = projected_arrival if status == "COMPLETES" else None
    return {"modeled_timeline": timeline, "final_eta_if_fixed_plan_completes": utc(final_eta) if final_eta else None,
            "hard_deadline": utc(deadline),
            "hard_deadline_met_if_fixed_plan_completes": final_eta <= deadline if final_eta else None,
            "fixed_plan_timing": {"status": status,
                                  "deadline_slack_seconds": (deadline - final_eta).total_seconds() if final_eta else None,
                                  "downstream_unresolved_leg_ids": [f'{plan["route_plan_id"]}:L{i + 1}'
                                                                     for i in range(len(timeline), len(legs))]}}


def evaluate_impacts(world, events, *, fixed_timetable=False):
    # Keep the prior derivation available to reproduce untouched B1 artifacts.
    if fixed_timetable and any(event["type"] != "SERVICE_DELAY" and
                               (event["type"] != "PORT_CLOSURE" or event["affected_operations"] != ["ARRIVAL"])
                               for event in events):
        raise ValueError("The fixed timetable revision covers service delays and arrival-only closures")
    shipment_by_plan = {s["route_plan_id"]: s for s in world["shipments"]}
    service_by_id = {s["service_id"]: s for s in world["services"]}
    results, scanned_legs = [], 0
    for plan in world["route_plans"]:
        shipment = shipment_by_plan[plan["route_plan_id"]]
        scanned_legs += len(plan["ordered_legs"])
        causes = event_causes(shipment, plan, events, service_by_id, fixed_timetable=fixed_timetable)
        if causes:
            if fixed_timetable:
                trace = fixed_timetable_trace(shipment, plan, causes)
                status = {
                    "UNRESOLVED_AFTER_BLOCKED_ARRIVAL": "OPERATOR_INTERVENTION_REQUIRED",
                    "MISSED_CONNECTION": "MISSED_CONNECTION",
                    "COMPLETES": ("HARD_DEADLINE_MISSED" if trace["hard_deadline_met_if_fixed_plan_completes"] is False
                                  else "DELAY_ABSORBED"),
                }[trace["fixed_plan_timing"]["status"]]
                results.append({"shipment_id": shipment["shipment_id"], "plan_id": plan["route_plan_id"],
                                "causes": causes, **trace, "classification": status})
                continue
            carry=timedelta(0); final_eta=None; timeline=[]; missed=False
            for idx,leg in enumerate(plan["ordered_legs"]):
                dep=instant(leg["planned_departure"]); base_arr=instant(leg["planned_arrival"])
                blocked=any(c["leg_index"]==idx and c["operation"]=="DEPARTURE" and c["type"] in ("SERVICE_SUSPENSION","PORT_CLOSURE") for c in causes)
                if blocked: break
                delay=sum((Decimal(str(e["delay_hours"])) for e in events if e["type"]=="SERVICE_DELAY" and e.get("target_service_id")==leg["service_id"] and inside(dep,instant(e["start_time"]),instant(e["end_time"]))),Decimal(0))
                actual=base_arr+carry+timedelta(seconds=float(delay*Decimal(3600)))
                timeline.append({"leg_id":f'{plan["route_plan_id"]}:L{idx+1}',"planned_arrival":utc(base_arr),"actual_arrival":utc(actual),"applied_delay_hours":str(delay),"propagated_delay_seconds":int(carry.total_seconds())})
                final_eta=actual
                if idx+1<len(plan["ordered_legs"]):
                    nxt=plan["ordered_legs"][idx+1]
                    ready=actual+timedelta(hours=float(nxt.get("min_transfer_hours",0)))
                    if ready>instant(nxt["planned_departure"]): missed=True; break
                    carry+=timedelta(seconds=float(delay*Decimal(3600)))
            deadline=instant(shipment["delivery_deadline"])
            if any(x["operation"] in ("ARRIVAL","TRANSSHIPMENT") for x in causes): status="OPERATOR_INTERVENTION_REQUIRED"
            elif missed: status="MISSED_CONNECTION"
            elif final_eta is not None and final_eta>deadline: status="HARD_DEADLINE_MISSED"
            elif any(x["type"]=="SERVICE_DELAY" for x in causes): status="DELAY_ABSORBED"
            else: status="DISRUPTED"
            results.append({"shipment_id":shipment["shipment_id"],"plan_id":plan["route_plan_id"],"causes":causes,
                            "modeled_timeline":timeline,"final_eta_if_fixed_plan_completes":utc(final_eta) if final_eta else None,
                            "hard_deadline":utc(deadline),"hard_deadline_met_if_fixed_plan_completes":final_eta<=deadline if final_eta else None,
                            "classification":status})
    return {"affected_shipment_ids": sorted(x["shipment_id"] for x in results),
            "affected_shipments": results,
            "unaffected_shipment_count": len(world["shipments"])-len(results),
            "cohort_size": len(world["shipments"]), "plans_scanned": len(world["route_plans"]),
            "planned_legs_scanned": scanned_legs,
            "method": ("independent-fixed-timetable-v2" if fixed_timetable
                       else "independent-full-cohort-schedule-reconstruction-v1")}


def rank_itineraries(candidates, objective):
    def tie(row):
        cost = Decimal(str(row["additional_cost_usd"]))
        eta = row["eta"]
        legs = len(row["suffix"])
        services = tuple(x["service_id"] for x in row["suffix"])
        departures = tuple(x["departure_time"] for x in row["suffix"])
        return {"MIN_COST": (cost, eta, legs, services, departures),
                "EARLIEST_ETA": (eta, cost, legs, services, departures),
                "MIN_LEGS": (legs, cost, eta, services, departures)}[objective]
    return sorted(candidates, key=tie)


def _event_blocks(dep, origin, service_id, previous_arrival, events):
    blocked=[]
    for e in events:
        start,end=instant(e["start_time"]),instant(e["end_time"])
        if e["type"]=="SERVICE_SUSPENSION" and e.get("target_service_id")==service_id and inside(dep,start,end): blocked.append(e["event_id"])
        if e["type"]=="PORT_CLOSURE" and e.get("target_port_id")==origin:
            if "DEPARTURE" in e.get("affected_operations",[]) and inside(dep,start,end): blocked.append(e["event_id"])
            if previous_arrival and "TRANSSHIPMENT" in e.get("affected_operations",[]) and overlaps(previous_arrival,dep,start,end): blocked.append(e["event_id"])
    return blocked


def _departures(ready, service, policy):
    freq=Decimal(str(service["departure_frequency_days"]))
    anchor=Decimal(str(policy["departure_anchor_day"]))
    offset=Decimal(str((ready-EPOCH).total_seconds()))/Decimal(86400)
    first=((offset-anchor)/freq).to_integral_value(rounding=ROUND_CEILING)
    for i in range(int(policy["departures_per_service"])):
        yield EPOCH+timedelta(seconds=float((anchor+(int(first)+i)*freq)*Decimal(86400)))


def enumerate_timed_routes(shipment, plan, recovery_index, ready, prior_actual_arrival,
                           services, events, policy, *, enforce_deadline=True, expanded_lookahead=None, on_candidate=None):
    """DFS over directed simple paths and the declared recurring-departure scope."""
    outgoing={}
    for service in services: outgoing.setdefault(service["origin_port_id"],[]).append(service)
    for values in outgoing.values(): values.sort(key=lambda x:x["service_id"])
    horizon=ready+timedelta(days=int(policy["horizon_days"]))
    stats={"mode":"ranked-finite-scope-v1","expansions":0,"completed_candidates":0,
           "departures_per_service_expansion":int(policy["departures_per_service"]),
           "max_hops":int(policy["max_hops"]),"horizon_days":int(policy["horizon_days"]),
           "resource_limits":{"max_expansions":int(policy["max_expansions"]),"max_candidates":int(policy["max_candidates"]),"max_labels_per_port":int(policy["max_labels_per_port"])},"search_limit_reached":False}
    if expanded_lookahead is not None:
        if expanded_lookahead < int(policy["departures_per_service"]):
            raise ValueError("expanded lookahead must cover the frozen departure count")
        stats["mode"] = "sc005-expanded-departure-diagnostic-v1"
        stats["departures_per_service_expansion"] = expanded_lookahead
        stats["recurrence_lookahead_truncated"] = False
        departure_policy = {**policy, "departures_per_service": expanded_lookahead + 1}
    else:
        departure_policy = policy
        if not enforce_deadline:
            stats["mode"] = "sc005-deadline-relaxed-diagnostic-v1"
    if expanded_lookahead is not None or not enforce_deadline:
        stats["hard_deadline_enforced"] = enforce_deadline
    stats["rejected_candidate_counts"]={}
    stats["rejected_candidate_examples"]=[]
    stats["rejected_candidate_examples_limit"]=20
    def reject(reason,service,departure=None):
        stats["rejected_candidate_counts"][reason]=stats["rejected_candidate_counts"].get(reason,0)+1
        if len(stats["rejected_candidate_examples"])<stats["rejected_candidate_examples_limit"]:
            stats["rejected_candidate_examples"].append({"reason":reason,"service_id":service["service_id"],"origin":service["origin_port_id"],"destination":service["destination_port_id"],"departure":utc(departure) if departure else None})
        else: stats["rejected_candidate_examples_truncated"]=True
    results=[]; labels={}; start_port=plan["ordered_legs"][recovery_index]["origin_port_id"]
    shipment_class=shipment["cargo_class"]; teu=Decimal(str(shipment["cargo_teu"]))
    deadline=instant(shipment["delivery_deadline"])
    constraints = ["directed continuity", "recurrence departure", "transfer readiness",
                   "disruption windows", "cargo class", "individual capacity", "no cycle",
                   "hop bound", "horizon"]
    if enforce_deadline:
        constraints.append("hard deadline")

    # In expanded mode, skip branches with no remaining compatible directed
    # walk to the destination. Ignoring visited ports makes this a safe bound.
    reachable = [{shipment["destination_port_id"]}]
    if expanded_lookahead is not None:
        for _ in range(int(policy["max_hops"])):
            reachable.append(reachable[-1] | {
                s["origin_port_id"] for s in services
                if s["destination_port_id"] in reachable[-1]
                and shipment_class in (s.get("cargo_classes") or [])
                and s.get("capacity_teu") is not None
                and teu <= Decimal(str(s["capacity_teu"]))
            })

    def visit(port, time_ready, previous_arrival, path, visited):
        if stats["search_limit_reached"]: return
        if len(path)>=int(policy["max_hops"]): return
        stats["expansions"]+=1
        if stats["expansions"]>int(policy["max_expansions"]):
            stats["search_limit_reached"]=True
            if expanded_lookahead is not None: stats["limit_hit"] = "max_expansions"
            return
        labels[port]=labels.get(port,0)+1
        if labels[port]>int(policy["max_labels_per_port"]):
            stats["search_limit_reached"]=True
            if expanded_lookahead is not None: stats["limit_hit"] = "max_labels_per_port"
            return
        for service in outgoing.get(port,[]):
            dest=service["destination_port_id"]
            if dest in visited: reject("NO_CYCLE",service); continue
            if shipment_class not in (service.get("cargo_classes") or []): reject("CARGO_CLASS",service); continue
            if service.get("capacity_teu") is None or teu>Decimal(str(service["capacity_teu"])): reject("INDIVIDUAL_CAPACITY",service); continue
            if expanded_lookahead is not None and dest not in reachable[int(policy["max_hops"]) - len(path) - 1]:
                reject("NO_COMPATIBLE_DESTINATION_WALK_IN_REMAINING_HOPS", service)
                continue
            for departure_index, dep in enumerate(_departures(time_ready, service, departure_policy)):
                if expanded_lookahead is not None:
                    if dep > horizon:
                        reject("POLICY_HORIZON", service, dep)
                        break
                    if departure_index == expanded_lookahead:
                        stats["recurrence_lookahead_truncated"] = True
                        break
                if dep<time_ready: reject("TRANSFER_READINESS",service,dep); continue
                if dep>horizon: reject("POLICY_HORIZON",service,dep); continue
                if _event_blocks(dep,port,service["service_id"],previous_arrival,events): reject("ACTIVE_DEPARTURE_OR_TRANSSHIPMENT_DISRUPTION",service,dep); continue
                delays=sum((Decimal(str(e["delay_hours"])) for e in events if e["type"]=="SERVICE_DELAY" and e.get("target_service_id")==service["service_id"] and inside(dep,instant(e["start_time"]),instant(e["end_time"]))),Decimal(0))
                arr=dep+timedelta(seconds=float(Decimal(str(service["transit_days"]))*Decimal(86400)+delays*Decimal(3600)))
                closed=any(e["type"]=="PORT_CLOSURE" and e.get("target_port_id")==dest and "ARRIVAL" in e.get("affected_operations",[]) and inside(arr,instant(e["start_time"]),instant(e["end_time"])) for e in events)
                if closed: reject("ARRIVAL_CLOSURE",service,dep); continue
                if arr>horizon: reject("POLICY_HORIZON",service,dep); continue
                leg={"service_id":service["service_id"],"origin_port_id":port,"destination_port_id":dest,
                     "departure_time":utc(dep),"arrival_time":utc(arr),
                     "modeled_cost_usd":str((Decimal(str(service["cost_per_teu_usd"]))*teu).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP))}
                next_path=path+[leg]
                if dest==shipment["destination_port_id"] and enforce_deadline and arr>deadline:
                    reject("HARD_DEADLINE",service,dep)
                elif dest==shipment["destination_port_id"]:
                    stats["completed_candidates"]+=1
                    if stats["completed_candidates"]>int(policy["max_candidates"]):
                        stats["search_limit_reached"]=True
                        if expanded_lookahead is not None: stats["limit_hit"] = "max_candidates"
                        return
                    prefix_cost=sum((Decimal(str(x["modeled_cost_usd"])) for x in plan["ordered_legs"][:recovery_index]),Decimal(0))
                    suffix_cost=sum((Decimal(x["modeled_cost_usd"]) for x in next_path),Decimal(0))
                    original=sum((Decimal(str(x["modeled_cost_usd"])) for x in plan["ordered_legs"]),Decimal(0))
                    prefix=[dict(x,leg_id=f'{plan["route_plan_id"]}:L{i+1}') for i,x in enumerate(plan["ordered_legs"][:recovery_index])]
                    candidate = {"ports":[start_port]+[x["destination_port_id"] for x in next_path],"completed_prefix":prefix,"suffix":next_path,
                                    "eta":utc(arr),"additional_cost_usd":str((prefix_cost+suffix_cost-original).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)),
                                    "total_cost_usd":str((prefix_cost+suffix_cost).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)),
                                    "validation":"PASS","validated_constraints":constraints}
                    if on_candidate is None:
                        results.append(candidate)
                    else:
                        on_candidate(candidate)
                elif dest!=shipment["destination_port_id"]:
                    visit(dest,arr+timedelta(hours=float(service.get("min_transfer_hours",0))),arr,next_path,visited|{dest})
                if stats["search_limit_reached"]: return
    visit(start_port,ready,prior_actual_arrival,[],frozenset({start_port}))
    # Dedupe exact timed itineraries before objective ranking.
    unique={tuple((x["service_id"],x["departure_time"]) for x in row["suffix"]):row for row in results}
    results=list(unique.values())
    stats["search_completeness"]="SEARCH_LIMIT_REACHED" if stats["search_limit_reached"] else "EXHAUSTIVE_WITHIN_DECLARED_SCOPE"
    if stats.get("recurrence_lookahead_truncated") and not stats["search_limit_reached"]:
        stats["search_completeness"] = "RECURRENCE_LOOKAHEAD_LIMIT_REACHED"
    return results,stats


def blocked_departure_state(shipment, plan, causes):
    """Return the replacement leg index, readiness and prior arrival."""
    first=min((c for c in causes if c["operation"]=="DEPARTURE" and c["type"] in ("SERVICE_SUSPENSION","PORT_CLOSURE")),key=lambda c:c["leg_index"])
    recovery_index=first["leg_index"]
    arrival=instant(shipment.get("release_time",shipment.get("release_day"))) if recovery_index==0 else instant(plan["ordered_legs"][recovery_index-1]["planned_arrival"])
    ready=max(arrival+timedelta(hours=float(plan["ordered_legs"][recovery_index].get("min_transfer_hours",0))),instant(first["planned_departure"]))
    return recovery_index, ready, arrival


def evaluate_recovery(world, events, impacts, policy):
    shipment_by_id={s["shipment_id"]:s for s in world["shipments"]}
    plan_by_id={p["route_plan_id"]:p for p in world["route_plans"]}
    output=[]
    for impact in impacts["affected_shipments"]:
        shipment=shipment_by_id[impact["shipment_id"]]; plan=plan_by_id[impact["plan_id"]]
        causes=impact["causes"]
        unsupported=next((c for c in causes if c["operation"] in ("ARRIVAL","TRANSSHIPMENT")),None)
        unresolved=next((c for c in causes if c.get("reason_code")=="UNRESOLVED_CONNECTION"),None)
        if unsupported:
            output.append({"shipment_id":shipment["shipment_id"],"classification":"OPERATOR_INTERVENTION_REQUIRED","reason":"arrival position/diversion or transshipment handling policy is unsupported","search_completeness":"NOT_SEARCHED","routes":[]}); continue
        if impact.get("classification")=="HARD_DEADLINE_MISSED":
            output.append({"shipment_id":shipment["shipment_id"],"classification":"DEADLINE_MISSED_ON_FIXED_PLAN","reason":"independently calculated fixed-plan ETA exceeds hard deadline; no route claim is inferred","search_completeness":"NOT_SEARCHED","routes":[]}); continue
        if not unresolved and not any(c["operation"]=="DEPARTURE" and c["type"] in ("SERVICE_SUSPENSION","PORT_CLOSURE") for c in causes):
            output.append({"shipment_id":shipment["shipment_id"],"classification":"NO_REROUTE_REQUIRED","reason":"modeled delay leaves fixed connections feasible","search_completeness":"NOT_SEARCHED","routes":[]}); continue
        if unresolved:
            index=unresolved["leg_index"]
            inbound=plan["ordered_legs"][index-1]
            arrival=instant(unresolved["actual_inbound_arrival"])
            ready=arrival+timedelta(hours=float(unresolved["minimum_transfer_hours"]))
            recovery_index=index
        else:
            recovery_index, ready, arrival = blocked_departure_state(shipment, plan, causes)
        routes,stats=enumerate_timed_routes(shipment,plan,recovery_index,ready,arrival if recovery_index else None,world["services"],events,policy)
        ranked={obj:rank_itineraries(routes,obj) for obj in ("MIN_COST","EARLIEST_ETA","MIN_LEGS")}
        for rows in ranked.values():
            for i,row in enumerate(rows): row["rank"]=i+1
        classification="FEASIBLE_RECOVERY" if routes else ("SEARCH_INCONCLUSIVE" if stats["search_limit_reached"] else "NO_ELIGIBLE_ROUTE_WITHIN_DECLARED_SCOPE")
        output.append({"shipment_id":shipment["shipment_id"],"classification":classification,"recovery_port_id":plan["ordered_legs"][recovery_index]["origin_port_id"],"earliest_recovery_time":utc(ready),"completed_prefix_leg_ids":[f'{plan["route_plan_id"]}:L{i+1}' for i in range(recovery_index)],"search":stats,"routes_by_objective":{obj:[{**r,"rank":i+1} for i,r in enumerate(rows[:5])] for obj,rows in ranked.items()},"routes":ranked["MIN_COST"][:5]})
    return output


def load_policy(path: Path):
    policy=json.loads(path.read_text(encoding="utf-8"),parse_float=Decimal)
    required=("max_hops","horizon_days","departures_per_service","max_expansions","max_candidates","max_labels_per_port")
    if any(int(policy[k])<=0 for k in required): raise ValueError("invalid finite-scope policy")
    return policy
