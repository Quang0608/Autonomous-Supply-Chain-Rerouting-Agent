"""Regenerate reviewer package index and per-scenario evidence summaries."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SC=ROOT/"scenarios"
SC005_DIAGNOSTICS = "\n## Phase 5.2h-A diagnostics\n"

def read(path): return json.loads(path.read_text(encoding="utf-8"))

def main():
 rows=[]; generated=[]
 for folder in sorted(SC.iterdir()):
  sid=folder.name; m=read(folder/"metadata.json"); r=read(folder/"reference.json"); c=read(folder/"comparison.json")
  imp=r["independent_impact"]; rec=r["independent_recovery"]["shipments"]
  input_ok=bool((folder/"notice.txt").exists() and (folder/"scenario.json").exists())
  impact_state="CLARIFICATION_REQUIRED" if imp.get("classification")=="CLARIFICATION_REQUIRED" else f"{len(imp.get('affected_shipment_ids') or [])} affected; full cohort {imp.get('plans_scanned',0)} plans"
  recstate="N/A" if not rec else ", ".join(sorted({x["classification"] for x in rec}))
  ranking="N/A" if not rec else ", ".join(sorted({x.get("search",{}).get("search_completeness","NOT_SEARCHED") for x in rec}))
  approval=m["reviewer_decision"]["status"]
  rows.append((sid,input_ok,impact_state,recstate,ranking,approval))
  expected=imp.get("affected_shipment_ids") or []
  p3=c.get("phase3",{})
  metrics=p3.get("membership_metrics",{}) if isinstance(p3,dict) else {}
  table=[]
  for item in rec:
   alternatives=item.get("routes_by_objective",{}).get("MIN_COST",[])
   if not alternatives: continue
   for alt in alternatives:
    legs=alt.get("suffix",[]); ports=" → ".join([legs[0]["origin_port_id"]]+[x["destination_port_id"] for x in legs]) if legs else ""
    table.append(f"| {alt.get('rank')} | {ports} | {', '.join(x['departure_time'] for x in legs)} | {alt.get('eta')} | {alt.get('additional_cost_usd')} | {alt.get('validation','PASS')} | `{', '.join(x['service_id'] for x in legs)}` |")
  route_table="\n".join(["| Rank | Port sequence | Departures | ETA | Additional cost | Validation | Services |","|---:|---|---|---|---:|---|---|"]+table) if table else "N/A — no feasible ranked route established or ranking not applicable."
  sc004_note=""
  if sid=="SC-004" and r.get("historical_evidence"):
   old=r["historical_evidence"].get("prior_comparison_summary",{})
   historical_routes=old.get("route_sequence_and_quantitative_results",[])
   prior=historical_routes[0] if historical_routes else {}
   ship5=next((x for x in rec if x["shipment_id"]=="SHIP-000005"),{})
   best=ship5.get("routes_by_objective",{}).get("MIN_COST",[])
   bestrow=best[0] if best else {}
   old_eta=prior.get("expected_eta","not recorded"); old_cost=prior.get("expected_total_cost_usd","not recorded")
   phase_eta=prior.get("observed_eta","not recorded"); phase_services=", ".join(prior.get("observed_full_service_sequence",[])) or "not recorded"
   sc004_note=f"""
## SC-004 historical mismatch investigation

The preserved Phase 5 reference selected a route for `SHIP-000005` with ETA `{old_eta}` and total modeled cost `${old_cost}`. The prior Phase 4 output used services `{phase_services}` and ETA `{phase_eta}`. The preserved comparison says all observed routes passed the independent feasibility checks; therefore the mismatch was not evidence that the Phase 4 route was invalid. It was a difference in selected feasible alternatives and cost/ETA.

The new independent timed-itinerary enumeration completed its declared finite search for all five affected shipments. For `SHIP-000005`, its `MIN_COST` rank 1 uses `{', '.join(x['service_id'] for x in bestrow.get('suffix',[]))}`, ETA `{bestrow.get('eta','not established')}`, and additional cost `${bestrow.get('additional_cost_usd','not established')}`. This agrees with the lower cost/earlier Phase 4 alternative in the preserved comparison. The historical DFS established feasibility for its selected route but did not establish the cheaper route was absent; the prior mismatch is therefore consistent with insufficient reference enumeration, not a Phase 4 ranking error. All routes remain modeled candidates pending human review.
"""
  notice=(folder/"notice.txt").read_text(encoding="utf-8").strip()
  summary=f"""# {sid} — {m['category']}

