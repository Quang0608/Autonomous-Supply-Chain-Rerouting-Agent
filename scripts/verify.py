"""Run bounded offline checks or a read-only live integration preflight."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def run_check(label: str, command: list[str], *, cwd: Path = ROOT) -> bool:
    """Run one check, show its exact command and elapsed time, and return success."""
    rendered = subprocess.list2cmdline(command) if os.name == "nt" else " ".join(command)
    print(f"\n[{label}] {rendered}", flush=True)
    started = time.monotonic()
    try:
        result = subprocess.run(command, cwd=cwd, check=False)
        code = result.returncode
    except OSError as exc:
        code = 127
        print(f"Could not start check: {exc}")
    elapsed = time.monotonic() - started
    print(f"[{label}] {'PASS' if code == 0 else 'FAIL'} (exit {code}, {elapsed:.1f}s)")
    return code == 0


def _effective_value(name: str, env_file: Path) -> str | None:
    """Read a named setting without displaying it; process env overrides dotenv."""
    if name in os.environ:
        return os.environ[name]
    try:
        from dotenv import dotenv_values
        return dotenv_values(env_file).get(name) if env_file.is_file() else None
    except Exception:
        return None


def preflight_live() -> bool:
    """Check local live prerequisites without starting services or making API calls."""
    checks: list[tuple[str, bool, str]] = []
    checks.append(("Python 3.12", sys.version_info[:2] == (3, 12), sys.version.split()[0]))

    for module in ("langgraph", "neo4j", "langchain_openai", "dotenv"):
        try:
            __import__(module)
            available = True
        except Exception:
            available = False
        checks.append((f"Python dependency: {module}", available, "importable" if available else "missing"))

    env_file = ROOT / ".env.benchmark"
    checks.append((".env.benchmark", env_file.is_file(), "present" if env_file.is_file() else "missing"))
    password = _effective_value("NEO4J_BENCHMARK_PASSWORD", env_file)
    checks.append(("NEO4J_BENCHMARK_PASSWORD", bool(password), "configured" if password else "missing"))
    key_variable = _effective_value("AGENT_LLM_API_KEY_ENV", env_file) or "OPENAI_API_KEY"
    api_key = _effective_value(key_variable, env_file)
    checks.append((f"LLM credential variable: {key_variable}", bool(api_key),
                   "configured" if api_key else "missing"))

    dataset = ROOT / "data/builds/research_1500"
    expected = ("dataset_manifest.json", "ports.json", "services.json", "shipments.json", "route_plans.json")
    absent = [name for name in expected if not (dataset / name).is_file()]
    checks.append(("Canonical research_1500 files", not absent,
                   "present" if not absent else "missing: " + ", ".join(absent)))

    parity_path = ROOT / "data/benchmark-results/neo4j_research_1500_parity.json"
    parity_ok = False
    parity_detail = "missing"
    if parity_path.is_file():
        try:
            parity = json.loads(parity_path.read_text(encoding="utf-8"))
            parity_ok = parity.get("result") == "PASS" and parity.get("mismatch_count") == 0
            parity_detail = "PASS, zero mismatches" if parity_ok else "not a zero-mismatch PASS"
        except (OSError, json.JSONDecodeError):
            parity_detail = "unreadable JSON"
    checks.append(("Recorded Neo4j parity report", parity_ok, parity_detail))

    try:
        with socket.create_connection(("127.0.0.1", 7688), timeout=1.5):
            neo4j_up = True
    except OSError:
        neo4j_up = False
    checks.append(("Benchmark Neo4j Bolt port 7688", neo4j_up,
                   "accepting TCP connections" if neo4j_up else "unavailable (service not started or unhealthy)"))

    for label, ok, detail in checks:
        print(f"[{ 'PASS' if ok else 'BLOCKED' }] {label}: {detail}")
    blocked = sum(not ok for _, ok, _ in checks)
    print(f"Live preflight: {'PASS' if blocked == 0 else f'BLOCKED ({blocked} prerequisite(s))'}")
    return blocked == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--quick", action="store_true", help="Run representative offline regression suites")
    modes.add_argument("--full", action="store_true", help="Run all pytest tests, compile checks, and diff whitespace check")
    modes.add_argument("--preflight-live", action="store_true", help="Read-only local LLM/Neo4j prerequisite checks")
    args = parser.parse_args(argv)

    if args.preflight_live:
        return 0 if preflight_live() else 2

    checks: list[tuple[str, list[str]]] = []
    if args.quick:
        tests = ["tests/test_phase3.py", "tests/test_phase4.py", "tests/test_phase6_agent.py", "tests/test_phase6_sessions.py"]
        checks.append(("offline focused pytest", [sys.executable, "-m", "pytest", "-q", *tests]))
    else:
        checks.append(("full offline pytest", [sys.executable, "-m", "pytest", "-q"]))
        checks.append(("Python compile check", [sys.executable, "-m", "compileall", "-q", "src", "scripts"]))
        checks.append(("git diff whitespace check", ["git", "diff", "--check"]))

    results = [run_check(label, command) for label, command in checks]
    failed = sum(not result for result in results)
    print(f"Verification: {'PASS' if failed == 0 else f'FAIL ({failed} check(s))'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
