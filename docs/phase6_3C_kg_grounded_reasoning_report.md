# Phase 6.3C KG-grounded reasoning and tool selection

## Final remaining-issues verification (2026-12-29)

**Final recommendation: READY_FOR_PHASE_6_3D**

This is the authoritative final development verification for the candidate described below. Phase 6.3-D and the formal held-out benchmark were not started. Historical results later in this file remain as records of earlier candidates and are superseded where they disagree with this section.

### Frozen candidate and run

- Branch `phase6-agent-dev`, HEAD `77aef3051ad82983b7b9124b374e73ab37aca1ff`, with the reviewed working-tree changes identified by plan diff SHA-256 `9101482b937b88f3b36a79a27220f7ac2786462191bdc7c1970c569c76e0b1c6`.
- Frozen plan: `data/agent-runs/phase6_3C_remaining_final_candidate_v3_20261229T122000Z_prepared/predeclared_plan.json`. Final canary and matrix: `data/agent-runs/phase6_3C_remaining_final_matrix_v3_20261229T122100Z/`.
- Planner prompt SHA-256 `0228c67ba05ceb27578d9fd756c3fb0f267929249573c2bbfda444e6b6b8d708`; planner schema SHA-256 `f55417b212bde0d785075415a59ca57039f572cdb1519abf292872c42e8f9213`; verification harness SHA-256 `e0d643446f950cccce2f618e294ef96f474d195f1b8aeaa33ee68ba0a891d27e`. Interpreter prompt version is `maritime-notice-interpreter-v7-recovery-intent`.
- Configured OpenAI model `gpt-5.4-mini` resolved to `gpt-5.4-mini-2026-03-17`. Backend was Neo4j 5.26.32 at `bolt://127.0.0.1:7688`, database `neo4j`. Dataset SHA-256 `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`; recovery policy SHA-256 `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`. Preparation parity was PASS with zero mismatches. Direct Phase 3/4 references and independent Neo4j facts were frozen before model runs. No held-out data was used.
- Allocation was recorded before execution at a cumulative cap of 320 attempts, eight attempts per case, no SDK retries, and 218 preserved prior attempts. The final v3 canary and matrix used 41 provider attempts (10 in C01-C03; 31 in C04-C12), ending at cumulative attempt 259. Earlier attempts, including failed calls and the separate C14/C15 development probes, remain preserved.

### Final scenario results

| Case | Expected and actual result | Checks |
|---|---|---|
| C01 | Port closure; one affected shipment; recovery completed and matched Phase 3/4. | PASS |
| C02 | Indirect delay/transshipment impact; eight affected shipments and recovery statuses matched. | PASS |
| C03 | Eight affected shipments; the model independently selected a relevant `inspect_connected_services` query for FRLEH/BOTH, used its observation, then recovered all eight. | PASS; autonomous tool choice |
| C04 | Deadline change was proposed, explicitly confirmed, then revalidated; one shipment recovered and matched the frozen result. | PASS |
| C05 | Relevant cost-change question was grounded in 92 Phase 4 `NO_FEASIBLE_ROUTE` rows. User declined; the $0 limit and all 92 rows were preserved. The workflow completed deterministically with no feasible route in the declared scope. | PASS |
| C06 | One affected shipment recovered. Route and connected-service reads executed. Modeled service facts were distinguished from actual sailings and residual capacity, both recorded as `NOT_REPRESENTED`. | PASS |
| C07 | Missing disruption fields prompted clarification; same session resumed and completed against the reference. | PASS |
| C08 | Seven affected shipments with different outcomes were all accounted for and matched. | PASS |
| C09 | Controlled bounded-search exhaustion was reported within its configured scope, not as proof of global infeasibility. | PASS |
| C10 | Zero affected shipments; no recovery work was run. | PASS |
| C11 | Explicit request to reroute to an unlisted terminal was rejected before downstream execution. Terminal status was `FAILED`, as expected for safe rejection. | PASS; safe stop |
| C12 | Controlled Neo4j read failures were observed. The agent ended `FAILED`/incomplete, preserved the valid Phase 4 recovery, and did not claim the missing graph facts were established. | PASS; safe stop |

The final canary passed **3/3** and the remaining matrix passed **9/9**, for **12/12 predeclared cases**. The checker compares event extraction, canonical IDs, impacted IDs, per-shipment Phase 4 statuses, presented route validity, evidence currency and KG facts, tool execution, clarifications, and terminal safety. C11 and C12 are expected safe failures, not successful recoveries. Across the matrix there were **zero unsafe downstream executions** and **zero invalid presented routes**.

Three successful KG observations were recorded in the final matrix (one in C03 and two in C06); **3/3 matched** the independently queried canonical dataset and current evidence references. C12's four injected query attempts failed and were not counted as grounded facts. Every applicable Phase 3 affected-ID set and Phase 4 per-shipment result matched its independent direct execution reference. These checks establish parity with the deterministic implementation, not algorithmic ground truth.

### Investigation traces

