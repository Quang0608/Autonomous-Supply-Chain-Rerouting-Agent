# Phase 6.1 implementation report

## A. Baseline repository state

The starting branch was `phase6-agent-dev` at `3935be99bffd64cea555364dda547c12537c7910`. The working tree was clean. The branch already contained the verified Phase 5 commit `b5c6bc773b6bcf096652a50490d23c0021bd4d49`, and the two commits had identical trees. Development used Windows PowerShell and Python 3.12.1 in the existing `.venv`.

The pre-change `python -m pytest -q` run recorded **131 passed, 7 failed, 11 errors**, plus 25 passing subtests. The failures and setup errors came from existing benchmark identity checks. The Windows checkout used `core.autocrlf=true`. The frozen-input guard failed on `examples/phase5/SC-002/scenario.json`, whose LF Git blob matches its historical SHA-256. SC-007's candidate revision guard also failed. Its pinned reference matches the CRLF working file, while its pinned notice and scenario match LF Git blobs.

| Frozen input | Verified SHA-256 before and after implementation |
| --- | --- |
| `data/builds/research_1500/dataset_manifest.json` | `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46` |
| `config/recovery_policy.json` | `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0` |

## B. Architecture implemented

The agent package implements a public `MaritimeAgent.run` entry point and a compiled LangGraph `StateGraph`. Trusted configuration supplies the repository, dataset and policy. The graph receives a per-run context with a dependency-injected `NoticeInterpreter` and repository factory. `MockNoticeInterpreter` copies an injected result from independent structured development input and returns it for the run. It exposes its identity and mode in metadata. External tracing is disabled and LLM telemetry is `NOT_APPLICABLE`. No model-provider integrations or API calls were used. [Architecture and setup](phase6_architecture.md)

The runtime audit identified production Phase 3 analysis and validation, Phase 4 ranked recovery, request preferences, and the read-only JSON/Neo4j repository as reuse points. The evaluation contracts, normalization and metrics were inspected to determine output semantics. The runtime implements status projection from production evidence and imports no evaluator code. The existing Neo4j preflight continues to load only the operational parity attestation and operational graph data.

## C. LangGraph workflow

```mermaid
flowchart TD
    S([START]) --> I[interpret_notice]
    I --> V[validate_event]
    V -->|Missing fields| C[request_clarification] --> E([END])
    V -->|Invalid or failed| F[handle_failure] --> E
    V -->|Valid| A[analyze_impact]
    A -->|Failed| F
    A -->|Verified empty membership| R[finalize_response] --> E
    A -->|Affected shipments| P[compute_recovery]
    P -->|Failed| F
    P -->|Analytical result| R
```

Interpretation and event validation gate both engines. The Phase 3 node establishes membership before the graph decides whether to invoke recovery. The Phase 4 node projects the ranked evidence and verifies the embedded Phase 3 run. The terminal nodes assemble the response and persist trace and evidence. An operator handoff and a finite-scope search result remain shipment decisions within a completed analysis.

## D. Schemas

The Pydantic request accepts a bounded UTF-8 notice and the existing recovery preference fields. Extra fields, including caller-supplied run IDs and benchmark fields, are rejected. The partial interpretation model preserves optional event fields, missing fields, questions, source spans, and interpretation errors. Canonical events require an exact supported type and target, UTC timestamps, a positive duration and explicit operation scope or departure semantics. The scenario envelope uses Phase 3 schema version 1.0 and event IDs generated in candidate order under a runtime-generated request ID.

The graph state contains affected-only projections and evidence IDs. Membership is null before verified Phase 3 and an empty list after a verified zero-impact result. The response exposes scenario status, canonical events, clarification, impact causes, per-shipment decisions and alternatives, evidence-backed claims, trace metadata, errors and limitations. A replacement route recommendation is taken directly from the validated ranked alternatives. Interrupted fixed plans preserve destination ETA and downstream deadline uncertainty.

## E. Phase 3 and 4 integration

