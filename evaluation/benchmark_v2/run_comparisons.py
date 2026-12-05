"""Checkpointed, bounded per-scenario Neo4j Phase 3/4 comparison runner."""
from __future__ import annotations
import argparse, gc, hashlib, json, os, pathlib, sys, tempfile
from datetime import datetime, timezone
from decimal import Decimal

ROOT=pathlib.Path(__file__).resolve().parents[2]
OUT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data/builds/research_1500"
OBJECTIVES=("MIN_COST","EARLIEST_ETA","MIN_LEGS")
sys.path.insert(0,str(ROOT/"src"))
sys.path.insert(0,str(ROOT))

from evaluation.benchmark_v2.artifacts import guard_mutation, verify_frozen_inputs
from evaluation.benchmark_v2.metrics import affected_metrics as score
from evaluation.benchmark_v2.normalization import production_decision, reference_decision

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def jsonable(x):
 if isinstance(x,Decimal): return str(x)
 if isinstance(x,dict): return {str(k):jsonable(v) for k,v in x.items()}
 if isinstance(x,(tuple,list)): return [jsonable(v) for v in x]
 return x
def atomic_json(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=path.parent,delete=False,suffix=".tmp") as f:
  json.dump(jsonable(obj),f,indent=2); f.write("\n"); tmp=pathlib.Path(f.name)
 tmp.replace(path)
def load_password():
 if os.getenv("NEO4J_BENCHMARK_PASSWORD"): return
 for line in (ROOT/".env.benchmark").read_text(encoding="utf-8").splitlines():
  if line.startswith("NEO4J_BENCHMARK_PASSWORD="): os.environ["NEO4J_BENCHMARK_PASSWORD"]=line.split("=",1)[1].strip().strip('"'); return
 raise RuntimeError("NEO4J_BENCHMARK_PASSWORD missing")
def scenario_dirs(only):
 dirs=sorted((OUT/"scenarios").iterdir())
 return [d for d in dirs if only is None or d.name==only]
def compact_ranked(result, objective, expected_ids, scenario_hash, policy_hash):
 ranked=result["ranked_recovery"]
 selected=[]
 expected=set(expected_ids)
 for row in ranked["results"]:
  if row["shipment_id"] not in expected: continue
  selected.append({"shipment_id":row["shipment_id"],"recovery_status":row.get("recovery_status"),
                  "search_completeness_status":row.get("search_completeness_status"),
                  "actual_alternatives_returned":row.get("actual_alternatives_returned",0),
                  "ranked_alternatives":row.get("ranked_alternatives",[]),
                  "search_diagnostics":row.get("search_diagnostics",row.get("search_statistics")),
                  "rejected_candidates":row.get("rejected_candidates",[])})
 return {"schema_version":"2.0","scenario_id":ranked["scenario_id"],"scenario_sha256":scenario_hash,
         "policy_sha256":policy_hash,"objective":objective,"requested_top_k":ranked.get("requested_top_k",5),
         "search_completeness_summary":ranked.get("search_completeness_summary"),"results":selected}
def get_cached(path,sid,scenario_hash,policy_hash,obj):
 if not path.exists(): return None
 try:
  d=json.loads(path.read_text(encoding="utf-8"))
  if d.get("scenario_id")==sid and d.get("scenario_sha256")==scenario_hash and d.get("policy_sha256")==policy_hash and d.get("objective")==obj: return d
 except (OSError,json.JSONDecodeError): pass
 return None
def signature(row):
 legs=row.get("replacement_suffix",row.get("replacement_legs",row.get("timed_replacement_legs",row.get("suffix",[]))))
 def instant(value):
  if not value: return value
  return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(timezone.utc).isoformat()
 return tuple((leg.get("service_id"),instant(leg.get("departure_time"))) for leg in legs)
def direct_cause_signature(cause):
 typ=cause.get("event_type",cause.get("type"))
 operation=cause.get("operation")
 # The two implementations name transshipment occupancy at the same intermediate port differently.
 reason=cause.get("reason_code","")
 if "TRANSSHIPMENT" in reason or "TRANSFER_OCCUPANCY" in reason:
  operation="TRANSSHIPMENT"
 return (cause.get("event_id"),typ,operation)