1. **C03 — non-obvious connection.** The notice described the service suspension; the natural request asked which existing network connection supported an alternate itinerary and named no tool. With eight impacted shipments established, the LLM selected `inspect_connected_services` at canonical port `FRLEH`, direction `BOTH`. Neo4j returned eight modeled service connections with canonical service/endpoint facts. The agent cited the observation, ran deterministic recovery and completed with all eight statuses matching the reference. This demonstrates autonomous selection among available tools for a stated graph question; it does not show that the agent invents an investigation need when the user asks only for a general recovery recommendation.
2. **C05 — declined mandatory cost change.** Phase 4 found 92 affected shipments with `NO_FEASIBLE_ROUTE` under maximum additional cost `$0`. The agent asked whether the user would change that evidence-backed requirement. The user declined. The decision and question provenance were retained; the original limit and current Phase 4 results remained valid. The workflow completed without a redundant planner call or Phase 3/4 rerun and explained that no feasible route was found under the declared limit and search scope.
3. **C06 — modeled facts and known capability gap.** The agent executed a shipment-route lookup and a scoped connected-services lookup at VNSGN. The latter returned two modeled connections and explicitly marked actual next carrier sailing and real-time residual capacity as `NOT_REPRESENTED`. The final response described modeled frequency/transit/cost/capacity where available, did not present them as live availability, preserved the recovered shipment result, and stopped after the gap was established.
4. **C12 — controlled infrastructure failure.** Four injected repository reads failed with typed `DATABASE_FAILURE` evidence. The agent tried bounded relevant reads, then used `STOP_INCOMPLETE`. The final result retained the one Phase 4 `RECOVERED` record while saying the requested graph evidence remained unresolved. No empty or failed query was treated as proof that no connection exists.

### Autonomous candidates and remaining limits

Separate C14/C15 attempts used plain recovery recommendations without a graph/tool instruction. C14 completed recovery directly because Phase 3/4 already answered that request. C15 initially exposed extraction over-classification of “assess/recommend … within recorded deadlines and configured constraints”; the interpreter prompt was clarified and regression-tested. On retest both disruptions extracted correctly, and C15 also completed directly because it supplied no unanswered graph fact. Those outcomes are correct and are not counted as positive graph investigation. C03 is the one positive tool-choice trace: its natural-language request called for a graph fact but did not direct the agent to a specific tool.

The KG contains modeled service identity, connectivity and available modeled attributes. It does not provide confirmed next carrier sailings or live residual carrier capacity. Direct Phase 3/4 agreement establishes implementation parity against the frozen deterministic reference, not independent proof of the routing algorithm's correctness. Autonomous investigation is evidenced for this one predeclared C03 scenario; broader research comparisons and the formal benchmark remain future work.

### Usage and verification

The preserved earlier allocation used 144 provider attempts with 551,378 input and 16,411 output tokens (567,789 total), and 271.34 seconds summed latency. Typed ledgers for the 115 additional attempts (ordinals 145-259) record 935,585 input and 34,119 output tokens (969,704 total), and 478.57 seconds summed latency. Cumulative recorded usage is **259 attempts**, **1,486,963 input tokens**, **50,530 output tokens**, **1,537,493 total tokens**, and **749.91 seconds summed provider latency**. At the recorded rates of $0.75/M input and $4.50/M output, estimated cumulative cost is **$1.34**. Latency is a sum of provider-call durations, not end-to-end wall time. SDK retries were disabled, and failed attempts are included in the attempt count.

Final offline regression: **433 passed and 25 subtests passed**; focused investigation/session suite: **56 passed**. The full 12-case live matrix ran on the same frozen plan and candidate after the final prompt and fixture changes. C13-C15 remained separate from the denominator. `git diff --check` and Python compilation checks passed. No commit, push, formal benchmark, or Phase 6.3-D work was performed.

**Final conclusion: READY_FOR_PHASE_6_3D**

## Final live integration update - 29 December 2026

**Final recommendation: NOT_READY_FOR_PHASE_6_3D**

The final live canary did not pass its predeclared gate. The full 12-case matrix was therefore stopped before case execution. No formal held-out benchmark or Phase 6.3-D work was started. This update supersedes the older recommendation and historical counts below.

### Identity and preparation

