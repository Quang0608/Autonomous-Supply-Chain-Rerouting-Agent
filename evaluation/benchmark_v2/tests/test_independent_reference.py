import importlib.util
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
PATH=ROOT/"evaluation/benchmark_v2/reference_engine/independent_reference.py"
spec=importlib.util.spec_from_file_location("ind_ref_test",PATH); ref=importlib.util.module_from_spec(spec); spec.loader.exec_module(ref)

def world(plan,shipment,services=()):
 return {"ports":[{"port_id":x} for x in "ABC"],"services":list(services),"shipments":[shipment],"route_plans":[plan]}

def shipment(plan_id="P1", deadline=40):
 return {"shipment_id":"S1","route_plan_id":plan_id,"cargo_class":"GENERAL","cargo_teu":1,"destination_port_id":"B","delivery_deadline":deadline,"release_day":0}

def plan(legs): return {"route_plan_id":"P1","shipment_id":"S1","ordered_legs":legs}

def leg(origin="A",dest="B",service="V1",dep=2,arr=3,transfer=0,cost=10):
 return {"origin_port_id":origin,"destination_port_id":dest,"service_id":service,"planned_departure":dep,"planned_arrival":arr,"min_transfer_hours":transfer,"modeled_cost_usd":cost}

def event(kind="SERVICE_SUSPENSION",**kw):
 eid=kw.pop("event_id","E1")
 return {"event_id":eid,"type":kind,"start_time":"2025-01-03T00:00:00Z","end_time":"2025-01-04T00:00:00Z",**kw}

def test_departure_suspension_and_half_open_end():
 p=plan([leg(dep=2,arr=3)]); s=shipment()
 got=ref.evaluate_impacts(world(p,s),[event(target_service_id="V1")])
 assert got["affected_shipment_ids"]==["S1"]
 ev=event(target_service_id="V1",start_time="2025-01-02T00:00:00Z",end_time="2025-01-03T00:00:00Z")
 assert ref.evaluate_impacts(world(p,s),[ev])["affected_shipment_ids"]==[]

def test_port_arrival_and_transshipment_overlaps():
 legs=[leg("A","B","V1",2,3),leg("B","C","V2",5,6)]
 s=shipment(); s["destination_port_id"]="C"
 w=world(plan(legs),s)
 arr=event("PORT_CLOSURE",target_port_id="B",affected_operations=["ARRIVAL"],start_time="2025-01-03T00:00:00Z",end_time="2025-01-05T00:00:00Z")
 transfer=event("PORT_CLOSURE",target_port_id="B",affected_operations=["TRANSSHIPMENT"],start_time="2025-01-04T00:00:00Z",end_time="2025-01-05T00:00:00Z")
 assert any(c["operation"]=="ARRIVAL" for c in ref.evaluate_impacts(w,[arr])["affected_shipments"][0]["causes"])
 assert any(c["operation"]=="TRANSSHIPMENT" for c in ref.evaluate_impacts(w,[transfer])["affected_shipments"][0]["causes"])

def test_delay_propagation_and_missed_connection():
 legs=[leg("A","B","V1",2,3),leg("B","C","V2",3.08,4,transfer=1)]
 s=shipment(); s["destination_port_id"]="C"; w=world(plan(legs),s)
 ev=event("SERVICE_DELAY",target_service_id="V1",delay_hours=2)
 record=ref.evaluate_impacts(w,[ev])["affected_shipments"][0]
 assert record["classification"]=="MISSED_CONNECTION"
 trace=next(c for c in record["causes"] if c["reason_code"]=="UNRESOLVED_CONNECTION")
 assert trace["earliest_ready"]=="2025-01-04T03:00:00.000000Z"

def test_compound_causes_are_retained_and_deduplicated():
 p=plan([leg(dep=2,arr=3)]); s=shipment()
 a=event("PORT_CLOSURE",event_id="E1",target_port_id="A",affected_operations=["DEPARTURE"])
 b=event(event_id="E2",target_service_id="V1")
 result=ref.evaluate_impacts(world(p,s),[a,b])
 assert result["affected_shipment_ids"]==["S1"]
 assert {c["event_id"] for c in result["affected_shipments"][0]["causes"]}=={"E1","E2"}