def main():
 global OUT
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--scenario",choices=[f"SC-{i:03}" for i in range(1,16)])
 parser.add_argument("--candidate-root",type=pathlib.Path,help="Compare a separately generated candidate tree")
 args=parser.parse_args()
 if args.candidate_root:
  OUT=args.candidate_root.resolve()
  canonical=pathlib.Path(__file__).resolve().parent
  if OUT.is_relative_to(canonical/"releases") or OUT.is_relative_to(canonical/"scenarios"):
   parser.error("Choose a separate candidate root")
 guard_mutation(OUT); verify_frozen_inputs()
 from maritime.phase3 import analyze
 from maritime.phase4 import policy_at,recover_ranked
 from maritime.recovery_preferences import RecoveryPreferences
 from maritime.repository import open_maritime_repository
 load_password(); policy_path=ROOT/"config/recovery_policy.json"; policy=policy_at(policy_path); policy_hash=sha(policy_path)
 repo=open_maritime_repository("neo4j",DATA,uri="bolt://127.0.0.1:7688",database="neo4j",parity_report_path=ROOT/"data/benchmark-results/neo4j_research_1500_parity.json")
 try:
  for folder in scenario_dirs(args.scenario):
   if json.loads((folder/"metadata.json").read_bytes())["reviewer_decision"]["status"]=="APPROVED":
    raise ValueError(f"{folder.name}: preserve approved production evidence")
   sid=folder.name; scenario_path=folder/"scenario.json"; scenario_hash=sha(scenario_path)
   scenario=json.loads(scenario_path.read_text(encoding="utf-8")); ref=json.loads((folder/"reference.json").read_text(encoding="utf-8"))
   expected=ref["independent_impact"].get("affected_shipment_ids")
   if sid=="SC-014":
    comparison={"schema_version":"2.0","status":"CLARIFICATION_REQUIRED","scenario_id":sid,"scenario_sha256":scenario_hash,"policy_sha256":policy_hash,"phase3":{"status":"NOT_RUN","affected_shipment_ids":None},"phase4":{"status":"NOT_RUN","objectives":{}},"metrics":{"event_parser_accuracy":"NOT_EVALUATED","crewai_metrics":"NOT_EVALUATED","affected_shipment":score(None,None)},"note":"No complete event was submitted."}
    atomic_json(folder/"comparison.json",comparison); print(f"{sid}: clarification only",flush=True); continue
   comparison_path=folder/"comparison.json"
   if comparison_path.exists():
    try: current=json.loads(comparison_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError: current={}
    if current.get("status")=="COMPARED" and current.get("scenario_sha256")==scenario_hash and current.get("policy_sha256")==policy_hash and all(get_cached(folder/"production"/f"{obj}.json",sid,scenario_hash,policy_hash,obj) for obj in OBJECTIVES):
     print(f"{sid}: already complete; reusing checkpoint",flush=True); continue
   # Stream production impact into compact comparable records, then release full outputs.
   summary,impacts,no_recovery,_=analyze(DATA,scenario,repository=repo,investigation="full")
   observed=sorted(x["shipment_id"] for x in impacts)
   phase3_rows=[]; reasons_ref={x["shipment_id"]:{direct_cause_signature(c) for c in x["causes"] if c.get("operation")!="DOWNSTREAM_CONNECTION"} for x in ref["independent_impact"]["affected_shipments"]}
   reasons_obs={}
   for x in impacts:
    causes=x.get("causes",[]); reasons_obs[x["shipment_id"]]={direct_cause_signature(c) for c in causes if c.get("operation")!="DOWNSTREAM_CONNECTION"}
    phase3_rows.append({"shipment_id":x["shipment_id"],"plan_id":x["plan_id"],"direct_leg_ids":x.get("direct_leg_ids",[]),"indirect_leg_ids":x.get("indirect_leg_ids",[]),"reason_codes":sorted(c.get("reason_code",c.get("reason")) for c in causes),"causes":causes})
   reason_agree={k:reasons_ref.get(k)==reasons_obs.get(k) for k in sorted(set(reasons_ref)|set(reasons_obs))}
   p3_summary={"affected_shipment_ids":observed,"membership_metrics":score(expected,observed),"reason_agreement":reason_agree,"reason_agreement_count":sum(reason_agree.values()),"reason_comparison_count":len(reason_agree),"records":phase3_rows,"runtime_summary":summary}
   del impacts,no_recovery,phase3_rows,reasons_ref,reasons_obs; gc.collect()
   # One objective at a time. Persist its affected rows before the next search.
   production={}
   for objective in OBJECTIVES:
    out=folder/"production"/f"{objective}.json"
    cached=get_cached(out,sid,scenario_hash,policy_hash,objective)
    if cached is None:
     result=recover_ranked(DATA,scenario,policy,preferences=RecoveryPreferences(objective=objective,top_k=5),repository=repo)
     cached=compact_ranked(result,objective,observed,scenario_hash,policy_hash)
     atomic_json(out,cached)
     del result; gc.collect()
    production[objective]=cached
    print(f"{sid}/{objective}: {len(cached['results'])} affected production rows checkpointed",flush=True)
   prod_status={x["shipment_id"]:x.get("recovery_status") for x in production["MIN_COST"]["results"]}
   ref_rows={x["shipment_id"]:x for x in ref["independent_recovery"]["shipments"]}
   ref_status={k:v["classification"] for k,v in ref_rows.items()}
   prod_rows={x["shipment_id"]:x for x in production["MIN_COST"]["results"]}
   status_cmp={}
   for ship, label in ref_status.items():
    row=ref_rows[ship]; prod=prod_rows.get(ship,{})
    ref_scope=row.get("search",{}).get("search_completeness",row.get("search_completeness"))
    prod_scope=prod.get("search_completeness_status")
    wanted=reference_decision(label,ref_scope)
    actual=production_decision(prod_status.get(ship),prod_scope,fixed_plan_deadline_missed=(
     (prod.get("search_diagnostics") or {}).get("reason")=="ARRIVAL_AFTER_DEADLINE_WITH_NO_IN_TRANSIT_DIVERSION"))
    status_cmp[ship]={"reference":label,"production":prod_status.get(ship),"reference_decision":wanted,
                      "production_decision":actual,"agree":wanted==actual and wanted!="UNSCORABLE"}
   comparisons=[]
   for objective in OBJECTIVES:
    prod_by={x["shipment_id"]:x for x in production[objective]["results"]}
    for ship,x in ref_rows.items():
     rr=x.get("routes_by_objective",{}).get(objective,[]); pp=prod_by.get(ship,{}).get("ranked_alternatives",[])
     comparisons.append({"objective":objective,"shipment_id":ship,"reference_search_completeness":x.get("search",{}).get("search_completeness","NOT_SEARCHED"),"production_search_completeness":prod_by.get(ship,{}).get("search_completeness_status","NOT_REPORTED"),"rank1_signature_agrees":bool(rr and pp and signature(rr[0])==signature(pp[0])),"reference_count":len(rr),"production_count":len(pp),"different_valid_route_is_error":False})
   disagreement_routes=sum(not x["rank1_signature_agrees"] for x in comparisons if x["reference_search_completeness"]=="EXHAUSTIVE_WITHIN_DECLARED_SCOPE" and x["reference_count"])
   comparison={"schema_version":"2.0","scenario_id":sid,"scenario_sha256":scenario_hash,"policy_sha256":policy_hash,"status":"COMPARED","phase3":p3_summary,"phase4":{"status_by_shipment":prod_status,"reference_status_agreement":status_cmp,"objectives":{obj:{"checkpoint_path":f"production/{obj}.json","search_completeness_summary":production[obj].get("search_completeness_summary")} for obj in OBJECTIVES},"route_rank_comparisons":comparisons},"metrics":{"event_parser_accuracy":"NOT_EVALUATED","crewai_metrics":"NOT_EVALUATED","affected_shipment":p3_summary["membership_metrics"],"impact_reason_correct_count":sum(reason_agree.values()),"impact_reason_count":len(reason_agree),"recovery_classification_agreement_count":sum(x["agree"] for x in status_cmp.values()),"recovery_classification_count":len(status_cmp),"constraint_valid_recommendation_rate":"REPORTED_PER_ALTERNATIVE_IN_PRODUCTION_OUTPUTS","ranking_disagreement_count":disagreement_routes,"unresolved_disagreement_count":sum(not x["agree"] for x in status_cmp.values())+disagreement_routes}}
   atomic_json(folder/"comparison.json",comparison)
   phase3_metric=comparison["phase3"]["membership_metrics"]
   print(f"{sid}: completed comparison; precision={phase3_metric['precision']}, recall={phase3_metric['recall']}",flush=True)
   del ref,scenario,production,p3_summary,comparison,summary,phase3_metric
   # Release the repository's immutable record cache at scenario boundaries.
   for cache_name in ("_cache","_outgoing_cache"):
    cache=getattr(repo,cache_name,None)
    if isinstance(cache,dict): cache.clear()
   gc.collect()
 finally: repo.close()

if __name__=="__main__": main()