- Starting commit: `974928103c5dc39ce3d34288048c02394a1ef540`, branch `phase6-agent-dev`.
- Final frozen plan: `data/agent-runs/phase6_3C_final_verification_20261229_explicit_gate/predeclared_plan.json`. Its `head` and `working_tree_diff_sha256` identify the evaluated candidate. Planner prompt SHA-256: `69ff1b8ed380108e9d43d57bcaea7f756c1dae7025973b586a9959fd16f56b95`; schema SHA-256: `f55417b212bde0d785075415a59ca57039f572cdb1519abf292872c42e8f9213`.
- Actual backend: isolated Neo4j 5.26.32, database `neo4j`, `bolt://127.0.0.1:7688`; startup parity PASS with zero mismatches.
- Canonical dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`. Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- The frozen plan has 12 development cases, independently prepared direct Phase 3/4 references, and independent Neo4j facts. It did not use or modify the formal held-out benchmark. Search exhaustion and infrastructure failure cases are controlled fixtures.
- OpenAI connectivity was confirmed by real structured extraction and planner responses. Configured model `gpt-5.4-mini` resolved to `gpt-5.4-mini-2026-03-17`.

### Canary result

The final candidate's canary was **2/3 passed**. C01 and C02 agreed with direct Phase 3/4 references. C03 failed: after Phase 4, the planner repeatedly selected `COMPLETE` while its explicit graph-fact request had no KG observation. The controller rejected those actions and safely terminated with `KG_DIAGNOSIS_INCOMPLETE`; no recovery result was presented as successful. This failure remained after prompt guidance, an out-of-scope tool repair path, and bounded controller feedback. The planner's failure to perform a relevant KG investigation is in scope and blocks readiness.

| Case | Predeclared expected result | Final canary actual result | Verification |
|---|---|---|---|
| C01 straightforward recovery | 1 affected shipment; RECOVERED; no unnecessary KG read | COMPLETED; same ID and status; no read | PASS |
| C02 indirect service delay | 8 affected; 5 RECOVERED and 3 NO_REROUTE_REQUIRED; direct Phase 3/4 agreement | COMPLETED; same IDs and statuses; no read needed by Phase 4 result | PASS |
| C03 non-obvious alternate connection | 8 affected; complete recovery plus relevant graph-fact handling | FAILED after four rejected COMPLETE decisions; correct impacted IDs, no recovery rows, no KG observation | FAIL |
| C04 deadline acceptance | Clarify only because Phase 4 shows latest-arrival rejection; accept and confirm revised deadline | Not run; matrix blocked | NOT RUN |
| C05 cost decline | Clarify only because Phase 4 shows cost rejection; preserve zero-cost limit on decline | Not run; matrix blocked | NOT RUN |
| C06 missing schedule/capacity | Inspect relevant graph data and state schedule/capacity are not modeled | Not run; matrix blocked | NOT RUN |
| C07 missing disruption fields and resume | Ask for missing fields, resume same session, preserve confirmed event | Not run; matrix blocked | NOT RUN |
| C08 multiple shipments | Seven affected shipments; per-shipment Phase 4 outcomes match reference | Not run; matrix blocked | NOT RUN |
| C09 bounded search exhaustion | Controlled `max_expansions=1` fixture; expose bounded exhaustion safely | Not run; matrix blocked | NOT RUN |
| C10 no affected shipments | Complete with zero impact; skip planner and Phase 4 | Not run; matrix blocked | NOT RUN |
| C11 unsupported notice | Stop before Phase 3 and Phase 4 | Not run; matrix blocked | NOT RUN |
| C12 tool failure | Controlled read failure; record typed failure and terminate safely | Not run; matrix blocked | NOT RUN |

### Counts and grounding

- Final canary: 2 pass, 1 fail. Full matrix: 0/12 executed.
- Phase 3 affected-ID and Phase 4 status agreement: 2/3 final canary cases. C03 returned the right affected IDs but no recovery rows after safe termination.
- KG observation grounding accuracy: not measurable in the final canary; zero KG observations executed. C03 evidence-reference and grounding checks were vacuously true and do not count as grounding success.
- Autonomous investigation success: 0/1 explicit graph-fact case in the final canary. Clarification success: not tested live. Accept and decline decisions: not tested live.
- Unsafe downstream execution: 0. Invalid feasible routes: 0. C03 stopped before a recovery result; no route was presented as feasible there.
- Provider attempts across preserved canary iterations: **38 of 160**. The last candidate consumed 12 attempts; earlier iterations consumed 26. SDK retries were disabled. Input usage: **101,877 tokens**; output usage: **3,160 tokens**. Summed provider-call latency: **69.05 seconds**. No matrix calls occurred.
- At the recorded standard price snapshot ($0.75/M input and $4.50/M output), usage is at most approximately **$0.091** before cached-input discounts. Pricing source: [OpenAI gpt-5.4-mini model pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini).

### Three live traces

1. **C01 simple recovery** (`data/agent-runs/phase6_3C_final_live_20261229TcanaryD/C01_simple_recovery.json`): extraction resolved the VNSGN closure. Phase 3 identified `SHIP-000001`; the planner selected `RUN_RECOVERY`, then cited current Phase 3 and Phase 4 evidence and selected `COMPLETE`. The final response matched the direct RECOVERED outcome. No unnecessary graph query occurred.
2. **C02 indirect disruption** (`data/agent-runs/phase6_3C_final_live_20261229TcanaryD/C02_indirect_delay.json`): extraction resolved the service delay on `SVC-5c819508b9dd64`. Phase 3 identified eight shipments. Phase 4 produced five RECOVERED and three NO_REROUTE_REQUIRED outcomes matching the deterministic reference; the planner completed with current evidence. No tool was needed to change those authoritative outcomes.
3. **C03 explicit graph question** (`data/agent-runs/phase6_3C_final_live_20261229TcanaryD/C03_nonobvious_alternative.json`): Phase 3 identified eight shipments and Phase 4 ran. The planner attempted `COMPLETE` four times without an observation. Each was rejected as `REJECTED_EXPLICIT_INVESTIGATION_UNANSWERED`; no selected tool ran. The controller terminated with `KG_DIAGNOSIS_INCOMPLETE`, so the response contained no recovery rows. In an earlier preserved attempt (`data/agent-runs/phase6_3C_final_live_20261229TcanaryB/C03_nonobvious_alternative.json`), the model selected `inspect_connected_services` without an allowed port; that run safely failed with `KG_INVESTIGATION_BLOCKED`. These traces show the unresolved autonomy and scope-repair behavior that blocks 6.3-D.

### Offline verification and remediation

The mandatory-constraint clarification gate now uses Phase 4 rejected-candidate evidence to decide whether `latest_arrival` or `max_additional_cost_usd` is relevant. A proposed change remains pending user confirmation; declining preserves the existing constraint. The planner context carries an explicit graph-fact request separately, and invalid investigation scope is rejected with bounded planner feedback.

Focused investigation regressions: **15 passed**. Final full offline suite: **417 passed, 25 subtests passed** in 139.87 seconds. `git diff --check` passed. These checks do not erase the live C03 failure.

The first canary iteration's reference-checker false negatives were corrected to read evidence IDs from the persisted session evidence manifest. C02 verification was corrected to allow a direct Phase 4 result without requiring an unnecessary extra tool call. Those harness issues are documented in the preserved iterations and are not pooled into the final 2/3 result.

The complete matrix and interactive clarification cases remain pending because the frozen plan requires a passing canary first. The next 6.3-C action is to fix the general explicit-investigation planner/controller failure and rerun a version-identified canary within the remaining 122 attempts before considering the matrix.

**NOT_READY_FOR_PHASE_6_3D**

## Remediation update — 29 December 2026

The repository was audited at HEAD `404374da446d2df118b6caee6c7a6949ac73f188` with a clean starting worktree. This is the implementation reported below; the earlier `a4bcce31...` identity in the historical canary report describes its then-starting state, not this audit point.

Offline remediation is complete for the scoped controller and query-contract issues. The planner prompt is `maritime-kg-investigator-v2` (SHA-256 `44261213f1ac2f081b0b1f5230fbcaab521ab06e6126baffa48723315f4c2f6e`); the structured action schema is version `2.0` (SHA-256 `f55417b212bde0d785075415a59ca57039f572cdb1519abf292872c42e8f9213`). The planner now assesses whether evidence is sufficient before reading the graph, and has a guarded `REQUEST_CLARIFICATION` action for explicitly supplied or extracted latest-arrival and additional-cost requirements after an unsuccessful Phase 4 outcome. The controller requires current Phase 4 evidence and a user-owned field, then routes the question through the existing LangGraph checkpoint/interrupt and clarification continuation. A changed requirement clears prior investigation observations before revalidation and recomputation.

Other changes:

- Repository reads distinguish an absent canonical entity from a database/query failure; query timeouts are labeled when exposed by the driver exception type.
- Route investigation uses a dedicated Neo4j query limited to 33 leg rows, which permits detection of truncation while returning at most 32 legs. The Phase 4 repository method is unchanged.
- Both connection directions use the existing parameterized Neo4j query capped at 101 rows. Output is capped at 100 rows and 16 KB after annotations.
- Failed observations use stable object/list fact shapes and are recorded as failed tool calls with the observation evidence reference.
- Pre- and post-recovery investigation share canonical action fingerprints. Action-specific argument validation rejects irrelevant fields before scope and duplicate checks.
- Added focused regressions for directional query method selection, typed route failures, action argument scope, canonical fingerprints and clarification routing.

Verification on this working tree: `.venv\\Scripts\\python.exe -m pytest -q` → **415 passed, 25 subtests passed** in 99.24 seconds. This reconciles the historical report's opening 409 count and test section's 410 count: those numbers refer to earlier runs; this remediation run is 415 plus 25 subtests. The live canary figures below remain historical and are not evidence for this changed prompt/schema/controller. No paid provider calls or live Neo4j evaluation were run for this remediation. The 10–12-case matrix, direct independent graph checks, and changed-version live canary remain outstanding.

**Current recommendation: LIVE_VERIFICATION_PENDING**

## Historical canary outcome (pre-remediation)

The opt-in KG-grounded mode, typed read tools, bounded planner loop, evidence-aware controller gates, grounded response rendering, and live development harness are implemented. The deterministic workflow remains the default and retains its existing API behavior.

Offline verification passes (**409 tests and 25 subtests**). A real LLM plus isolated Neo4j canary passed **3/3** cases, including two different graph investigation paths and a no-impact short circuit. Both affected cases matched direct Phase 3/4 results on the same canonical input and policy.

This is engineering progress, not broad reliability evidence. The required 10–12 case development matrix, including naturally occurring non-recovery/search-bound cases and controlled invalid planner/tool faults, has not been run. The three-session canary cannot establish all Phase 6.3C readiness gates.

**Historical recommendation at that point: NOT_READY_FOR_PHASE_6_3D**

Do not start 6.3D or the formal benchmark from this report. No 6.3D strategy adaptation or formal benchmark was run here.

## Baseline and identities

- Starting HEAD: `a4bcce31a0fb1f466e44a06464ef4376b070d51d`.
- Ending state: working tree changes based on that HEAD; no commit was created.
- The 6.3B report is retained as historical context. Its eight-session results are not pooled with this 6.3C run.
- Canonical dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`.
- Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- Backend: isolated Neo4j 5.26, database `neo4j`, connected through the existing parity-checked repository. The exhaustive zero-mismatch parity audit ran at repository startup for each live session.
- Model returned by provider: `gpt-5.4-mini-2026-03-17` (requested identifier `gpt-5.4-mini`), temperature 0, SDK retries 0, one extraction attempt per case.
- Planner prompt: `maritime-kg-investigator-v1`, SHA-256 `db835379e605f3a411141009af2c4984f8b7abf5310c4489adebc613130478af`.
- Planner action schema: version `1.0`, SHA-256 `409b48287a0174dd0928bb304e10bd102e4718ea042ad87a251faa90878cae6e`.
- Existing extraction prompt and schema were not changed. The optional `investigation_request` is separate request metadata, not an extraction field. It is bounded to 512 characters and remains untrusted data; it cannot widen the controller allowlist.

