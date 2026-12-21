"""Executed in an isolated Git archive by evaluation_runner.py."""
from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

from src.maritime.agent.models import NoticeInterpretation
from src.maritime.agent.workflow import AgentConfig, MaritimeAgent
import src.maritime.agent.workflow as workflow


def main(path: str, dataset_dir: str | None = None, policy_path: str | None = None) -> int:
    capture = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        interpretation = NoticeInterpretation.model_validate(capture["raw_extraction"])
    except Exception as exc:
        print(json.dumps({"parsed_extraction": None, "normalized_interpretation": None,
                          "semantic_verification": None, "canonical_events": [],
                          "execution_decision": "REJECT", "parse_status": "FAILED",
                          "replay_error": type(exc).__name__}))
        return 0

    class CapturedInterpreter:
        identity = "BaselineOfflineCaptureReplay/v1"
        mode = "LLM_STRUCTURED_OUTPUT"
        def interpret(self, _notice): return interpretation

    def stop_before_engine(state, runtime):
        return runtime.context.enter("analyze_impact")
    stop_before_engine.__name__ = "_analyze_impact"
    original_node = workflow._analyze_impact
    workflow._analyze_impact = stop_before_engine
    try:
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(prefix="nlp-baseline-run-") as temp:
            config = AgentConfig(Path(dataset_dir) if dataset_dir else root / "data/builds/research_1500",
                                 Path(policy_path) if policy_path else root / "config/recovery_policy.json",
                                 Path(temp) / "run")
            response = MaritimeAgent(config, CapturedInterpreter()).run(
                {"notice": capture["notice"], "preferences": capture.get("preferences", {})})
            norm_ref=next((ref for ref in response.evidence_refs
                           if ref.relative_path=="normalized_interpretation.json" and ref.tool=="validation"),None)
            if norm_ref is not None:
                normalized=json.loads((Path(temp)/"run"/response.execution.run_id/
                                       norm_ref.relative_path).read_text(encoding="utf-8"))
            else:
                canonical=[item.model_dump(mode="json") for item in response.events]
                readiness=("READY" if response.status=="COMPLETED" else
                           "CLARIFY" if response.status=="CLARIFICATION_REQUIRED" else "REJECT")
                normalized={"schema_version":"baseline-replay-adapter/1",
                            "events":canonical,"canonical_events":canonical,
                            "extracted_preferences":interpretation.extracted_preferences,
                            "effective_preferences":capture.get("preferences",{}),
                            "unresolved_fields":[item.model_dump(mode="json") for item in response.unresolved_fields],
                            "unsupported_conditions":interpretation.unsupported_conditions,
                            "semantic_verification":[],"execution_readiness":readiness}
            semantic_ref=next((ref for ref in response.evidence_refs
                               if ref.relative_path=="semantic_validation.json" and ref.tool=="validation"),None)
            if semantic_ref is not None:
                semantic=json.loads((Path(temp)/"run"/response.execution.run_id/
                                     semantic_ref.relative_path).read_text(encoding="utf-8"))
                normalized["semantic_verification"]=semantic.get("checks",[])
            decision = ("READY" if response.status == "COMPLETED" and
                        any(node.node == "analyze_impact" for node in response.execution.nodes)
                        else "CLARIFY" if response.status == "CLARIFICATION_REQUIRED" else "REJECT")
            print(json.dumps({"parsed_extraction": interpretation.model_dump(mode="json"),
                              "normalized_interpretation": normalized,
                              "semantic_verification": normalized["semantic_verification"],
                              "canonical_events": normalized["canonical_events"], "execution_decision": decision,
                              "parse_status": "SUCCEEDED", "execution_status": response.status,
                              "semantic_validation_status": {"COMPLETED":"PASSED",
                                  "CLARIFICATION_REQUIRED":"CLARIFICATION_REQUIRED","FAILED":"REJECTED"}.get(response.status,"NOT_RUN"),
                              "execution_nodes": [node.node for node in response.execution.nodes],
                              "execution_errors": [item.model_dump(mode="json") for item in response.errors]}))
    finally:
        workflow._analyze_impact = original_node
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], *(sys.argv[2:4])))
