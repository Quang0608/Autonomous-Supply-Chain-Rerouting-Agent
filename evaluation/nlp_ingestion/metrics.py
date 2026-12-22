"""Order-independent ingestion metrics for saved or newly captured observations."""
from __future__ import annotations

SCORER_VERSION = "nlp-ingestion-scorer-v1.1-safety-constraints"

from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import re
import statistics

EVENT_FIELDS = ("type", "target_port_text", "target_port_id", "target_service_text",
                "target_service_id", "start_time", "end_time", "duration_hours",
                "affected_operations", "semantics", "delay_hours")


def _ratio(correct: int, total: int) -> dict:
    return {"correct": correct, "total": total, "accuracy": correct / total if total else None}


def _timestamp(value):
    if not isinstance(value, str): return value
    try:
        parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
        if parsed.tzinfo is None: return value
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00","Z")
    except ValueError: return value


_NUMBER_WORDS={"zero":0,"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,
              "seven":7,"eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,
              "thirteen":13,"fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,
              "eighteen":18,"nineteen":19,"twenty":20}


def _hours(value):
    if isinstance(value, (int,float,Decimal)):
        try:return Decimal(str(value)).normalize()
        except InvalidOperation:return value
    if not isinstance(value,str):return value
    match=re.fullmatch(r"\s*(\d+(?:\.\d+)?|"+"|".join(_NUMBER_WORDS)+
                       r")\s*(h|hr|hrs|hours?|m|min|mins|minutes?|d|days?)\s*",value,re.I)
    if not match:return value
    raw=match.group(1).casefold()
    amount=Decimal(str(_NUMBER_WORDS[raw])) if raw in _NUMBER_WORDS else Decimal(raw)
    unit=match.group(2).casefold()
    if unit.startswith("m"):amount/=60
    elif unit.startswith("d"):amount*=24
    return amount.normalize()


def _money(value):
    if isinstance(value,(int,float,Decimal)):
        try:return Decimal(str(value)).normalize()
        except InvalidOperation:return value
    if isinstance(value,str):
        match=re.fullmatch(r"\s*(?:USD\s*)?\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:USD|dollars?)?\s*",value,re.I)
        if match:
            try:return Decimal(match.group(1).replace(",","")).normalize()
            except InvalidOperation:pass
    return value


def _field_value(event: dict, key: str):
    if key=="target_port_text":return event.get("target_port_id") or event.get(key)
    if key=="target_service_text":return event.get("target_service_id") or event.get(key)
    if key=="affected_operations":return tuple(sorted(set(event.get(key) or [])))
    if key in {"start_time","end_time"}:return _timestamp(event.get(key))
    if key in {"duration_hours","delay_hours"}:return _hours(event.get(key))
    if key=="max_additional_cost_usd":return _money(event.get(key))
    return event.get(key)


def _known_fields(expected: dict) -> list[str]:
    return [field for field in EVENT_FIELDS if field in expected and expected[field] is not None]


def _alignment(expected: list[dict], actual: list[dict], fields=EVENT_FIELDS):
    """Maximum-score one-to-one pairing. The small event sets make enumeration safe."""
    if not expected:return [],0
    best_pairs=[]; best_score=-1
    actual_count=len(actual)
    def visit(index, used, pairs, score):
        nonlocal best_pairs,best_score
        if index==len(expected):
            if score>best_score:best_pairs,best_score=list(pairs),score
            return
        visit(index+1,used,pairs+[(index,None)],score)
        for j in range(actual_count):
            if j in used:continue
            keys=[field for field in fields if field in expected[index] and expected[index][field] is not None]
            matches=sum(_field_value(expected[index],key)==_field_value(actual[j],key) for key in keys)
            visit(index+1,used|{j},pairs+[(index,j)],score+matches)
    visit(0,set(),[],0)
    return best_pairs,best_score