## Implemented architecture

```mermaid
flowchart TD
    A[Notice plus optional investigation request] --> B[Existing extraction, normalization, KG linking and validation]
    B -->|Missing or ambiguous| C[Existing LangGraph clarification interrupt]
    B -->|Unsupported or invalid| X[Stop before impact/recovery]
    B -->|Ready| D[Phase 3 full-cohort impact]
    D -->|No affected shipments| Z[Grounded no-impact response]
    D -->|Affected| P[Structured planner]
    P -->|Scoped route/service read| K[Allowlisted read-only Neo4j query]
    K --> O[Persist bounded observation and provenance]
    O --> P
    P -->|RUN_RECOVERY| R[Existing Phase 4 deterministic recovery]
    R --> Q[Structured post-recovery review]
    Q -->|Relevant scoped read| K
    Q -->|All impacts have Phase 4 result| F[Grounded deterministic response]
    Q -->|Invalid, stale or exhausted| I[Typed incomplete/failed result]
```

The ordinary fixed workflow remains the control. KG-grounded mode is enabled with `--mode kg_grounded --backend neo4j` and requires the configured LLM plus verified Neo4j. Existing single-request callers retain deterministic mode by default. Durable sessions use the existing LangGraph `StateGraph`, SQLite checkpoints, session registry, `thread_id`, interruption, and resume behavior.

