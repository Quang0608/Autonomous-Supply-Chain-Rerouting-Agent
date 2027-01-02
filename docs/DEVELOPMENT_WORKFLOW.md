# Development workflow

## Normal cycle

Understand the task → define acceptance criteria → implement the smallest scoped change → verify → diagnose and fix confirmed defects → reverify → review the diff → report actual results. Use `AGENTS.md` for persistent project rules and the matching skill under `.agents/skills/` for focused instructions. Skills may be invoked by name when supported by the current client (for example, `$implement-feature`); otherwise read the skill's `SKILL.md` directly. Skill picker discovery is client-dependent.

For a small change, state the criterion and run a focused regression. For a substantial feature, inspect the relevant phase report and contracts, write a short plan, add regression coverage, and run `python scripts/verify.py --quick` followed by full verification when warranted. For experimental agent behavior, use `evaluate-agent`: freeze candidate/configuration/references and call allocation, then preflight and preserve all outcomes. Engineering verification and behavioral evaluation are different claims.

## Environment setup

Python 3.12.1 is the observed project environment in this checkout. Use the local virtual environment and its interpreter; do not silently change application dependencies.

PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pytest --version
```

Bash:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python --version
.venv/bin/python -m pytest --version
```

`requirements.txt` holds application dependencies; `requirements-dev.txt` pins the test runner. `requirements-py312.lock` records a fully resolved Python 3.12 environment. The local `.venv`, `.env`, `.env.benchmark`, generated datasets, and run outputs are ignored. Obtain authorized upstream data separately; do not put credentials or private data into tracked files.

## Offline and live work

| Offline development (default) | Live integration (explicit) |
|---|---|
| Fixture/unit/replay tests. No paid model calls. Neo4j is unnecessary unless a particular check explicitly requires it. | Isolated benchmark Neo4j, canonical dataset, zero-mismatch parity, configured LLM credential, approved bounded calls. |

Offline checks:

```powershell
.\.venv\Scripts\python.exe scripts/verify.py --quick
.\.venv\Scripts\python.exe scripts/verify.py --full
```

`--quick` runs Phase 3, Phase 4, agent, and session regression suites. `--full` runs the complete pytest suite, Python compile checks, and `git diff --check`. A failed command fails the verifier; a quick pass does not mean full verification passed. Tests may require ignored local dataset files; the verifier reports actual pytest status rather than silently skipping failures.

Before any authorized live integration, use the read-only preflight:

```powershell
.\.venv\Scripts\python.exe scripts/verify.py --preflight-live
```

This checks Python/dependency imports, required variable presence without printing values, canonical local files, the recorded parity result, and a TCP connection on benchmark Bolt port 7688. It does not start Docker, import/reset graph data, or call an LLM. A PASS confirms local prerequisites only; it does not replace an authenticated Neo4j audit immediately before an experiment. See `docker-compose.benchmark.yml` and `docs/phase5_2f_a2_neo4j_benchmark.md`; the benchmark uses ports 7475/7688 and a distinct persistent volume. Never reset or remove it during verification. Do not switch to the development graph on 7687 implicitly.

## Verification record

For each acceptance criterion, record:

| Requirement | Check command | Expected | Actual | Status | Evidence path / unresolved risk |
|---|---|---|---|---|---|
| Concrete criterion | Exact command | Expected result | Observed result | PASS / FAIL / BLOCKED | Artifact or reason |

Review `git diff` for scope, sensitive files, generated outputs, and documentation claims. Do not add local data, secrets, run artifacts, or unrelated refactors. Report exact commands and exit/results; distinguish not run, blocked, and passed.

For important implementation work, a fresh independent review can use `review-code` or `verify-implementation`; delegation is optional. For a long task, keep a short resumption note in the relevant existing phase report or task note: starting HEAD, task, attempted changes, actual tests, unresolved blocker, next command. Do not create a parallel planning system.