- Phase 3 uses `analyze(dataset_dir, scenario_raw, repository=repo, investigation="full")`. Its report, affected rows, and full no-recovery cohort are persisted. Duplicate shipment IDs, an inconsistent cohort, scenario mismatch, and dataset identity mismatch fail closed.
- Phase 4 uses `recover_ranked(dataset_dir, scenario_raw, policy, preferences=prefs, repository=repo)`. The adapter retains its complete raw result, including legacy search and constraint checks, ranked alternatives and diagnostics. The response contains affected-shipment recovery rows only.
- The explicit and embedded Phase 3 results are compared by normalized scenario, full impact and no-recovery contents, and report. The same in-process repository instance serves both calls. On disagreement the agent keeps both raw outputs, returns a typed integrity error, and withholds recovery decisions while retaining the confirmed preceding Phase 3 membership.
- Six JSON parity cases covered port departure closures and service suspensions under `MIN_COST`, `EARLIEST_ETA`, and `MIN_LEGS`. Persisted raw outputs matched direct engine outputs for the same runtime scenario and request preferences. The response preserved membership, full cause records, statuses, rank order, timed itinerary signatures, ETA, modeled costs, and completeness.

## F. Evidence and execution tracing

`data/agent-runs/<run_id>/manifest.json` records the SHA-256, tool, timestamp, run ID, path, and input identities for each artifact. The trace records graph transitions, interpreter identity, tool-call timings, evidence references, and structured errors. For a completed recovery the graph records `interpreter → phase3 → phase4`. The engine section separately records `phase3_explicit`, `phase4_ranked`, and `phase3_embedded_in_phase4` with `agrees_with_explicit_phase3: true`. When a tool throws before returning, its trace retains the input reference and the error. A returned but inconsistent result retains the output reference as well.

Structured claims point into persisted evidence with an artifact ID and JSON pointer. For example, the selected recovery ETA and modeled cost point into the first ranked alternative of the affected shipment in `phase4/output.json`. Verified empty membership is grounded in the Phase 3 report and full outcome cohort. Tests recomputed hashes and resolved claim pointers against the persisted bytes.

## G. Development demonstration runs

All observations used `MOCK_STRUCTURED_INPUT`. The first four used the independent synthetic dataset at `tests/fixtures/phase4/minimal`. The fifth input used the first departure in the operational dataset and a one-minute closure window created independently of the evaluator. These are development smoke runs.

| Run ID | Input | Result | Engine tool calls |
| --- | --- | --- | --- |
| `478553a9-7b1d-44d7-85be-71f9b8854789` | Departure closure | `COMPLETED`, `SHIP-1` recovered. Selected ETA `2025-01-05T00:00:00Z`, full revised modeled cost USD 2.00. | Phase 3 and Phase 4 |
| `e84fc294-7b39-465b-972e-1e9a6aa260a3` | Closure outside the planned window | `COMPLETED` with verified empty membership. | Phase 3 |
| `bb0a323f-a985-45ef-a7d8-2b0146b26d63` | Closure with missing times and scope | `CLARIFICATION_REQUIRED` with three questions and null affected membership. | None |
| `6a1173a0-6840-474f-bb72-98a8d9787c4e` | Arrival closure | `COMPLETED`, `SHIP-1` requires operator intervention. Vessel state and carrier-authorized diversion options remain missing. | Phase 3 and Phase 4 |
| `3b95c1f6-86e8-4ba4-a9a4-e870c5db3aea` | Independent canonical JSON departure closure | `COMPLETED`, 1,500 shipments analyzed, one shipment recovered, explicit and embedded impact agreed. | Phase 3 and Phase 4 |

## H. Tests and backend coverage

| Verification | Result |
| --- | --- |
| Baseline full checkout suite | 131 passed, 7 failed, 11 errors, 25 subtests passed |
| New Phase 6.1 tests | 57 passed |
| Production and agent tests under `tests/` | 147 passed, 25 subtests passed |
| Full checkout suite with Phase 6.1 | 188 passed, 7 failed, 11 errors, 25 subtests passed. The benchmark failure and error set matched the baseline. |
| Isolated Phase 5 baseline with matching pinned bytes where available | 147 passed, 2 failed, 25 subtests passed. Copying matching LF or CRLF bytes into a scratch tree resolved the checkout line-ending failures. Remaining candidate inventory and staging checks disagree with checked-in pins. |
| Dependency and entry-point smoke tests | `pip check` passed. Both existing Phase 3 analysis and ranked Phase 4 CLI commands ran successfully on the independent fixture. All four Phase 6 CLI fixtures ran without model credentials. |
| Live Neo4j | **Passed after the container became available.** The read-only repository and canonical parity tests passed, and the Phase 6 agent completed a full-cohort Phase 3/4 run against the isolated database. |