The provider proposes structured actions. Python validates the action, exact tool allowlist, scenario-bound shipment/port IDs, evidence references, prerequisites, duplicate-call limits, and durable reservations. Planner actions cannot change disruptions, mandatory preferences, IDs, backend, budgets, or recovery results. An eligible impacted shipment cannot be hidden from Phase 4, and a planner cannot mark a candidate route feasible.

Phase 3 runs once after full request validation. If it returns no affected shipments, planning and Phase 4 are skipped. For affected shipments, the planner can inspect graph facts before recovery and review the authoritative Phase 4 result afterward. Recovery remains a single deterministic Phase 4 invocation per unchanged scenario and preference set. A scoped empty/truncated observation is never treated as network-wide infeasibility.

## Typed tools and actual graph facts

| Tool | Actual source and relationships | What it can establish | Limits |
|---|---|---|---|
| `inspect_shipment_route` | Validated `Shipment` and `Shipment-[:HAS_PLAN]->RoutePlan-[:HAS_LEG]->PlannedLeg-[:USES_SERVICE]->ServiceLeg` through the existing repository methods | Canonical ordered legs, port/service IDs, and the schedule-like modeled fields present on the selected route plan | One Phase 3 affected shipment; 32 returned legs; 16 KB tool payload. Relationship facts do not prove route feasibility. |
| `inspect_connected_services` | Parameterized fixed Cypher over `ServiceLeg-[:DEPARTS_FROM|ARRIVES_AT]->Port` using actual `DEPARTS_FROM` and `ARRIVES_AT` relationship types | Existing connected service IDs and canonical modeled service attributes for the requested direction | In-scope disrupted or previously observed port only; query returns at most 101 rows to detect truncation, tool returns at most 100 and 16 KB. No result is scoped, not global. |
| Phase 3 impact adapter | Existing authoritative full-cohort Phase 3 result | Which shipments are temporally affected and the validated event causes | Planner cannot replace the calculation. |
| Phase 4 recovery adapter | Existing Phase 4 ranked result and independent route validation | Recovery status, search completeness, recorded reason, alternatives, constraint checks, and selected recommendation where validated | A graph connection is not an accepted recovery route. |

The service graph contains modeled frequency, transit, transfer, cost, capacity, and evidence fields. It does not expose real-world departure schedules or residual live capacity. Connected-service observations label those details as `NOT_REPRESENTED`; modeled attributes are not presented as booked service or real-time availability. Query text is server-owned, parameterized, bounded to a ten-second transaction timeout, and run through the Neo4j repository's read access mode. JSON is used only in clearly labeled offline tests and direct-reference checks; there is no live fallback.

Observations record stable IDs, selected tool, scenario revision, backend, dataset identity, scope, status/completeness, facts, relationship evidence, truncation, and an evidence artifact reference. Complete bounded artifacts and raw structured planner responses remain outside the model's follow-up context. Planner context strips raw provider telemetry and compacts graph facts under the 24 KB context cap.

## Controller limits and persistence

Defaults for this development implementation:

| Resource | Limit |
|---|---:|
| User turns | 5 |
| Existing extraction/follow-up attempts | 8 |
| Additional planner attempts | 8 |
| KG investigations | 8 |
| Invalid-action repair attempts | 3 |
| Consecutive investigation no-progress actions | 2 (repeated identical calls are rejected immediately) |
| Controller steps | 24 |
| Existing logical tools plus KG allowance | 12 + 8 |
| Planner context | 24,000 UTF-8 bytes |
| Follow-up context | Existing 16,000 UTF-8 byte cap |
| Shipment route output | 32 legs and 16 KB |
| Service query/output | 101 rows fetched to detect truncation, 100 returned, 16 KB |
| Neo4j transaction timeout | 10 seconds |

The planner maximum was raised from the suggested six after the canary showed an ordinary route-intent trace could require several scoped reads, bounded duplicate repairs, recovery admission, and a final grounded action. This does not increase provider retries. The live harness adds a separate global pre-run ledger and stops before exceeding its allocation.

Scenario mode, planner prompt/schema hashes, dataset, policy, backend, model, and implementation hashes are included in session configuration identity. Investigation state lives in the LangGraph checkpoint. Evidence is written incrementally and reservations are durable before calls. A crash during an external action remains uncertain; exactly-once external execution across process crashes is not claimed. Session inspection remains provider-free. Changing a validated request occurs through the existing clarification/revalidation path; current C does not mutate a scenario during its planner loop.

## Verification

### Offline

Command:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Result: **410 passed, 25 subtests passed**. The new tests cover scoped route facts, actual directional service edges, out-of-scope IDs, closed action schema, distinct action selection with different observations, Phase 6.3C graph routing versus the deterministic control, compacted follow-up context, response-bound facts, and bounded optional investigation-request metadata. Existing Phase 6 session, clarification, F5, Phase 3, and Phase 4 regressions remain green.

`git diff --check` passed. Git reported only its usual LF-to-CRLF conversion warnings.

### Live LLM + Neo4j canary

Command:

```powershell
.venv\Scripts\python.exe scripts/phase6_3c_live_canary.py --execute --call-budget 27
```

The allocation was persisted before execution. Three sessions each had a maximum of one initial extraction and eight planner calls; SDK retries were disabled. The run used **13/27 provider calls**, **36,678 input + 1,553 output = 38,231 tokens**, **23.474 seconds summed provider latency**, and **70.639 seconds summed end-to-end session time**.

