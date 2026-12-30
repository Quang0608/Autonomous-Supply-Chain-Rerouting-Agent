"""Run the maritime agent with mock or configured LangChain interpretation."""
import argparse
import json
from pathlib import Path
import sys

from pydantic import ValidationError
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=ROOT / ".env", override=False)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from maritime.agent.interpretation import MockNoticeInterpreter, ScriptedFollowUpInterpreter
from maritime.agent.models import DEFAULT_MAX_REQUEST_BYTES, NoticeInterpretation, Schema
from maritime.agent.sessions import SessionError
from maritime.agent.workflow import AgentConfig, MaritimeAgent, guard_input_path
from maritime.agent.llm import interpreter_from_environment

DATASET = ROOT / "data/builds/research_1500"
POLICY = ROOT / "config/recovery_policy.json"


class DevelopmentFixture(Schema):
    request: dict
    interpretation: NoticeInterpretation


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interpreter", choices=("mock", "llm"), default="mock")
    parser.add_argument("--fixture", type=Path, help="Independent structured fixture for mock mode")
    parser.add_argument("--notice", help="Natural-language notice for LLM mode")
    parser.add_argument("--notice-file", type=Path, help="UTF-8 notice file for LLM mode")
    parser.add_argument("--investigation-request", help="Optional bounded request for relevant KG facts in kg_grounded or adaptive mode")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--policy", type=Path, default=POLICY)
    parser.add_argument("--backend", choices=("json", "neo4j"), default="json")
    parser.add_argument("--mode", choices=("deterministic", "kg_grounded", "adaptive"), default="deterministic",
                        help="Use the legacy workflow, 6.3-C KG planner, or 6.3-D adaptive recovery planner.")
    parser.add_argument("--neo4j-uri")
    parser.add_argument("--neo4j-database")
    parser.add_argument("--parity-report", type=Path, help="Operational Neo4j parity attestation")
    parser.add_argument("--output", type=Path, default=ROOT / "data/agent-runs")
    parser.add_argument("--preferences", help="JSON object replacing the fixture's recovery preferences")
    parser.add_argument("--max-request-bytes", type=int, default=DEFAULT_MAX_REQUEST_BYTES)
    parser.add_argument("--session-action", choices=("start", "inspect", "resume", "mark-uncertain"),
                        help="Opt in to durable session start, inspection, or continuation.")
    parser.add_argument("--session-id", help="Existing session ID for inspect or resume.")
    parser.add_argument("--resume-request", help="Complete corrected request JSON for session resume.")
    parser.add_argument("--reply", help="Natural-language reply to pending session questions.")
    parser.add_argument("--followup-fixture", type=Path,
                        help="Optional scripted follow-up outputs for mock-mode session resumes.")
    parser.add_argument("--expected-revision", type=int,
                        help="Required compare-and-set revision when marking an abandoned running session uncertain.")
    args = parser.parse_args()
    try:
        fixture = None
        inspection_only = args.session_action in {"inspect", "mark-uncertain"}
        if inspection_only:
            # Checkpoint inspection and uncertain-session marking need no provider setup.
            request = None
            interpreter = MockNoticeInterpreter(NoticeInterpretation())
        elif args.interpreter == "mock":
            if args.fixture is None or args.notice is not None or args.notice_file is not None:
                parser.error("mock mode requires --fixture and accepts no direct notice arguments")
            fixture = DevelopmentFixture.model_validate_json(guard_input_path(args.fixture).read_bytes())
            request = fixture.request
            interpreter = MockNoticeInterpreter(fixture.interpretation)
        else:
            if args.fixture is not None or (args.notice is None) == (args.notice_file is None):
                parser.error("llm mode requires exactly one of --notice or --notice-file")
            notice = args.notice
            if args.notice_file is not None:
                notice = guard_input_path(args.notice_file).read_text(encoding="utf-8")
            request = {"notice": notice}
            interpreter = interpreter_from_environment()
        if args.preferences is not None:
            request = {**request, "preferences": json.loads(args.preferences)}
        if args.investigation_request is not None:
            request = {**request, "investigation_request": args.investigation_request}
        config = AgentConfig(
            dataset_dir=args.dataset, policy_path=args.policy, artifact_root=args.output, backend=args.backend,
            execution_mode=args.mode,
            neo4j_uri=args.neo4j_uri, neo4j_database=args.neo4j_database, parity_report_path=args.parity_report,
            max_request_bytes=args.max_request_bytes,
            expected_dataset_sha256="b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46"
            if args.dataset.resolve() == DATASET else None,
            expected_policy_sha256="93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0"
            if args.policy.resolve() == POLICY else None,
        )
        followup_interpreter = None
        if args.followup_fixture is not None:
            scripted = json.loads(guard_input_path(args.followup_fixture).read_text(encoding="utf-8"))
            followup_interpreter = ScriptedFollowUpInterpreter(scripted if isinstance(scripted, list) else [scripted])
        agent = MaritimeAgent(config, interpreter, followup_interpreter=followup_interpreter)
        if args.session_action == "inspect":
            if not args.session_id:
                parser.error("session inspection requires --session-id")
            result = agent.inspect_session(args.session_id)
        elif args.session_action == "resume":
            if not args.session_id or ((args.resume_request is None) == (args.reply is None)):
                parser.error("session resume requires --session-id and exactly one of --reply or --resume-request")
            continuation = args.reply if args.reply is not None else json.loads(args.resume_request)
            result = agent.resume_session(args.session_id, continuation)
        elif args.session_action == "mark-uncertain":
            if not args.session_id or args.expected_revision is None:
                parser.error("mark-uncertain requires --session-id and --expected-revision")
            result = agent.mark_uncertain_session(args.session_id, args.expected_revision)
        elif args.session_action == "start":
            result = agent.start_session(request)
        else:
            response = agent.run(request)
            result = None
    except ValidationError as exc:
        print(json.dumps({"status": "FAILED", "error": "Invalid request or development fixture.",
                          "issues": [{"location": item["loc"], "type": item["type"]}
                                     for item in exc.errors(include_input=False, include_context=False)]}),
              file=sys.stderr)
        return 2
    except SessionError as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc), "code": exc.code}), file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "FAILED", "error": "Development configuration or evidence I/O failed.",
                          "exception_type": type(exc).__name__}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"status": "FAILED", "error": "Interpreter configuration or provider call failed.",
                          "exception_type": type(exc).__name__}), file=sys.stderr)
        return 2
    if args.session_action:
        print(result.model_dump_json(indent=2))
        return 2 if result.status in {"FAILED", "BLOCKED"} else 0
    print(json.dumps(response.model_dump(mode="json"), indent=2))
    return 2 if response.status == "FAILED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
