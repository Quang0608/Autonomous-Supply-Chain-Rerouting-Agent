# Phase 6.2-R JSON / Neo4j Agent Parity

## Result

**PASS — same-scenario semantic agent parity verified across five independent development cases.** This is deterministic mock-interpreter integration evidence, not a benchmark evaluation and not a claim of general parity for every graph query or scenario.

The test used the actual Phase 6 LangGraph agent, dependency-injected structured interpretations, the JSON repository and the already-running Neo4j backend. The same canonical dataset and policy identities were injected into both runs. The local Neo4j password was read from `.env.benchmark` without being printed or written to the trace. No LLM calls were made.

## Input

```text
Development parity case: VNSGN port departures are closed from
2025-09-23T00:00:00Z until 2025-09-25T00:00:00Z.
```

- Event: `PORT_CLOSURE`, canonical port `VNSGN`, `DEPARTURE`, interval `[2025-09-23T00:00:00Z, 2025-09-25T00:00:00Z)`.
- Preferences: `EARLIEST_ETA`, `top_k=3`.
- Dataset manifest SHA-256: `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46`.
- Recovery policy SHA-256: `93e8627763eb40e6872e437fa5c56ffd1b7e41607bbb52bc40c1e19757040ef0`.
- Both executions completed; both found affected membership `SHIP-000001`.

## Compared semantics

The comparison excluded run/event/evidence/alternative IDs, timestamps, duration measurements, and backend-specific investigation metadata. It compared canonical event meaning, affected shipment membership, impact membership and causes, recovery decision/status/reason, objective, effective constraints, search-completeness status, ranked route signatures, ETAs, deadlines, transfer/leg counts, and modeled cost evidence.

| Semantic result | JSON | Neo4j | Match |
| --- | --- | --- | --- |
| Execution | `COMPLETED` | `COMPLETED` | Yes |
| Affected membership | `SHIP-000001` | `SHIP-000001` | Yes |
| Impact | Direct departure overlap at `VNSGN` | Same | Yes |
| Recovery status | `RECOVERED` | `RECOVERED` | Yes |
| Objective / completeness | `EARLIEST_ETA` / `EXHAUSTIVE_WITHIN_DECLARED_SCOPE` | Same | Yes |
| Ranked alternatives returned | 1 | 1 | Yes |
| Itinerary | `VNSGN → SGSIN → NLRTM → DKAAR` | Same | Yes |
| ETA | `2025-10-31T08:45:44.64Z` | Same | Yes |
| Modeled revised cost / additional cost | USD 4555.77 / USD 0.00 | Same | Yes |
| Semantic comparison differences | 0 | 0 | Yes |

## Evidence references

Artifacts are retained under ignored `data/agent-runs/phase6_2r_parity/`.

| Backend | Run ID | Phase 3 output SHA-256 | Phase 4 output SHA-256 |
| --- | --- | --- | --- |
| JSON | `66a612bf-f94d-47f4-a153-b5d665749846` | `c40988d3380f7645cba01a510c92b389643325476c227de87c8c04b7e07934b9` | `c83d9927b851874142d2d4e9d2f28d51fd7eabf61cc5ab86c3fb77fb555ffe0c` |
| Neo4j | `fdf1ed51-6d23-4975-a03d-72d424680427` | `2fbcc900dd151a41011f37a850e45611891d361e5ac142f7d621f093091a8335` | `82ecbefb0744ac30de93605a98b1f9045106d87c345e86a8ad951aa7c0097678` |

Different raw hashes are expected because the raw evidence includes backend-specific execution diagnostics and runtime metadata. The parity script compares normalized operational semantics and returned ranked results, not byte identity of backend traces.

## Expanded Phase 6.2-F matrix

The same script now executes five cases against both repositories. All five semantic comparisons passed with zero differences:

| Case | JSON/Neo4j result | Membership | Recovery | Preference coverage |
|---|---|---|---|---|
| VNSGN departure closure | Match | `SHIP-000001` | `RECOVERED` | EARLIEST_ETA |
| Same closure | Match | `SHIP-000001` | `RECOVERED` | MIN_COST |
| Same closure | Match | `SHIP-000001` | `RECOVERED` | MIN_LEGS |
| AEABU arrival closure | Match | Empty, verified | Phase 4 skipped | EARLIEST_ETA |
| Service delay plus later VNSGN arrival closure | Match | Empty, verified | Phase 4 skipped | MIN_COST |

The compound case verifies that both events reach Phase 3 together. Its selected windows affect no shipment, so Phase 4 correctly remains uncalled; it does not provide compound recovery parity. Delay-absorbed, operator-intervention and scoped non-recovery outcomes were not included in the expanded live Neo4j matrix. They remain covered by offline/JSON Phase 6 regression tests where applicable. The summary and per-run evidence hashes are in [phase6_2_neo4j_json_parity.json](phase6_2_neo4j_json_parity.json).

No natural-language LLM execution against Neo4j was performed: that would require an additional paid request and no request budget had been authorized. Backend parity deliberately reused the same validated mock interpretation to isolate repository behavior.

## Reproduction

From the repository root with the configured Neo4j container running and `.env.benchmark` available locally:

```powershell
.\.venv\Scripts\python.exe scripts/phase6_2r_backend_parity.py
```

The script reads only `NEO4J_BENCHMARK_PASSWORD`, never echoes it, and writes fresh run artifacts under the runtime evidence directory. The check performs read-only analysis and does not mutate canonical maritime data, benchmark references, or policy.