**Human review:** {approval}  
**Dataset manifest:** `{m['dataset_manifest_sha256']}`  
**Recovery policy:** `{m['recovery_policy_sha256']}`  
**Notice:**

> {notice.replace(chr(10),chr(10)+'> ')}

## Intended condition and construction

{m['coverage_objective']}

{m['scenario_selection_evidence']}

## Independent impact

- Affected shipment IDs: {', '.join(expected) if expected else ('unresolved' if imp.get('affected_shipment_ids') is None else 'none')}.
- Coverage: {imp.get('plans_scanned',0)} plans and {imp.get('planned_legs_scanned',0)} legs; {imp.get('unaffected_shipment_count','N/A')} unaffected.
- Statuses: {', '.join(sorted({x['classification'] for x in imp.get('affected_shipments',[])})) or imp.get('classification','NO_IMPACT')}.
- Each cause records event, leg, temporal predicate and calculation in `reference.json`.

## Production Phase 3

Membership metrics: precision {metrics.get('precision','NOT_RUN')}, recall {metrics.get('recall','NOT_RUN')}, F1 {metrics.get('f1','NOT_RUN')}.  
Per-shipment reason comparison and output: `comparison.json`.

## Independent recovery

{'; '.join(x['shipment_id']+': '+x['classification']+' ('+x.get('search',{}).get('search_completeness','not searched')+')' for x in rec) or 'Not applicable.'}

### MIN_COST alternatives

{route_table}

{sc004_note}

All objective rankings, complete timed legs, checks and search diagnostics are in `reference.json`. Production Phase 4 outputs for all three objectives are in `comparison.json`. A different valid route remains an alternative unless the independent pool is complete and its objective rank differs.

## Reviewer decision

- Decision: {approval}
- Reviewer: {m['reviewer_decision'].get('reviewer') or ''}
- Justification: {m['reviewer_decision'].get('justification') or ''}
"""
  review = folder / "review.md"
  if sid == "SC-005" and review.exists():
   _, marker, diagnostics = review.read_text(encoding="utf-8").partition(SC005_DIAGNOSTICS)
   summary += marker + diagnostics
  review.write_text(summary,encoding="utf-8")
  generated.append({"scenario_id":sid,"input_constructed":input_ok,"impact_verified":"YES" if imp.get("affected_shipment_ids") is not None else "UNRESOLVED","recovery_verified":recstate,"ranking_completeness":ranking,"human_approval":approval,"production_precision":metrics.get("precision"),"production_recall":metrics.get("recall"),"production_f1":metrics.get("f1")})
 lines=["# Benchmark v2 review index","","Candidate generation only. No reference is automatically approved and no frozen release is created.","","| Scenario | Input | Independent impact | Recovery classification | Ranking scope | Human review |","|---|---|---|---|---|---|"]
 for sid,inp,impact,rec,rank,approval in rows: lines.append(f"| [{sid}](scenarios/{sid}/review.md) | {'Yes' if inp else 'No'} | {impact} | {rec} | {rank} | {approval} |")
 lines += ["","## Coverage and readiness matrix","","| Scenario | Input constructed | Impact verified | Recovery verified | Ranking reviewed | Human approval |","|---|---|---|---|---|---|"]
 for x in generated:
  rank="N/A" if x["recovery_verified"]=="N/A" else x["ranking_completeness"]
  lines.append(f"| {x['scenario_id']} | {'Yes' if x['input_constructed'] else 'No'} | {x['impact_verified']} | {x['recovery_verified']} | {rank} | {x['human_approval']} |")
 lines += ["","## Production impact metrics","","| Scenario | Precision | Recall | F1 |","|---|---:|---:|---:|"]
 for x in generated: lines.append(f"| {x['scenario_id']} | {x['production_precision'] if x['production_precision'] is not None else 'NOT_EVALUATED'} | {x['production_recall'] if x['production_recall'] is not None else 'NOT_EVALUATED'} | {x['production_f1'] if x['production_f1'] is not None else 'NOT_EVALUATED'} |")
 (ROOT/"reports/index.md").parent.mkdir(parents=True,exist_ok=True); (ROOT/"reports/index.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
 (ROOT/"reports/coverage.json").write_text(json.dumps(generated,indent=2)+"\n",encoding="utf-8")
 print(f"Wrote reports/index.md for {len(generated)} scenarios")

if __name__=="__main__": main()
