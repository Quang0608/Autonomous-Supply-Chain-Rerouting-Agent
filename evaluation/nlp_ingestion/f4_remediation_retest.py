"""Durable focused F4 remediation retest for the latest schema/prompt."""
import json, os
from pathlib import Path
from dotenv import load_dotenv
from evaluation.nlp_ingestion.evaluation_runner import REPO, load_cases
from evaluation.nlp_ingestion.final_experiment_runner import (
    _allocation_lock, _historical_inputs, _write_json_atomic, capture_one,
)
from src.maritime.agent.llm import (
    INTERPRETATION_SCHEMA_VERSION, PROVIDER_SCHEMA_SHA256, PROMPT_SHA256,
    PROMPT_VERSION, LLMConfig, LangChainNoticeInterpreter,
)

LEDGER=REPO/"data/agent-runs/phase6_live_dev/nlp_ingestion_f4_remediation_focused_allocation.json"
OUT=REPO/"reports/phase6_2F4_remediation_focused_captures.jsonl"
IDS=("S02","P10","U01","U02","D12")


def main():
 load_dotenv(REPO/".env")
 dev={r["case_id"]:r for r in load_cases("development")}
 hist={r["case_id"]:r for r in _historical_inputs()}
 src={k:(hist[k] if k=="D12" else dev[k]) for k in IDS}
 with _allocation_lock(LEDGER):
  if not LEDGER.exists():
   _write_json_atomic(LEDGER,{
    "schema_version":"phase6-2F4-remediation-focused-v1",
    "experiment_id":"phase6-2F4-remediation-focused",
    "authorized_calls":5,"reserved_calls":0,"completed_calls":0,
    "failed_calls":0,"in_flight":None,"calls":[],"plan":list(IDS),
    "prompt_version":PROMPT_VERSION,"prompt_sha256":PROMPT_SHA256,
    "schema_version_identity":INTERPRETATION_SCHEMA_VERSION,
    "schema_sha256":PROVIDER_SCHEMA_SHA256,
    "model":"gpt-5.4-mini-2026-03-17",
    "generation_settings":{"temperature":0,"max_output_tokens":4000,
     "reasoning_effort":"none","provider_retries":0,
     "interpretation_attempts":1,"external_tracing":False},
   })
 ledger=json.loads(LEDGER.read_text(encoding="utf8"))
 existing=[json.loads(x) for x in OUT.read_text(encoding="utf8").splitlines()] if OUT.exists() else []
 if ledger.get("plan")!=list(IDS) or ledger.get("in_flight") or ledger.get("reserved_calls")!=len(existing): raise ValueError("Focused ledger/capture mismatch")
 cfg=LLMConfig(model="gpt-5.4-mini-2026-03-17",temperature=0,max_output_tokens=4000,reasoning_effort="none",max_retries=0,max_attempts=1,tracing=False)
 it=LangChainNoticeInterpreter(cfg)
 for cid in IDS[len(existing):]:
  row=capture_one({"case_id":cid,"prompt_name":"f4_remediation_latest"},src[cid],it,allocation=LEDGER,output=OUT,prompt_version=PROMPT_VERSION,schema_version=INTERPRETATION_SCHEMA_VERSION,schema_sha256=PROVIDER_SCHEMA_SHA256)
  print(cid,row["provider_status"],row["parse_status"],flush=True)
  if row["provider_status"]!="SUCCEEDED" or row["parse_status"]!="SUCCEEDED": break

if __name__=="__main__": main()
