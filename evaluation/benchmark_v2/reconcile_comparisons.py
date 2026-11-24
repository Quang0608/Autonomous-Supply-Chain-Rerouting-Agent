"""Recompute production/reference comparison metrics from persisted checkpoints; no Neo4j calls."""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent
OBJECTIVES=("MIN_COST","EARLIEST_ETA","MIN_LEGS")
def read(p): return json.loads(p.read_text(encoding="utf-8"))
def write(p,x): p.write_text(json.dumps(x,indent=2)+"\n",encoding="utf-8")
def cause_sig(c):
 typ=c.get("event_type",c.get("type")); op=c.get("operation"); reason=c.get("reason_code","")
 if "TRANSSHIPMENT" in reason or "TRANSFER_OCCUPANCY" in reason: op="TRANSSHIPMENT"
 return c.get("event_id"),typ,op
def instant(s):
 if not s: return None
 return datetime.fromisoformat(s.replace("Z","+00:00")).astimezone(timezone.utc)
def route_sig(a):
 legs=a.get("replacement_suffix",a.get("replacement_legs",a.get("timed_replacement_legs",a.get("suffix",[]))))
 return tuple((l.get("service_id"),instant(l.get("departure_time"))) for l in legs)
def main():
 for folder in sorted((ROOT/"scenarios").iterdir()):
  sid=folder.name; cp=folder/"comparison.json"; c=read(cp)
  if c.get("status")!="COMPARED": continue
  ref=read(folder/"reference.json"); impact=ref["independent_impact"]
  rr={x["shipment_id"]:{cause_sig(z) for z in x.get("causes",[]) if z.get("operation")!="DOWNSTREAM_CONNECTION"} for x in impact.get("affected_shipments",[])}
  pr={x["shipment_id"]:{cause_sig(z) for z in x.get("causes",[]) if z.get("operation")!="DOWNSTREAM_CONNECTION"} for x in c.get("phase3",{}).get("records",[])}
  rc={k:rr.get(k)==pr.get(k) for k in sorted(set(rr)|set(pr))}
  c["phase3"]["reason_agreement"]={k:v for k,v in rc.items()}; c["phase3"]["reason_agreement_count"]=sum(rc.values()); c["phase3"]["reason_comparison_count"]=len(rc)
  p3=c["phase3"]["membership_metrics"]
  # Keep recovered status comparison as already calculated; route rank is recomputed against full timed-leg fields.
  rank_comps=[]
  for obj in OBJECTIVES:
   prod=read(folder/"production"/(obj+".json")); pmap={x["shipment_id"]:x for x in prod.get("results",[])}
   for x in ref.get("independent_recovery",{}).get("shipments",[]):
    ship=x["shipment_id"]; ra=x.get("routes_by_objective",{}).get(obj,[]); pa=pmap.get(ship,{}).get("ranked_alternatives",[])
    complete=x.get("search",{}).get("search_completeness")=="EXHAUSTIVE_WITHIN_DECLARED_SCOPE"
    rank_comps.append({"objective":obj,"shipment_id":ship,"reference_search_completeness":x.get("search",{}).get("search_completeness","NOT_SEARCHED"),"production_search_completeness":pmap.get(ship,{}).get("search_completeness_status","NOT_REPORTED"),"rank1_signature_agrees":bool(ra and pa and route_sig(ra[0])==route_sig(pa[0])),"reference_count":len(ra),"production_count":len(pa),"different_valid_route_is_error":False})
  diffs=sum(not x["rank1_signature_agrees"] for x in rank_comps if x["reference_search_completeness"]=="EXHAUSTIVE_WITHIN_DECLARED_SCOPE" and x["reference_count"])
  c["phase4"]["route_rank_comparisons"]=rank_comps
  c["metrics"]["impact_reason_correct_count"]=sum(rc.values()); c["metrics"]["impact_reason_count"]=len(rc); c["metrics"]["ranking_disagreement_count"]=diffs
  status_disagree=c["metrics"].get("recovery_classification_count",0)-c["metrics"].get("recovery_classification_agreement_count",0)
  c["metrics"]["unresolved_disagreement_count"]=status_disagree+diffs
  write(cp,c)
  print(f"{sid}: membership F1={p3.get('f1')} reason={sum(rc.values())}/{len(rc)} rank1 differences={diffs}")
if __name__=="__main__": main()