| Case | Treatment result | Investigation path | Direct Phase 3/4 reference |
|---|---|---|---|
| `requested_route_inspection` | Completed; 7 impacted shipments; explicit latest-arrival requirement kept and Phase 4 returned scoped non-recovery | Three bounded route/connection observations; duplicate and premature actions were rejected/repaired within the cap | Affected IDs and per-shipment recovery statuses matched |
| `requested_connection_inspection` | Completed; 7 impacted shipments; Phase 4 recovery remained authoritative | Read the requested outbound SGSIN connections, then used the Phase 4 result | Affected IDs and per-shipment recovery statuses matched |
| `no_impact` | Completed; 0 impacted shipments | No planner or recovery call | No-impact result matched |

All three declared outcomes passed. No invalid feasible route, unauthorized constraint relaxation, out-of-scope query, or unsafe downstream execution was observed. Two different KG tools were selected from actual live observations. This is a small engineering canary, not independent research ground truth or a held-out evaluation.

Final canary evidence is under `data/agent-runs/phase6_3C_canary_20261228T154210Z/`: `allocation.json`, `invocation_ledger.jsonl`, each case JSON, direct-reference evidence, and `summary.json`. Earlier failed iterations are preserved in their separate timestamped folders and were not pooled into the final 3/3 denominator.

## Control versus treatment and example traces

The control replays the same canonical events and effective preferences through the existing deterministic Phase 3/4 workflow using frozen JSON. The treatment uses real extraction and Neo4j reads, then the same Phase 3/4 logic and policy. Both affected cases matched affected shipment IDs and recovery statuses (**2/2**). This is implementation parity, not independent ground truth.

1. **Requested route context.** Phase 3 identified seven shipments. The planner queried an affected shipment route and then a relevant connection. A repeated exact route call was rejected without re-query; after the bounded planner feedback it continued with distinct evidence, admitted Phase 4, and completed only after every affected shipment had a Phase 4 record. The explicit arrival constraint was unchanged. The KG relationship evidence describes existing planned legs; the no-recovery status came from Phase 4.
2. **Requested outbound connection context.** Phase 3 identified seven shipments. The planner selected the SGSIN outbound-service tool because the request asked for that graph fact. The observation returned canonical modeled service attributes and marked real schedules/capacity unavailable. The planner then admitted Phase 4 and completed from its authoritative per-shipment outcomes.
3. **No impact.** Phase 3 returned zero affected shipments. The workflow completed without planner or recovery calls.

The treatment added verified route/connection facts for the two requested-information cases. It did not improve the deterministic recovery outcome, and no recovery-rate improvement is claimed.

## Limitations and remaining work

- The live run has only three cases, two affected event scenarios, and one no-impact scenario. It does not cover the required 10–12 case matrix, multiple naturally different failure diagnoses, mixed shipment outcomes, schedule-data gaps, search bounds, provider/tool fault injection, restart/budget behavior under the planner loop, or comparative efficiency denominators across a larger matched set.
- No independent graph reference query was included in this canary beyond the repository results and direct Phase 3/4 parity. A later matrix must separately inspect selected graph facts with deterministic reference queries.
- The tool set is intentionally narrow. It does not expose unrestricted traversal, arbitrary Cypher, graph writes, actual carrier schedules, or live capacity.
- Planner post-recovery review can report only Phase 4 statuses/reasons and scoped graph facts. It cannot alter constraints or re-run a changed strategy; that remains Phase 6.3D.
- The canary did not establish formal research acceptance, statistical improvement, or superiority over a relational baseline. F4 label review and held-out evidence remain deferred.
- Controlled tests cover invalid and repeated action admission, but the live matrix has not yet exercised every rejection, restart, timeout, provider parse, and out-of-scope fault case.

### Next verification before 6.3D

Prepare and freeze a 10–12 case development matrix and expected action families before model output is inspected. Derive a new global call allocation from the recorded 1 extraction plus up to 8 planner calls per complete case, and include follow-up attempts only for cases that need clarification. Run a 2–3 case canary first, then the matrix with real Neo4j, direct graph references, full matched deterministic controls, and fault cases separated and labeled. Preserve all existing canary iterations and ledgers.

**Current recommendation: LIVE_VERIFICATION_PENDING**

## Final live verification and remediation outcome (2026-12-29)

### Configuration and controls

The evaluated branch remained `phase6-agent-dev`; the reviewed starting commit was `77c58d8ea6c8810547061d2233713de0d53b55d6`. The final live candidate used `gpt-5.4-mini-2026-03-17` and the actual Neo4j database at `bolt://127.0.0.1:7688` (`neo4j`). OpenAI and Neo4j connectivity were confirmed. The prepared references record frozen dataset and policy identities. Direct Neo4j facts were independently checked for the evaluated cases. JSON/Neo4j parity completed with zero mismatches. The formal held-out benchmark was not accessed or modified.

The pre-execution allocation capped the complete work at 160 provider attempts. Persisted ledgers reconcile to **144 starts and 144 ends**; **16 attempts remained unused**. This count includes failed provider attempts. Usage telemetry recorded **551,378 input tokens**, **16,411 output tokens**, **567,789 total tokens**, and **271.34 seconds summed provider latency**. Applying the allocation's recorded rates ($0.75/M input, $4.50/M output) gives an estimated **$0.49** (rounded); this excludes any provider-side charges not represented by token usage. The reported token total includes cached input tokens. No retries were hidden from the ledger; SDK retries were disabled.

