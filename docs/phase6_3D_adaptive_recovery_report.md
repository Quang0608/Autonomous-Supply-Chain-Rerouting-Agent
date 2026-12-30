# Phase 6.3D remediation and verification report

**Current decision: `NOT_READY_FOR_PHASE_6_3E`**

## Practical diagnosis and what-if recovery

This increment starts from `c16a126f2dc7ebc4f4cc62d7c2f7874113238c8e`. Adaptive mode uses current Phase 4 rejection evidence to admit an evaluated cost or deadline option. The controller takes a bound from a modeled candidate rejected only by that requirement. The first version considers changes within $500 per shipment or 48 hours. It reruns the existing Phase 4 engine with only that requirement changed and offers the result if it adds verified recoveries and preserves previously recovered shipments. Each preview includes exact requirements, baseline and preview evidence, the profile and revision, and the outcomes for the affected cohort.

The existing shipment route and connected-service tools supply scoped diagnosis. The planner sees ordered paths and shared service IDs from completed route observations. A proactive read needs a stated purpose and a current Phase 4 reference. The plain recovery workflow offers those reads after initial recovery. In the deadline fixture, known Phase 4 rejection evidence already identifies the actionable constraint.

Successful previews and expansions return at LangGraph step boundaries before the next planner dispatch. Sessions write checkpoints synchronously and reserve preview attempts in the existing registry before running the solver. The cost regression uses fresh agent instances for inspection and resume. It rejects a stale option, preserves the original cost while waiting for confirmation, and reruns authoritative recovery after confirmation. The preview counter remains one. Interrupted running sessions continue to use the registry's uncertain state when the outcome cannot be established.

### Frozen direct comparisons

| Case | Current requirement | Evaluated change | Direct Phase 4 result |
| --- | --- | --- | --- |
| Deadline | July 31, 2025 at 16:21:15.84 UTC | July 31 at 17:21:15.84 UTC | 3 of 8 recovered initially, 8 of 8 with the change |
| Additional cost | $857.57 per shipment under the later deadline | $857.58 per shipment under the same deadline | 6 of 8 recovered initially, 8 of 8 with the change |

The independent route validator was rerun against the canonical shipment, plan, service, disruption and effective preference records for all eight routes in each revised reference. An independent Neo4j read found 21 ordered planned legs across the eight shipments. All eight plans contain the suspended service and five contain the same onward service. The blocked shipment sets and the helpful revision were already determined by Phase 4 rejection evidence. The graph relationships explain shared itinerary dependencies and do not establish which change makes a route feasible.

The first live deadline batch passed 0 of 3. Each selected the evaluation action but added fields reserved for clarification text, which failed structured parsing before any preview. The repair accepts the valid evaluation only after removing those display fields and revalidating the action. The field and current evidence reference still determine admission. The first batch used 9 attempts, 31,704 input tokens and 1,567 output tokens at an estimated $0.03083.

The second batch produced three previews whose timed routes exactly matched the direct reference. It passed 0 of 3 because the planner repeatedly omitted clarification text required by its action schema. The controller now renders verified options once there are no further eligible previews. The model still selects the evaluation action. The second batch used 21 attempts, 75,373 input tokens and 3,892 output tokens at an estimated $0.07404.

The interruption regression injects a process-exit exception before preview dispatch and after the completed preview reaches a checkpoint. The controller preserves the original recovery, and inspection shows zero or one preview reservation respectively. Marking the session uncertain prevents replay. This evidence covers the preview boundary. The expansion fault and concurrency matrix remains open.

The frozen plans, direct route checks, graph facts and invocation ledgers are stored with the [deadline cases](../data/agent-runs/phase6_3d_practical_deadline_v3/) and [cost case](../data/agent-runs/phase6_3d_practical_cost_v2/). The live harness uses scripted user selection and confirmation against actual model and Neo4j calls and a fresh agent instance per resume.

The final deadline candidate passed **3 of 3** trials on `gpt-5.4-mini-2026-03-17`. Each trial selected one evidence-bound preview, recovered three shipments under the original deadline, showed eight recoveries under the later deadline, and matched the independently checked timed routes in both the preview and approved recomputation. Selection left the original deadline active until confirmation. The batch used 15 attempts, 49,508 input tokens and 2,399 output tokens at an estimated $0.04793 and 36.99 seconds of summed provider latency.

For example, the preview added `SHIP-000019` at 17:21:15.84 UTC with $4.04 in additional modeled cost. The approved run independently recomputed that same itinerary. The planner selected the preview from Phase 4 evidence without requesting a supplemental KG read.

The final cost case passed **1 of 1** live trials. The model selected the cost preview, the session held $857.57 per shipment until approval, and the recomputation recovered all eight shipments at $857.58 per shipment with the same deadline. Preview and approved timed routes matched the independent reference. This case used five attempts, 16,865 input tokens and 839 output tokens at an estimated $0.01642.