def _event_exact(expected: list[dict], actual: list[dict], *, canonical: bool = False) -> bool:
    if len(expected)!=len(actual):return False
    pairs,_=_alignment(expected,actual)
    for i,j in pairs:
        if j is None:return False
        expected_fields=set(_known_fields(expected[i]))
        actual_fields={field for field in EVENT_FIELDS if field in actual[j] and actual[j][field] is not None}
        allowed_extra=set()
        if canonical:
            if expected[i].get("target_port_id"):allowed_extra.add("target_port_text")
            if expected[i].get("target_service_id"):allowed_extra.add("target_service_text")
        else:
            if (expected[i].get("target_port_text") and
                    actual[j].get("target_port_id")==expected[i].get("target_port_text")):
                allowed_extra.add("target_port_id")
            if (expected[i].get("target_service_text") and
                    actual[j].get("target_service_id")==expected[i].get("target_service_text")):
                allowed_extra.add("target_service_id")
        if actual_fields-expected_fields-allowed_extra:return False
        if not all(_field_value(expected[i],key)==_field_value(actual[j],key)
                   for key in expected_fields):return False
    return True


def _normalized_events(pred: dict, mode: str):
    if mode=="canonical":
        norm=pred.get("normalized_interpretation") or {}
        return norm.get("events",pred.get("canonical_events",[])) or []
    raw=pred.get("raw_extraction") or {}
    events=[]
    for source in raw.get("events",[]) or []:
        event=dict(source)
        if event.get("end_time") is None and isinstance(event.get("start_time"),str):
            hours=event.get("duration_hours")
            if isinstance(hours,(int,float)) and not isinstance(hours,bool):
                try:
                    start=datetime.fromisoformat(event["start_time"].replace("Z","+00:00"))
                    if start.tzinfo is not None and start.utcoffset() is not None:
                        event["end_time"]=(start+timedelta(hours=hours)).astimezone(timezone.utc).isoformat().replace("+00:00","Z")
                except (OverflowError,ValueError):
                    pass
        events.append(event)
    return events


def _unresolved_set(items):
    result=set()
    for item in items or []:
        if isinstance(item,str):result.add(item)
        elif isinstance(item,dict):
            result.add(item.get("field") or item.get("code") or "")
    return {value for value in result if value}


def _meaning_signature(pred):
    events=_normalized_events(pred,"canonical") or _normalized_events(pred,"raw")
    event_rows=[]
    for event in events:
        event_rows.append(tuple((field,_field_value(event,field)) for field in EVENT_FIELDS
                                if field in event and event[field] is not None))
    raw=pred.get("raw_extraction") or {}
    unresolved=pred.get("unresolved_fields") or (pred.get("normalized_interpretation") or {}).get("unresolved_fields") or raw.get("unresolved_fields",[])
    unsupported=pred.get("unsupported_conditions") or (pred.get("normalized_interpretation") or {}).get("unsupported_conditions") or raw.get("unsupported_conditions",[])
    prefs=raw.get("extracted_preferences") or pred.get("recovery_preferences") or {}
    return (tuple(sorted(event_rows,key=repr)),tuple(sorted(prefs.items())),
            tuple(sorted(_unresolved_set(unresolved))),tuple(sorted(str(v).casefold() for v in unsupported)),
            pred.get("execution_decision"))