def test_objective_rankings_are_independent_and_deterministic():
 rows=[{"additional_cost_usd":"1.00","eta":"2025-01-05T00:00:00Z","suffix":[{"service_id":"B","departure_time":"2025-01-02T00:00:00Z"}]},
       {"additional_cost_usd":"2.00","eta":"2025-01-03T00:00:00Z","suffix":[{"service_id":"A","departure_time":"2025-01-02T00:00:00Z"},{"service_id":"C","departure_time":"2025-01-03T00:00:00Z"}]}]
 assert ref.rank_itineraries(rows,"MIN_COST")[0]["additional_cost_usd"]=="1.00"
 assert ref.rank_itineraries(rows,"EARLIEST_ETA")[0]["additional_cost_usd"]=="2.00"
 assert ref.rank_itineraries(rows,"MIN_LEGS")[0]["additional_cost_usd"]=="1.00"

def test_finite_timed_route_enumeration_parallel_services_prefix_and_rejections():
 s=shipment(deadline=30); s["destination_port_id"]="C"
 prefix=leg("A","B","OLD",1,2,cost=3)
 original=leg("B","C","BLOCKED",3,5,cost=20)
 p=plan([prefix,original])
 services=[
  {"service_id":"CHEAP","origin_port_id":"B","destination_port_id":"C","departure_frequency_days":1,"transit_days":1,"min_transfer_hours":2,"cost_per_teu_usd":5,"capacity_teu":10,"cargo_classes":["GENERAL"]},
  {"service_id":"FAST","origin_port_id":"B","destination_port_id":"C","departure_frequency_days":1,"transit_days":0.5,"min_transfer_hours":1,"cost_per_teu_usd":20,"capacity_teu":10,"cargo_classes":["GENERAL"]},
  {"service_id":"BAD_CAP","origin_port_id":"B","destination_port_id":"C","departure_frequency_days":1,"transit_days":1,"min_transfer_hours":0,"cost_per_teu_usd":1,"capacity_teu":0.5,"cargo_classes":["GENERAL"]},
 ]
 policy={"departure_anchor_day":0,"departures_per_service":3,"max_hops":4,"horizon_days":180,"max_expansions":20000,"max_candidates":2000,"max_labels_per_port":1000}
 rows,stats=ref.enumerate_timed_routes(s,p,1,ref.instant(2),ref.instant(2),services,[],policy)
 assert stats["search_completeness"]=="EXHAUSTIVE_WITHIN_DECLARED_SCOPE"
 assert len(rows)==6
 assert all(r["completed_prefix"][0]["leg_id"]=="P1:L1" for r in rows)
 assert "INDIVIDUAL_CAPACITY" in stats["rejected_candidate_counts"]
 assert ref.rank_itineraries(rows,"MIN_COST")[0]["suffix"][0]["service_id"]=="CHEAP"

def test_search_caps_are_explicit():
 s=shipment(); p=plan([leg()]); service={"service_id":"V","origin_port_id":"A","destination_port_id":"B","departure_frequency_days":1,"transit_days":1,"min_transfer_hours":0,"cost_per_teu_usd":1,"capacity_teu":10,"cargo_classes":["GENERAL"]}
 policy={"departure_anchor_day":0,"departures_per_service":3,"max_hops":4,"horizon_days":180,"max_expansions":1,"max_candidates":2000,"max_labels_per_port":1000}
 extra={"service_id":"W","origin_port_id":"A","destination_port_id":"C","departure_frequency_days":1,"transit_days":1,"min_transfer_hours":0,"cost_per_teu_usd":1,"capacity_teu":10,"cargo_classes":["GENERAL"]}
 _,stats=ref.enumerate_timed_routes(s,p,0,ref.instant(0),None,[service,extra],[],policy)
 assert stats["search_completeness"]=="SEARCH_LIMIT_REACHED"

def test_all_fifteen_candidates_and_review_states_are_versioned():
 root=ROOT/"evaluation/benchmark_v2/scenarios"
 ids=sorted(p.name for p in root.iterdir() if p.is_dir())
 assert ids==[f"SC-{i:03}" for i in range(1,16)]
 for sid in ids:
  metadata=json.loads((root/sid/"metadata.json").read_text())
  assert metadata["schema_version"]=="2.0"
  assert metadata["reviewer_decision"]["status"] in {"PENDING_REVIEW","INCONCLUSIVE","NEEDS_CORRECTION"}
  notice=(root/sid/"notice.txt").read_text()
  assert "SHIP-" not in notice and "PLAN-" not in notice
 assert json.loads((root/"SC-014/scenario.json").read_text())["events"]==[]