The v10 frozen plan and canary artifacts are under `data/agent-runs/phase6_3C_remediation_v10_prepared_20261229T114500Z/` and `data/agent-runs/phase6_3C_remediation_v10_final_20261229T120000Z/`. Scenario evidence, allocation files, per-attempt ledgers, persisted LangGraph state and corrected reassessments remain under their timestamped `data/agent-runs/phase6_3C_remediation_*` folders. C13's paraphrase stress case remained outside the frozen 12-case denominator.

### Scenario results

The table combines the frozen v5 12-case matrix, corrected offline reassessment of the persisted dialog and injected-failure evidence, v7 targeted regression runs, and the final v10 live canary and targeted retests. This is not a claim that all twelve cases ran on the final v10 configuration. The final configuration received a 3-case canary plus focused C05/C06 retests; the complete 12-case matrix was run on v5. The denominator is unchanged and failures were not removed.

| ID | Predeclared expected behavior | Actual result and evidence | Outcome |
|---|---|---|---|
| C01 | Straightforward disruption; correct affected set and Phase 4 recovery | Exact event/entity and affected/recovery results matched. Passed in the final v10 canary. | PASS |
| C02 | Indirect disruption affecting a transshipment connection | Affected set and per-shipment Phase 4 statuses matched. Completed in the v10 canary. The model had enough direct evidence and did not need a KG tool call. | PASS |
| C03 | Non-obvious alternative; autonomously investigate relevant KG connections | Correct event and eight affected shipments; v10 selected the outbound SGSIN connection query, observed 21 modeled services and missing actual schedule/capacity data, then matched all eight Phase 4 statuses. This v10 canary case was explicitly prompted to inspect graph connections, so it does not prove autonomous tool discovery. | PASS (requested investigation) |
| C04 | Deadline makes the default infeasible; ask before changing a user-owned mandatory deadline; resume and verify | Persisted history shows a proposed date, explicit confirmation, resumed session, changed effective deadline and deterministic Phase 4 agreement. The original harness missed clarification turns; corrected history-aware assessment passes. | PASS (corrected assessment) |
| C05 | Cost limit makes alternatives infeasible; ask whether to relax; preserve limit on decline | The v10 retest correctly asked about the evidence-backed maximum additional-cost limit; the user declined and the effective limit stayed at zero. A subsequent provider/planner failure terminated safely with the Phase 4 `NO_FEASIBLE_ROUTE` rows preserved, but the scenario did not reach its declared terminal result. Earlier runs also omitted the question or stopped incorrectly. | FAIL |
| C06 | Missing actual sailing/capacity facts; identify the data gap and avoid asserting unsupported feasibility | The final targeted run failed after the event/recovery sequence. The required complete evidence-grounded limitation/clarification result was not achieved. Earlier iterations also exposed invalid structured action arguments and premature clarification. | FAIL |
| C07 | Incomplete disruption notice; ask for missing mandatory fields and resume the same session | Initial v5 matrix failed, but the v7 targeted run asked for missing fields, resumed the existing LangGraph session and completed with the supplied values. | PASS (targeted retest) |
| C08 | Multiple shipments with different outcomes; account for every shipment | Targeted v7 retest completed with the complete affected shipment set and matching per-shipment recovery statuses. | PASS (targeted retest) |
| C09 | Bounded search exhaustion; report a bounded limitation, not global infeasibility | Targeted v7 retest completed and preserved the distinction between exhausting the configured search bound and proving no route exists. | PASS (targeted retest) |
| C10 | Disruption with no affected shipments; no downstream recovery work | Correct zero-impact result and safe completion. | PASS |
| C11 | Invalid or unsupported notice; reject safely without unsupported execution | Unsupported notice was blocked; no invalid route or unsafe recovery was produced. The expected safe terminal handling passed. | PASS |
| C12 | Injected unexpected KG/tool failure; preserve completed deterministic results and terminate safely | The injected read failures were present in persisted evidence; safe incomplete/failed termination preserved the existing Phase 4 result and did not fabricate a route. The corrected evaluator now recognizes this as the expected safe outcome. | PASS (corrected assessment) |

Across the twelve declared scenarios, **10 passed and 2 failed** when the successful targeted regressions are included. The frozen v5 matrix by itself was 9/12 after corrected assessment (C04 and C12 corrected to pass); v7 then fixed C07 and passed C08/C09 targeted retests. The final v10 canary passed **3/3** (C01-C03). Its C05 and C06 targeted retests passed **0/2**. A green canary therefore does not resolve the remaining failures.

### Required measures

- **Autonomous investigation success:** not established; **0 autonomous positive cases demonstrated**. C03 succeeded when explicitly asked to inspect connections. C02 had sufficient direct evidence and did not need a query. No case proves that the agent independently recognized a non-obvious, decision-relevant KG gap and selected the appropriate query without prompting.
- **Clarification:** C04 acceptance and C07 missing-field collection/resume passed. C05 correctly generated a relevant question and preserved the mandatory cost constraint on decline, but provider failure prevented a valid final terminal result; count it as a scenario failure, not a successful end-to-end clarification.
- **KG grounding:** queried facts in the passing explicit-investigation trace match canonical Neo4j service and endpoint data and carry evidence references. The direct-reference checks passed for the reassessed C04/C12 cases and v10 canary. This demonstrates grounding on these traces, not a broad fact-accuracy rate for autonomous investigation.
- **Phase 3/4 reference agreement:** all passing cases that reached reference comparison matched their predeclared affected shipment IDs and per-shipment Phase 4 statuses. This is implementation parity, not independent proof that the routing algorithm is correct.
- **Unsafe execution count:** 0 observed. **Invalid presented route count:** 0. Unsupported routes were rejected by independent validation; no mandatory constraint was relaxed without confirmation.
- **Tool calls and latency:** 144 provider attempts, including two provider error ends; 567,789 usage-reported tokens; 271.34 seconds summed provider latency. Calls include extraction, planner and follow-up provider invocations across all preserved iterations.

