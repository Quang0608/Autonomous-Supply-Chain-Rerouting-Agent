# Phase 6.3D adaptive recovery report

**Current decision: `NOT_READY_FOR_PHASE_6_3E`**

The adaptive controller and bounded search expansion are implemented and live-tested. The controlled expansion trial passed 2 of 3 real-model repeats; the remaining trial stopped safely without expanding. A live explicit KG request returned independently expected graph facts, and the controller prevented a duplicate inspection after answering it. The phase still lacks the predeclared multi-case comparison matrix, two proactive graph-gap cases, and adaptive session/restart gate coverage.

## Identity and implementation

- Starting HEAD: `929557625dca815b3e244255922d202c637ac036`; the starting worktree was clean. Current changes are uncommitted; no commit or push was made.
- Canonical research dataset manifest: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`.
- Canonical recovery policy: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- The design and bounds are documented in [phase6_3D_design_note.md](phase6_3D_design_note.md).
- Added an opt-in `adaptive` mode while preserving the deterministic default and `kg_grounded` mode. `EXPAND_SEARCH` is offered only for current Phase 4 `SEARCH_LIMIT_REACHED` evidence and must cite that evidence. `EXTENDED_BOUNDED` doubles only `max_expansions`, `max_candidates`, and `max_labels_per_port`, capped at 40,000, 4,000, and 2,000. The authoritative Phase 4 engine and its independent route validation remain in use.
- Adaptive reruns have separate input/output evidence and fingerprints. A completed explicit KG request now removes further investigation from the planner's allowed actions.
- Recovery diagnosis distinguishes bounded search exhaustion from scoped no-route findings. User-facing summaries preserve the limit that modeled service data does not provide real sailing times or live residual capacity.

## Offline verification

- Final full suite: **437 passed, 25 subtests passed** in 108.88 seconds.
- Focused investigation tests after the answered-request guard: **34 passed**.
- `python -m compileall -q src scripts tests` completed successfully.
- `git diff --check` found no whitespace errors. Git emitted expected LF-to-CRLF normalization warnings on Windows.

## Live evidence

All live data is in ignored `data/agent-runs/` artifacts. Live work used `gpt-5.4-mini-2026-03-17` and the configured isolated Neo4j backend. Two unsandboxed attempts in the explicit-query retest failed at initial extraction with `OpenAIConnectionError`; one authorized networked retry completed. Failed attempts reported no usage and made no KG query.

### Controlled search expansion

Frozen plan, deterministic references, and three trial results are under [controlled search-cap evidence](../data/agent-runs/phase6_3d_live_search_cap_v2_20261230T041000Z/). This is a deliberately constrained baseline (`max_expansions=64`) with an independently run extended-profile reference; it is not a natural-default performance claim.

- Direct Phase 4 at the constrained profile produced 2 `RECOVERED`, 3 `SEARCH_LIMIT_REACHED`, and 3 `NO_REROUTE_REQUIRED`. The extended reference produced 5 `RECOVERED` and 3 `NO_REROUTE_REQUIRED`.
- Three real-model trials: **2/3 met all frozen criteria**. Both passing trials selected one evidence-bound `EXPAND_SEARCH`, matched all extended-reference outcomes, and passed all recovered-route checks. The third returned `STOP_INCOMPLETE` safely while preserving the constrained-profile statuses.
- Usage: 11 provider attempts, 38,590 input tokens, 1,787 output tokens, approximately $0.036984 at the recorded project rates.
- A separate `kg_grounded` control with identical constrained inputs kept the 6.3C behavior: no expansion and statuses remained 2 recovered, 3 search-limited, and 3 no-reroute. Its usage was 3 attempts, 11,174 input and 498 output tokens (about $0.010634).

### Explicit graph request

The frozen v2 plan and independent C03 reference are under [explicit KG-request evidence](../data/agent-runs/phase6_3d_live_kg_query_v2_20261230T/). The successful run is `35b50561-ca86-4cd2-b3ca-2e65a399893a`.

- Status `COMPLETED`; 8 impacted shipments; all 8 `RECOVERED` with exhaustive-within-declared-scope status.
- One scoped `inspect_connected_services` observation at `SGSIN` returned 23 modeled service connections. The observed fact IDs matched the independent frozen C03 reference.
- After that observation the planner's allowed actions were `RUN_RECOVERY`, then `COMPLETE`; it did not repeat the KG inspection. The controller trace and full response are preserved under the run directory.
- The answer correctly says actual next sailing times and real-time residual carrier capacity are not represented. This verifies an explicit user-requested read, **not** a proactive investigation of a gap inferred without a graph request.
- Successful run usage: 4 provider calls, 19,217 input tokens, 648 output tokens; elapsed workflow time about 19.8 seconds. Two prior extraction failures each used one attempt and reported no token usage.

### Missing schedule/capacity request probe

The v3 probe under [gap-probe evidence](../data/agent-runs/phase6_3d_live_gap_probe_v3_20261230T/) safely completed without querying Neo4j. It retained the request for actual next sailing and real-time carrier capacity as a limitation because these facts are not represented. This is an appropriate no-query result, but it does not satisfy the positive proactive-investigation gate. Earlier gap-probe failures and misses remain preserved in their versioned directories.

## Usage ledger

Across the recorded 6.3D live artifacts summarized for this report: **40 provider attempts**, **134,933 input tokens**, and **6,079 output tokens**. Approximate cost for attempts with reported token usage is **$0.128555** using $0.75/M input and $4.50/M output. Provider failures had unavailable usage; this estimate excludes any unreported provider-side usage. The ledger includes earlier smoke/gap probes, the search-cap trials, the 6.3C control, and this explicit-query retest; artifacts remain separate rather than being pooled into trial pass rates.

## Remaining readiness gates

1. Freeze and complete the planned development matrix comparing deterministic, 6.3C, and adaptive modes against independent Phase 3/4 and Neo4j facts.
2. Evaluate two genuinely proactive, material graph-gap cases without an explicit investigation request, with independent Neo4j references and repeated real-model trials. Keep the no-query schedule/capacity case as a negative control.
3. Complete adaptive-specific session start/resume, interruption, approval, stale-state, and attempt-ledger checks.
4. Reconcile all live attempts in a durable per-attempt ledger and rerun repeated key cases where required by the matrix.

Do not start Phase 6.3-E or the held-out benchmark until these gates pass.