The [controlled search regression](../data/agent-runs/phase6_3d_practical_search_v1/) passed **1 of 1** on the same source. The model selected the bounded extension and matched the direct extended profile with five recovered and three no-reroute outcomes. It used four attempts, 13,352 input tokens and 614 output tokens at an estimated $0.01278.

The five new ledgers record 54 provider attempts, 186,802 input tokens and 9,311 output tokens at an estimated $0.18200, including both failed deadline batches. The successful candidate used 24 of those attempts. SDK retries were disabled. Results and usage from prior phases remain in their historical ledgers.

The exact candidate passed **442 repository tests and 27 subtests**. The focused investigation and session suites passed **65 tests and 2 subtests**. Python compilation and Git whitespace checks passed.

The two positive proactive KG cases remain unproven. The current tools reveal existing paths and modeled connections, and Phase 4 already uses that same topology. In these cases a new connection read would add neither a feasible strategy nor a new decision boundary. A separate enrichment to evaluate would be independently sourced terminal-level disruption scope, with corresponding Phase 3 and route validator support.

### Earlier remediation evidence

The premature-stop defect is fixed, the controlled search-bound case passed three real-model repeats, and the exact final source candidate passed one additional live canary. Current-state/profile and outcome-gap defects have regressions. The phase remains blocked by the two genuine proactive KG cases, the complete 16-case comparison matrix, and adaptive restart/session verification. No held-out data or Phase 6.3-E work was started.

## Candidate and preserved baseline