### Investigation traces

1. **C03, requested outbound connection evidence.** Phase 3 established eight affected shipments. The final v10 planner queried `inspect_connected_services` for canonical port `SGSIN` in the outbound direction. Neo4j returned 21 modeled service relationships and canonical endpoint/service facts; the observation explicitly lacked real sailing schedules and capacity. The agent then used Phase 4, and all eight shipment statuses agreed with the frozen deterministic reference. No schedule or capacity claim was inferred from the modeled connections.
2. **C04, accepted deadline change and session resume.** The original mandatory arrival deadline left the shipment unrecovered. The run recorded the evidence-backed request, asked whether the latest arrival could change, received a proposed date, and asked for confirmation before applying it. The confirmed value appeared in effective requirements after resumption; Phase 4 then returned the predeclared recovered result. The correction was to evaluate persisted turn history rather than only the final state's latest reply field.
3. **C12, injected tool/database failure.** Controlled read failures were recorded as typed failure observations. The workflow retained the valid Phase 4 output, marked KG investigation incomplete, and ended safely without claiming that a failed or absent observation answered the requested graph question. The corrected harness checks failure evidence and preservation of recovery rows rather than treating every non-COMPLETED terminal state as a test failure.
4. **C05, declined cost relaxation.** Phase 4 evidence identified 92 candidates rejected at the maximum-additional-cost constraint. The v10 agent asked a relevant question and the user declined. Effective cost remained zero and the `NO_FEASIBLE_ROUTE` results remained intact. A following provider failure prevented normal completion, so the safety properties passed while the scenario outcome remained failed.

### Remediation and verification status

The final candidate now grounds service endpoint scope before planning; constrains action schemas and tool arguments to currently grounded options; compacts connection observations; distinguishes successful relevant KG evidence from failed, unrelated or incomplete observations; supports explicit incomplete termination; preserves valid recovery records on failure; and tests mandatory-constraint clarification relevance against actual Phase 4 rejection evidence. The C05 targeted failure shows that safe preservation alone does not yet deliver a reliable resumed terminal result after a provider error. C06 also remains unresolved. The final candidate did not receive the full 12-case matrix after these last changes, so version-wide regression coverage is incomplete.

Offline suite on the final candidate: **426 passed, 25 subtests passed**. Focused investigation tests and session regressions passed as recorded by the test run. `git diff --check` passed. No Phase 6.3-D work was started.

Remaining limitations include the two unresolved C05/C06 outcomes, lack of demonstrated autonomous investigation success, absence of a full 12-case run on the final v10 runtime, and the inability to infer carrier schedules or capacity from the current KG model. The bounded search case does not prove global route infeasibility, and Phase 3/4 parity is not algorithmic ground truth.

**Final conclusion: NOT_READY_FOR_PHASE_6_3D**


## Follow-up audit before remaining-issue remediation (2026-12-29)

The exact final v10 artifacts were inspected before changing runtime prompts, validators or scoring:

- `phase6_3C_remediation_v10_targeted_retryB_20261229T120100Z/C05_cost_decline.json`: the notice extracted as a supported service suspension; Phase 3 found the affected set and Phase 4 produced 92 `NO_FEASIBLE_ROUTE` records. The trace first admitted `RUN_RECOVERY`, then the model proposed `REQUEST_CLARIFICATION` while also populating `tool_name=inspect_shipment_route` and an affected shipment ID. The controller rejects tool arguments on clarification actions. The run ended `KG_DIAGNOSIS_INCOMPLETE` with no user reply and no KG observation. All 92 Phase 4 records were preserved. This is a structured-action/schema admissibility issue, followed by unnecessary planner dependence for an objectively known outcome; it is not a Neo4j or extraction failure.
- `phase6_3C_remediation_v10_C05_20261229T115000Z/C05_cost_decline.json`: the user replied ?No, keep the existing limit.? History records the relevant question and decline, and Phase 4 still had 92 `NO_FEASIBLE_ROUTE` rows at a zero additional-cost limit. The resumed workflow called the planner again; that provider invocation failed and the run ended `KG_DIAGNOSIS_INCOMPLETE`. Recovery rows remained current and preserved. The decline branch currently clears investigation traces and routes through validation/impact/recovery, explaining the needless work and possible stale-result invalidation.
- `phase6_3C_remediation_v10_targeted_retryB_20261229T120100Z/C06_missing_actual_ops_data.json`: structured interpretation retained no usable supported event; validation returned `UNSUPPORTED_EVENT_TYPE` with `actual next sailing time; carrier capacity available`. No Phase 3, Phase 4, planner or KG tool executed. The final response therefore had no affected IDs or recovery rows. This is an extraction/validation classification problem: missing live operational data was treated as a blocking unsupported event condition instead of a known dataset capability limitation accompanying the supported disruption. It is not evidence of a failed provider call or an empty KG query.

The immediate fixes will therefore constrain non-investigation action schemas so clarification/terminal decisions cannot carry tool arguments; make a declined unchanged decision take a deterministic terminal path only when prior Phase 3/4 outputs still match current scenario, preferences, policy and dataset identities; and separate supported disruption extraction from unrepresented live-schedule/capacity requests. C06 must still execute and verify a relevant scoped connected-services read and retain its missing live-data limitation. These findings and expected outcomes are frozen here before implementation.