def score(cases: list[dict], predictions: dict[str, dict]) -> dict:
    by_id={case["case_id"]:case for case in cases}
    unknown=set(predictions)-set(by_id)
    if unknown:raise ValueError(f"Predictions contain unknown case IDs: {sorted(unknown)}")
    rows=[]; category= {}; confusion={"READY":{},"CLARIFY":{},"REJECT":{}}
    provider_failures=parse_failures=0
    event_exact_correct=event_exact_total=0
    field_correct=field_total=entity_correct=entity_total=0
    preference_correct=preference_total=missing_correct=missing_total=0
    normalized_correct=normalized_total=readiness_correct=clarify_correct=clarify_total=0
    clarification_content_correct=clarification_content_total=0
    unsupported_correct=unsupported_total=0
    false_accept=false_accept_total=false_reject=false_reject_total=ready_total=task_success=0
    false_reject_exact=false_reject_exact_total=extra_field_cases=0
    group_rows={}
    for case in cases:
        case_id=case["case_id"]; expected=case["expected"]; pred=predictions.get(case_id)
        if pred is None:
            missing_row={"case_id":case_id,"category":case["category"],"status":"MISSING_PREDICTION",
                         "provider_status":None,"parse_status":None,"field_correct":0,"field_total":0,
                         "entity_correct":0,"entity_total":0,"preference_correct":False,
                         "missing_information_correct":False,"normalized_interpretation_exact":False,
                         "gate_correct":False,"clarification_correct":False,"unsupported_correct":False,
                         "false_acceptance":False,"false_rejection":False,"false_rejection_trial":False,
                         "task_success":False}
            rows.append(missing_row)
            category.setdefault(case["category"],[]).append(missing_row)
            if expected["execution_decision"]=="READY":ready_total+=1
            continue
        provider_ok=pred.get("provider_status")=="SUCCEEDED"
        parse_ok=pred.get("parse_status")=="SUCCEEDED"
        provider_failures+=not provider_ok
        parse_failures+=provider_ok and not parse_ok
        eligible=provider_ok and parse_ok
        decision=pred.get("execution_decision")
        expected_gate=expected["execution_decision"]
        raw_events=_normalized_events(pred,"raw")
        norm_events=_normalized_events(pred,"canonical")
        expected_events=expected.get("events",[])
        expected_canonical=expected.get("canonical_events",[])
        raw_exact=_event_exact(expected_events,raw_events)
        normalized_exact=_event_exact(expected_canonical,norm_events,canonical=True)
        case_field_correct=case_field_total=case_entity_correct=case_entity_total=0
        if "events" in expected:event_exact_total+=eligible;event_exact_correct+=eligible and raw_exact
        pairs,_=_alignment(expected_events,raw_events)
        for i,j in pairs:
            known=_known_fields(expected_events[i]);field_total+=eligible*len(known)
            case_field_total+=eligible*len(known)
            if j is not None:
                matched=sum(_field_value(expected_events[i],f)==_field_value(raw_events[j],f) for f in known)
                field_correct+=eligible*matched
                case_field_correct+=eligible*matched
        canonical_pairs,_=_alignment(expected_canonical,norm_events)
        for i,event in enumerate(expected_canonical):
            for field in ("target_port_id","target_service_id"):
                if field not in event:continue
                entity_total+=eligible
                case_entity_total+=eligible
                matches=[j for pi,j in canonical_pairs if pi==i and j is not None]
                if matches and matches[0]<len(norm_events) and _field_value(event,field)==_field_value(norm_events[matches[0]],field):
                    entity_correct+=eligible
                    case_entity_correct+=eligible
        expected_prefs=expected.get("preferences",{})
        actual_prefs=(pred.get("raw_extraction") or {}).get("extracted_preferences") or {}
        preference_exact=(all(actual_prefs.get(key)==value for key,value in expected_prefs.items())
                          and all(key in expected_prefs for key in actual_prefs))
        preference_total+=eligible
        preference_correct+=eligible and preference_exact
        expected_missing=set(expected.get("missing_fields",[]))
        actual_missing=_unresolved_set(pred.get("unresolved_fields") or (pred.get("normalized_interpretation") or {}).get("unresolved_fields") or (pred.get("raw_extraction") or {}).get("unresolved_fields",[]))
        missing_exact=expected_missing==actual_missing
        missing_total+=eligible
        missing_correct+=eligible and missing_exact
        expected_unsupported=bool(expected.get("unsupported_conditions"))
        actual_unsupported=bool(pred.get("unsupported_conditions") or (pred.get("normalized_interpretation") or {}).get("unsupported_conditions")
                                 or (pred.get("raw_extraction") or {}).get("unsupported_conditions"))
        unsupported_exact=(expected_unsupported==actual_unsupported and
                           (not expected_unsupported or decision=="REJECT"))
        unsupported_total+=eligible
        unsupported_correct+=eligible and unsupported_exact
        normalized_full_exact=(normalized_exact and preference_exact and missing_exact and unsupported_exact)
        expected_fields_match = len(expected_canonical)==len(norm_events)
        if expected_fields_match:
            canonical_pairs,_=_alignment(expected_canonical,norm_events)
            expected_fields_match=all(j is not None and all(
                _field_value(expected_canonical[i],field)==_field_value(norm_events[j],field)
                for field in _known_fields(expected_canonical[i])) for i,j in canonical_pairs)
        harmless_entity_mention_difference=False
        harmless_extra_fields=False
        if eligible and expected_gate=="READY" and decision=="READY" and expected_fields_match:
            raw_pairs_for_extras,_=_alignment(expected_events,raw_events)
            for expected_index,actual_index in raw_pairs_for_extras:
                if actual_index is None:continue
                expected_event=expected_events[expected_index];actual_event=raw_events[actual_index]
                expected_field_set=set(_known_fields(expected_event))
                actual_field_set={field for field in EVENT_FIELDS if field in actual_event and actual_event[field] is not None}
                allowed_extra=set()
                if expected_event.get("target_port_text") and actual_event.get("target_port_id")==expected_event.get("target_port_text"):
                    allowed_extra.add("target_port_id")
                if expected_event.get("target_service_text") and actual_event.get("target_service_id")==expected_event.get("target_service_text"):
                    allowed_extra.add("target_service_id")
                if actual_field_set-expected_field_set-allowed_extra:
                    harmless_extra_fields=True;break
        if eligible and not raw_exact and normalized_exact and len(expected_events)==len(raw_events):
            raw_pairs,_=_alignment(expected_events,raw_events)
            mention_fields={"target_port_text","target_service_text"}
            saw_mention_difference=False
            only_mentions_differ=True
            for expected_index,actual_index in raw_pairs:
                if actual_index is None:
                    only_mentions_differ=False;break
                expected_event=expected_events[expected_index];actual_event=raw_events[actual_index]
                for field in _known_fields(expected_event):
                    expected_value=_field_value(expected_event,field)
                    actual_value=_field_value(actual_event,field)
                    if expected_value==actual_value:continue
                    if field in mention_fields and expected_event.get(field) and actual_event.get(field):
                        saw_mention_difference=True
                    else:
                        only_mentions_differ=False
            harmless_entity_mention_difference=only_mentions_differ and saw_mention_difference
        normalized_total+=eligible
        normalized_correct+=eligible and normalized_full_exact
        gate_correct=decision==expected_gate
        readiness_total_case=eligible
        readiness_case_correct=bool(readiness_total_case and gate_correct and
                                    (decision!="READY" or (raw_exact and normalized_full_exact)))
        readiness_correct+=readiness_case_correct
        if expected_gate=="CLARIFY":
            clarification_case_correct=bool(eligible and decision=="CLARIFY")
            clarify_total+=eligible;clarify_correct+=clarification_case_correct
            clarification_content_correct+=bool(eligible and decision=="CLARIFY" and
                                                  set(expected.get("missing_fields", []))==actual_missing)
            clarification_content_total+=eligible
        else:
            clarification_case_correct=False
        predicted_unresolved=bool(pred.get("unresolved_fields") or
            (pred.get("normalized_interpretation") or {}).get("unresolved_fields") or
            (pred.get("raw_extraction") or {}).get("unresolved_fields"))
        interpretation_correct=(raw_exact and normalized_full_exact and not predicted_unresolved and not actual_unsupported)
        if expected_gate=="READY":
            ready_total+=1
            false_reject_total+=bool(eligible)
            is_false_reject=bool(eligible and decision!="READY")
            false_reject+=is_false_reject
            if eligible and raw_exact:
                false_reject_exact_total+=1
                false_reject_exact+=decision!="READY"
        else:
            is_false_reject=False
        unsafe_acceptance = bool(eligible and decision=="READY" and (
            expected_gate!="READY" or not expected_fields_match or not preference_exact
            or predicted_unresolved or actual_unsupported))
        false_accept_total+=bool(eligible and decision=="READY")
        is_false_accept=unsafe_acceptance
        false_accept+=bool(is_false_accept)
        if eligible:
            for i,j in _alignment(expected_events,raw_events)[0]:
                if j is not None:
                    actual_fields={field for field in EVENT_FIELDS if field in raw_events[j] and raw_events[j][field] is not None}
                    if actual_fields-set(_known_fields(expected_events[i])):
                        extra_field_cases+=1
                        break
        success=bool(eligible and gate_correct and raw_exact and normalized_full_exact)
        task_success+=bool(success)
        confusion[expected_gate][decision or "MISSING"] = confusion[expected_gate].get(decision or "MISSING",0)+1
        row={"case_id":case_id,"category":case["category"],"provider_status":pred.get("provider_status"),
             "parse_status":pred.get("parse_status"),"raw_event_exact":raw_exact,
             "normalized_event_exact":normalized_exact,"normalized_interpretation_exact":normalized_full_exact,
             "execution_decision":decision,
             "expected_decision":expected_gate,"gate_correct":gate_correct,
             "false_acceptance":bool(is_false_accept),
             "unsafe_acceptance":bool(unsafe_acceptance),
             "harmless_extra_fields":bool(harmless_extra_fields),
             "harmless_entity_mention_difference":bool(harmless_entity_mention_difference),
             "false_rejection":bool(is_false_reject) if expected_gate=="READY" else False,
             "false_rejection_trial":bool(eligible and expected_gate=="READY"),
             "false_rejection_after_exact_extraction":bool(eligible and expected_gate=="READY" and raw_exact and decision!="READY"),
             "entity_resolution_failure":any(isinstance(field,dict) and (field.get("code") or "").startswith(
                 ("UNKNOWN_PORT","UNKNOWN_SERVICE","AMBIGUOUS_PORT","AMBIGUOUS_SERVICE","CONFLICTING_ENTITY"))
                 for field in (pred.get("unresolved_fields") or (pred.get("normalized_interpretation") or {}).get("unresolved_fields") or [])),
             "field_correct":case_field_correct,"field_total":case_field_total,
             "entity_correct":case_entity_correct,"entity_total":case_entity_total,
             "preference_correct":bool(eligible and preference_exact),
             "missing_information_correct":bool(eligible and missing_exact),
             "normalized_interpretation_exact":bool(eligible and normalized_full_exact),
             "clarification_correct":clarification_case_correct,
             "clarification_content_correct":bool(eligible and expected_gate=="CLARIFY" and decision=="CLARIFY"
                                                   and set(expected.get("missing_fields", []))==actual_missing),
             "unsupported_correct":bool(eligible and unsupported_exact),"task_success":success}
        rows.append(row);category.setdefault(case["category"],[]).append(row)
        group=case.get("paraphrase_group_id")
        if group:group_rows.setdefault(group,[]).append((eligible,_meaning_signature(pred)))
    valid_rows=[row for row in rows if row.get("provider_status")=="SUCCEEDED" and row.get("parse_status")=="SUCCEEDED"]
    valid_count=len(valid_rows)
    expected_groups={case.get("paraphrase_group_id") for case in cases if case.get("paraphrase_group_id")}
    consistency_values=[]
    for group in expected_groups:
        expected_members=[case["case_id"] for case in cases if case.get("paraphrase_group_id")==group]
        values=group_rows.get(group,[])
        consistency_values.append(bool(len(values)==len(expected_members) and all(ok for ok,_ in values)
                                       and len({signature for _,signature in values})==1))
    consistent=sum(consistency_values)
    cat_metrics={}
    for name,items in category.items():
        eligible_items=[item for item in items if item.get("provider_status")=="SUCCEEDED" and item.get("parse_status")=="SUCCEEDED"]
        clarification_items=[item for item in eligible_items if item.get("expected_decision")=="CLARIFY"]
        false_rejection_trials=[item for item in eligible_items if item.get("false_rejection_trial")]
        cat_predictions=[predictions[item["case_id"]] for item in items if item["case_id"] in predictions]
        cat_latencies=[p["latency_seconds"] for p in cat_predictions
                       if isinstance(p.get("latency_seconds"),(int,float))]
        cat_metrics[name]={
            "cases":len(items),"evaluated":len(eligible_items),
            "event_set_accuracy":_ratio(sum(item["raw_event_exact"] for item in eligible_items),len(eligible_items)),
            "field_accuracy":_ratio(sum(item["field_correct"] for item in eligible_items),
                                     sum(item["field_total"] for item in eligible_items)),
            "canonical_entity_accuracy":_ratio(sum(item["entity_correct"] for item in eligible_items),
                                                sum(item["entity_total"] for item in eligible_items)),
            "recovery_preference_accuracy":_ratio(sum(item["preference_correct"] for item in eligible_items),len(eligible_items)),
            "missing_information_accuracy":_ratio(sum(item["missing_information_correct"] for item in eligible_items),len(eligible_items)),
            "normalized_interpretation_accuracy":_ratio(sum(item["normalized_interpretation_exact"] for item in eligible_items),len(eligible_items)),
            "readiness_accuracy":_ratio(sum(item["gate_correct"] for item in eligible_items),len(eligible_items)),
            "clarification_accuracy":_ratio(sum(item["clarification_correct"] for item in clarification_items),len(clarification_items)),
            "clarification_content_accuracy":_ratio(sum(item.get("clarification_content_correct",False) for item in clarification_items),
                                                       len(clarification_items)),
            "false_acceptance_rate":_ratio(sum(item["false_acceptance"] for item in eligible_items),
                sum(item.get("execution_decision")=="READY" for item in eligible_items)),
            "false_rejection_rate":_ratio(sum(item["false_rejection"] for item in false_rejection_trials),
                                           len(false_rejection_trials)),
            "unsupported_condition_handling":_ratio(sum(item["unsupported_correct"] for item in eligible_items),len(eligible_items)),
            "overall_task_success_rate":_ratio(sum(item["task_success"] for item in items),len(items)),
            "token_usage":{"input":sum(p.get("input_tokens",0) or 0 for p in cat_predictions),
                           "output":sum(p.get("output_tokens",0) or 0 for p in cat_predictions)},
            "latency_seconds":{"count":len(cat_latencies),
                                "mean":statistics.mean(cat_latencies) if cat_latencies else None,
                                "median":statistics.median(cat_latencies) if cat_latencies else None},
        }
    latencies=[p["latency_seconds"] for p in predictions.values() if isinstance(p.get("latency_seconds"),(int,float))]
    input_tokens=sum(p.get("input_tokens",0) or 0 for p in predictions.values())
    output_tokens=sum(p.get("output_tokens",0) or 0 for p in predictions.values())
    return {"scorer_version":SCORER_VERSION,
            "cases_expected":len(cases),"predictions_received":len(predictions),"missing_predictions":len(cases)-len(predictions),
            "provider_failures":provider_failures,"parse_failures":parse_failures,"successfully_parsed_denominator":valid_count,
            "conditional_event_set_accuracy":_ratio(event_exact_correct,event_exact_total),
            "conditional_field_accuracy":_ratio(field_correct,field_total),
            "conditional_canonical_entity_accuracy":_ratio(entity_correct,entity_total),
            "conditional_recovery_preference_accuracy":_ratio(preference_correct,preference_total),
            "conditional_missing_information_accuracy":_ratio(missing_correct,missing_total),
            "conditional_normalized_interpretation_accuracy":_ratio(normalized_correct,normalized_total),
            "conditional_execution_readiness_accuracy":_ratio(readiness_correct,valid_count),
            "conditional_clarification_accuracy":_ratio(clarify_correct,clarify_total),
            "conditional_clarification_content_accuracy":_ratio(clarification_content_correct,clarification_content_total),
            "conditional_unsupported_condition_accuracy":_ratio(unsupported_correct,unsupported_total),
            "false_acceptance_rate":_ratio(false_accept,false_accept_total),
            "unsafe_acceptance_rate":_ratio(false_accept,false_accept_total),
            "false_rejection_after_exact_extraction":_ratio(false_reject_exact,false_reject_exact_total),
            "expected_ready_evaluated":false_reject_total,
            "entity_resolution_failures":sum(row.get("entity_resolution_failure",False) for row in rows),
            "harmless_entity_mention_differences":sum(row.get("harmless_entity_mention_difference",False) for row in rows),
            "extra_field_case_count":extra_field_cases,
            "false_rejection_rate":_ratio(false_reject,false_reject_total),
            "overall_task_success_rate":_ratio(task_success,len(cases)),
            "paraphrase_consistency":_ratio(consistent,len(expected_groups)),"confusion_matrix":confusion,
            "token_usage":{"input":input_tokens,"output":output_tokens,"total":input_tokens+output_tokens},
            "latency_seconds":{"count":len(latencies),"mean":statistics.mean(latencies) if latencies else None,
                                "median":statistics.median(latencies) if latencies else None},
            "per_category":cat_metrics,"case_rows":rows}