- This remediation starts from reviewed HEAD `c4e3432fdd57c19fa7c8e9fa6b9e88357c0832e9`, with a clean worktree. Current changes are uncommitted; no commit or push was made.
- The authoritative final 6.3C report recommends `READY_FOR_PHASE_6_3D`; earlier contrary text was superseded. The remaining proactive-investigation limit from 6.3C is retained.
- Canonical dataset manifest: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`. Canonical recovery policy: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- Final source candidate hash (workflow, investigation planner and state model): `f336c7b02770b273e95f582fff8ddcc79808327c0f1d839104f66120212989b1`. Frozen plan: [final candidate v3](../data/agent-runs/phase6_3d_remediation_candidate_v3_20261230T/predeclared_plan.json).

## Remediation

### Premature stop (P0)

The preserved original AD04 R01 trace allowed `EXPAND_SEARCH` and `STOP_INCOMPLETE` after three Phase 4 `SEARCH_LIMIT_REACHED` outcomes. The model selected stop with the rationale that no expansion target had been provided. The action was cohort-wide and intentionally required no shipment target; this was a model decision error, not a resource or stale-state blocker.

Python now rejects `STOP_INCOMPLETE` while a valid untried extended profile is available, provides bounded corrective feedback that states the current evidence and cohort-wide action semantics, and records the rejected decision. Exhausting the correction budget returns `PLANNER_DECISION_FAILURE`. Once the extension is used or cannot materially increase valid limits, stopping remains available and the result retains a typed `SEARCH_LIMIT_REACHED` error where applicable. The prompt and compact planner context explain that the batch action needs no shipment argument.

### State and evidence consistency (P1)

- `NO_REROUTE_REQUIRED`, `UNCHANGED`, and exhaustively `RECOVERED` outcomes no longer count as gaps by themselves. A `SEARCH_LIMIT_REACHED` completeness result remains a gap even if another status field looks positive.
- Relevant user-constraint diagnostics are recomputed from each current Phase 4 result after an expansion.
- Planner context and KG observations use the current scenario revision and recovery profile. The state/checkpoint carries those values, and accepted preference/request revisions advance the revision.
- An extended run replaces claims tied to the prior Phase 4 evidence while retaining Phase 3 and other current claims.
- A partly saturated profile is valid if at least one approved limit can still increase. Fully saturated and invalid profiles do not expose expansion.
- Search exhaustion is reported with its own typed error. An unsupported planner termination after the bounded repair budget is reported as a decision failure.

Regression coverage was added for the captured premature-stop rationale, no-reroute outcomes, search-limit precedence, partial/full/invalid ceilings, current profile context, and typed search exhaustion.

## Offline verification

- Final full repository suite: **440 passed, 25 subtests passed** in 149.54 seconds.
- Focused investigation and session suites: **63 passed**.
- `python -m compileall -q src scripts tests` and `git diff --check` are required final checks; rerun after any subsequent source edits. Git's Windows LF-to-CRLF notices are normalization warnings, not whitespace errors.

## Live verification

All calls used `gpt-5.4-mini-2026-03-17`, the configured Neo4j backend, and zero SDK automatic retries. Every plan and run is versioned beneath ignored `data/agent-runs/`. Earlier failed traces remain untouched.

### AD04 controlled search-bound case

The baseline profile is deliberately constrained to `max_expansions=64`; this demonstrates adaptive mechanics and does not claim superiority under the normal profile. The independent direct Phase 4 reference has 2 recovered, 3 search-limited and 3 no-reroute outcomes. Direct Phase 4 with the extended profile has 5 recovered and 3 no-reroute outcomes.

- Repaired-candidate three-repeat plan and all trials: [AD04 repeat batch](../data/agent-runs/phase6_3d_remediation_candidate_v2_20261230T/). **3/3** trials selected one evidence-bound `EXPAND_SEARCH`, matched every extended-reference shipment status, and passed recovered-route checks. The successful controller candidate includes all P0 state/profile fixes. The subsequent exact-final candidate only changes typed reporting after exhaustion.
- Exact-final-source canary: [AD04 final canary](../data/agent-runs/phase6_3d_remediation_candidate_v3_20261230T/). **1/1** passed with the same frozen reference and candidate hash in the final plan.
- An additional preceding canary passed 1/1 and is retained separately at [candidate v1](../data/agent-runs/phase6_3d_remediation_candidate_v1_20261230T/).
- Across the three-repeat batch: 12 attempts, 41,053 input tokens, 1,959 output tokens, estimated cost $0.039605. Final exact-source canary: 4 attempts, 13,677 input tokens, 621 output tokens, estimated cost $0.013052.
- All 3 final repeats had direct-extended status parity and route validation. These results do not satisfy AD06/AD07 and do not establish that the planner improves routing over direct Phase 4.

### Other preserved controls

- The 6.3C-compatible `kg_grounded` controlled-profile comparison retained 6.3C behavior: no expansion and baseline outcomes (2 recovered, 3 search-limited, 3 no-reroute). This is a compatible control, not an identical original frozen-commit replay.
- The explicit user-requested graph query at SGSIN matched its independent C03 facts, returned 23 modeled service connections, and then proceeded to recovery without repeating the query. It is not proactive investigation.
- The normal schedule/capacity probe correctly made no KG query for actual next sailings or real-time residual capacity absent from the modeled data. It is a negative control, not a proactive positive case.
- The historical R01 premature stop is preserved at [original search-cap batch](../data/agent-runs/phase6_3d_live_search_cap_v2_20261230T041000Z/). The repaired trials do not overwrite or erase it.

## Proactive KG gate and architecture limitation

The required two positive plain-request cases remain unmet. The canonical Neo4j graph is parity-checked against the same modeled service data consumed by Phase 4. The available read-only tools expose affected-shipment route legs and connected modeled services, while Phase 4 already searches that directed modeled topology. The explicit C03 read proves typed, scoped retrieval and the no-query schedule probe proves unavailable-data handling, but neither proves a genuinely material graph fact discovered from an initial unresolved recovery result. No fixture-specific gap or expected action was manufactured. This gate needs a demonstrated graph fact that is both absent from current Phase 4 evidence and represented by an existing bounded tool, or a justified new data/tool contract.

## 16-case matrix status

Only AD04 and its direct extended-profile comparison have the final repeated live coverage in this report. Other prior tests/probes are not pooled as final matrix passes.

| Cases | Status |
| --- | --- |
| AD01–AD03 | Not run in the final 6.3D matrix |
| AD04 | Pass: 3/3 repaired-candidate repeats and 1/1 exact-final-source canary |
| AD05 | Not run as a final live exhausted-extension case |
| AD06–AD07 | Not run; two genuine proactive graph gaps have not been established |
| AD08–AD11 | Not run as final matrix cases |
| AD12 | Prior schedule/capacity no-query negative probe passed; not counted as a final matrix case |
| AD13–AD16 | Not run as final matrix cases; general session tests do not replace adaptive fault/restart verification |

## Reconciled live usage

Including the prior 6.3D artifacts summarized in the earlier report and this remediation's two canaries plus three-repeat batch: **60 provider attempts**, **203,318 input tokens**, **9,225 output tokens**. At the recorded project rates ($0.75/M input and $4.50/M output), estimated cost for calls with token usage is **$0.194001**. Failed calls with unavailable usage are excluded from token-based cost. Trials from different candidate versions remain separate and are not pooled into a pass rate.

## Remaining readiness gates

1. Identify and independently freeze two real, material modeled graph gaps where a permitted KG observation can change a subsequent decision; run each at least three times with normal requests and keep negative controls.
2. Prepare and execute the remaining 16-case development matrix with independent references, final-candidate identity and per-case scores. Strengthen route scoring to recompute from effective policy/constraints rather than accepting emitted validation strings alone.
3. Verify adaptive sessions across interruption before/after expansion, pending approval/revision, failed/uncertain attempts, restart/resume, budget persistence and no repeated completed work. Keep controller-forced or scripted tests distinct from autonomous live results.
4. Run final full suite and reconcile all per-attempt ledgers after those changes.

Do not start Phase 6.3-E or formal held-out testing until these gates pass.