New coverage includes request bounds and preferences, canonical validation, graph routing, mixed outcomes, delayed fixed connections, missed connections, compound disruptions, scoped non-recovery, search exhaustion limits, engine and repository failures, mismatch retention, repeatability, credential redaction, protected artifact paths, and dependency isolation. The deterministic production regression suite passed. After the container became available, `tests/test_maritime_repository.py` and `tests/test_neo4j_benchmark.py` passed with **12 passed, 7 subtests passed**. The live Phase 6 run `322de33e-0d6b-449b-90e5-b5f47c7f0574` used the verified operational graph and completed with 1,500 shipments, one affected shipment, one ranked recovery, and Phase 3 agreement between the graph tool call and Phase 4's embedded analysis. This verifies live Neo4j adapter integration for the run. A same-scenario Neo4j-vs-JSON route-search parity comparison was not run.

## I. Preservation verification

Both frozen SHA-256 values match, and the four canonical operational file digests match the manifest. Git reports no changes in the Phase 3/4 engines, replay constraints, recovery policy, existing CLIs, Phase 3 disruption schema, historical examples or evaluator tree. Benchmark references, candidate expected outcomes, human dispositions, and the SC-005 diagnostic package were preserved. The complete benchmark suite remains sensitive to baseline checkout byte differences. No benchmark fixtures were used by the Phase 6 runtime.

The adjudication report records fourteen pending reviews and one inconclusive case, SC-005. The staging manifest is `STAGING_ONLY` with `freeze_eligible: false`. During the isolated baseline run, staged-manifest verification also differed because the existing manifest pins workspace commit `9066e1e64f705f1337aa30e94548113f72942912`, while the current Phase 6 branch starts at `3935be99bffd64cea555364dda547c12537c7910`. Candidate inventory and frozen historical ledger failures persisted after matching line endings were supplied. Repairing these pins or refreshing the manifest would modify protected benchmark adjudication or staging evidence, so those repository baseline failures remain unresolved. No formal 45-run agent evaluation was executed. [Adjudication readiness](../evaluation/benchmark_v2/reports/adjudication_readiness.md) · [Staging manifest](../evaluation/benchmark_v2/reports/staging_manifest.json)

## J. Known limitations

The current interpreter accepts supplied structured facts and has no natural-language interpretation capability. Entity resolution is limited to exact IDs and clarification requires a fresh request. Live Neo4j coverage depends on the verified isolated operational graph being online. The baseline candidate, historical-ledger, and staging-manifest checks remain inconsistent with the checked-in workspace. Human review and release authorization are still pending. Artifact path and import checks provide a code-level boundary. OS-level runtime and evaluation isolation and durable execution remain later work. Phase 6.2 was not started.

## K. Files changed

| Change | Files |
| --- | --- |
| Modified | `.gitignore`, `requirements.txt` |
| Added dependency lock | `requirements-py312.lock` |
| Added runtime package | `src/maritime/agent/__init__.py`, `evidence.py`, `interpretation.py`, `models.py`, `tools.py`, `workflow.py` |
| Added CLI | `scripts/phase6_agent.py` |
| Added tests | `tests/test_phase6_agent.py` |
| Added independent development fixtures | `tests/fixtures/phase6/clarification.json`, `departure_closure.json`, `no_impact.json`, `operator_intervention.json` |
| Added reports | `docs/phase6_architecture.md`, `docs/phase6_1_implementation_report.md` |

## L. Git status

The checkout remains on `phase6-agent-dev` at `3935be99bffd64cea555364dda547c12537c7910`. The working tree contains the unstaged modifications and untracked additions listed above. The development runs are ignored under `data/agent-runs/`. No commit or push was made.

## M. Milestone decision

**PARTIAL — SPECIFIC INTEGRATION BLOCKERS REMAIN**

The JSON-backed foundation and deterministic regression suite passed, and the live Neo4j agent integration completed against the verified isolated graph. Benchmark candidate, historical ledger, and staging manifest assertions remain inconsistent with their checked-in pins. The current milestone status stays partial until those baseline failures are resolved without changing protected benchmark evidence.
