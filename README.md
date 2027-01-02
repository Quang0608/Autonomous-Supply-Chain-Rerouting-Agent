# Maritime Reroute Agent

A research system for maritime disruption response in an autonomous supply-chain rerouting agent. It combines language interpretation and bounded reasoning with graph-grounded facts and deterministic impact/recovery tools. Modeled network assumptions are not claims about live commercial service availability.

## Development entry point

Start with [`AGENTS.md`](AGENTS.md) for persistent repository rules, [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for system boundaries, [`docs/FEATURE_MAP.md`](docs/FEATURE_MAP.md) for implementation and test locations, and [`docs/DEVELOPMENT_WORKFLOW.md`](docs/DEVELOPMENT_WORKFLOW.md) for environment and verification commands. Reusable task instructions are in `.agents/skills/`; invoke the relevant skill by name when the client supports it, or read its `SKILL.md` directly. The latest Phase 6.3D report records `NOT_READY_FOR_PHASE_6_3E`; earlier README sections below include historical phase context and should not be treated as a current readiness summary.

Use Python 3.12 and the local environment as documented in the development workflow. Run `python scripts/verify.py --quick` for representative offline regressions or `python scripts/verify.py --full` for the full offline suite. Live preflight is read-only and does not make model calls: `python scripts/verify.py --preflight-live`.

## Phase 2 result

The seed-42 Phase 2 build generated a combined benchmark with **1,500 synthetic shipments, 1,500 initial route plans, 33 operational ports, 122 modeled directed services, and 2,936 planned legs**. The expansion adds 500 shipments linked to 100 additional distinct AlMahri supplier-customer edges. The frozen 1,000-shipment base is preserved by the build procedure.

The generated records are intentionally not included in this repository. The repository contains the generation and validation code, schemas, provenance documentation, and sample CSV schemas. This keeps source data with unresolved redistribution terms and reproducible build outputs out of Git. The detailed counts, checks, and archived seed-42 hashes are in [`docs/phase2_1500_shipments_report.md`](docs/phase2_1500_shipments_report.md); a current stage summary is in [`docs/current_stage_summary_phase2.md`](docs/current_stage_summary_phase2.md).

These are synthetic logistics records, not observed shipments. AlMahri supplier edges are inherited source relationships; country gateways and service availability are modeled assumptions. AIS references indicate historical movements, not commercial liner schedules. See [data provenance](docs/data_provenance.md), [maritime sources](docs/maritime_data_sources.md), and [service assumptions](docs/maritime_service_model.md).

## Repository contents

- `src/maritime/`: source graph access, network logic, data models, and validators.
- `scripts/`: port/AIS ingestion, demand audits, service-network generation, shipment builds, validation, and optional Neo4j import.
- `tests/`: unit and pipeline tests.
- `config/`: modeled network parameters.
- `docs/`: data model, provenance, method, phase reports, and current stage summary.
- `data/reference/*.sample.csv`: schema examples only. Full reference catalogs, local inputs, intermediate data, and generated builds are excluded from Git.

## Inputs and prerequisites

Use Python 3.10 or later. The strict dataset pipeline uses NetworkX and SeaRoute:

```powershell
python -m pip install networkx searoute==1.6.0
```

The AlMahri input CSV is not bundled. Place an authorized copy at `../almahri-upstream/dataset/supplychainKG_clean.csv`, or pass the upstream directory with `--upstream` to scripts that support it. Do not redistribute that file unless its license permits it.

The UN/LOCODE port catalog is downloaded by the ingestion script from the official UNECE 2025-1 archive. The AIS source is optional for a modeled-only network, but the historical Phase 2 build used AIS movement references when constructing part of its modeled service network. The Zenodo source record did not declare a license; confirm rights before downloading or using it. Neither AIS nor SeaRoute establishes commercial service availability. Input and output licensing details are in `docs/data_provenance.md` and `docs/maritime_data_sources.md`.

## Rebuild the seed-42 Phase 2 dataset

Run from the repository root. The commands write local inputs and outputs under `data/`, which are ignored by Git.

```powershell
# Build the UN/LOCODE reference catalog for the seed-42 supplier sample.
python scripts/ingest_unlocode_ports.py --seed 42 --shipments 500

# Audit and assign country-level gateway assumptions to the same sample.
python scripts/audit_maritime_demand.py --pairs 500 --seed 42

# Optional: ingest historical AIS movements. Check the source license before use.
python scripts/ingest_ais_port_calls.py --download

# Build explicitly modeled services; SeaRoute supplies distances only.
python scripts/build_service_network.py --allow-modeled-services --seed 42

# Generate and validate the frozen 1,000-shipment base.
python scripts/build_logistics_dataset.py --mode strict --allow-modeled-services --shipments 1000 --seed 42 --out-dir data/builds/research_1000
python scripts/validate_logistics_dataset.py --directory data/builds/research_1000 --strict

# Refresh the reference catalog with US gateways for the expansion.
python scripts/ingest_unlocode_ports.py --seed 42 --shipments 500 --include-country USA

# Add 500 shipments on 100 new direct supplier edges, preserving the base.
python scripts/expand_maritime_dataset.py --base-build data/builds/research_1000 --additional-pairs 100 --additional-shipments 500 --max-operational-ports 50 --seed 42 --output data/builds/research_1500
python scripts/validate_logistics_dataset.py --directory data/builds/research_1500 --strict
```

The expansion requires 50 US-bucket and 50 China-bucket edges from the original directed supplier relationships and fails if the required quotas or route constraints cannot be met. Gateway locations are country-level assumptions, not verified company facilities. The 50-port argument is a maximum operational-port count.

Expected seed-42 combined counts: 1,500 shipments, 1,500 plans, 2,936 planned legs, 33 operational ports, 122 directed services, and 600 distinct supplier edges (500 base plus 100 new). Validation should report `passed`.

The report records canonical hashes for the archived seed-42 result. Regenerated hashes can differ when the source archive, source CSV, retrieval metadata, dependencies, or platform differ. Compare exact hashes only when the same input snapshots and generator environment are used; counts and validation are the primary cross-environment checks.

## Optional Neo4j import

The canonical importer uses stable IDs and `MERGE`; it does not clear the database. Use an isolated development database and review its connection settings before import. After installing the Neo4j Python driver and setting credentials, run:

```powershell
python -m pip install neo4j
$env:NEO4J_PASSWORD = "your-local-development-password"
docker compose up -d
python scripts/import_neo4j.py --canonical --data-dir data/builds/research_1500
```

The Compose service exposes the local Neo4j browser on port 7474 and Bolt on 7687. Do not use the example Compose default password for a shared or production database. Importer behavior and example Cypher queries are documented in [`docs/phase2_1500_shipments_report.md`](docs/phase2_1500_shipments_report.md).

For an isolated, exact frozen `research_1500` benchmark graph, use [`docker-compose.benchmark.yml`](docker-compose.benchmark.yml) and the guarded benchmark importer. It uses separate ports (7475/7688), a separate named volume, and requires `NEO4J_BENCHMARK_PASSWORD`; it never targets the development database on 7687. See [Phase 5.2f-A2 Neo4j benchmark parity](docs/phase5_2f_a2_neo4j_benchmark.md) for setup, import, repeat-import, and audit commands.

## Limitations and next phase

The model does not represent confirmed physical facilities, booked liner services, actual schedules, market prices, or allocated shared capacity. The current phase creates feasible initial route plans; it does not implement time-windowed disruptions, recovery optimization, an LLM routing agent, or independent ground truth. Phase 3 should add temporal disruption detection and deterministic recovery over the canonical dataset, then compare against an independent reference solver.

## Phase 3 temporal disruption simulation

Phase 3 adds a deterministic file-backed impact analyzer and no-recovery baseline. The canonical Phase 2 build remains frozen. Because its schedules are numeric day offsets rather than calendar timestamps, Phase 3 derives UTC timestamps in a separate schedule view using `2025-01-01T00:00:00Z` as day zero; one unit is 24 hours. This is a testable calendar anchor, not a claim about real sailing dates. Port operations use operation instants; transshipment occupancy is the modeled interval between a leg arrival and the next planned departure. Service suspension and delay use departure-in-window semantics and `[start_time, end_time)` boundaries.

Run from PowerShell at the repository root:

```powershell
python scripts/phase3_simulation.py validate-scenario --dataset data/builds/research_1500 --scenario examples/phase3/port_closure_affected.json
python scripts/phase3_simulation.py analyze-impact --dataset data/builds/research_1500 --scenario examples/phase3/service_delay.json --output data/simulations/phase3/service_delay
python scripts/phase3_simulation.py simulate-no-recovery --dataset data/builds/research_1500 --scenario examples/phase3/overlapping_disruptions.json
python -m unittest discover -s tests -v
```

The analyzer writes scenario provenance, event and shipment impacts, no-recovery outcomes, and a summary under the output folder. Scenarios target canonical port/service IDs. Six engineering examples use IDs in the seed-42 build; they are code fixtures, not independent research ground truth. The no-recovery simulator preserves the initial itinerary: it does not allocate alternatives or rewrite shipment/plan records. A delay that makes a downstream transfer infeasible is reported as `UNRESOLVED_CONNECTION`; closures and suspensions are conservatively `BLOCKED` because waiting/rebooking is not represented as a reliable executable sailing. See [`docs/phase3_temporal_disruption_report.md`](docs/phase3_temporal_disruption_report.md) for detailed semantics and limitations.

## Phase 6 interactive clarification

Session mode stores graph state in native LangGraph SQLite checkpoints. Start with `--session-action start`; inspect with `--session-action inspect --session-id <id>`. Continue the same thread with a natural reply (`--reply`) or replace the whole request (`--resume-request`). Supply `--followup-fixture` for offline scripted interpretation. Inspection and uncertain-session marking do not initialize an LLM provider. See [`docs/phase6_3B_interactive_clarification_report.md`](docs/phase6_3B_interactive_clarification_report.md) for the workflow, budgets, tests, and live verification status.

```powershell
python scripts/phase6_agent.py --interpreter mock --fixture tests/fixtures/phase6/clarification.json --session-action start --output data/agent-runs
python scripts/phase6_agent.py --interpreter mock --fixture tests/fixtures/phase6/clarification.json --session-action inspect --session-id <session-id> --output data/agent-runs
python scripts/phase6_agent.py --interpreter mock --fixture tests/fixtures/phase6/clarification.json --session-action resume --session-id <session-id> --reply "Singapore, 2027-01-05 00:00 UTC, arrivals only" --followup-fixture <followup.json> --output data/agent-runs
python scripts/phase6_3b_live_integration.py --execute --call-budget 20
```

The live integration command uses the configured OpenAI model for both initial extraction and follow-up interpretation and requires `.env.benchmark` plus the audited local Neo4j benchmark service. It records a total allocation of up to 20 provider calls before running eight development sessions, then writes the allocation, evidence, and summary beneath `data/agent-runs/`. Run only after that call allocation is approved.

### Phase 6.3C KG-grounded mode

The legacy fixed workflow remains the default. Opt into the bounded KG investigation planner with `--mode kg_grounded --backend neo4j`; the mode requires the configured structured LLM and verified isolated Neo4j repository. An optional `--investigation-request` names the relevant graph facts the user wants inspected. It is treated as data and cannot widen the controller's allowlist. Planner reads are scoped to Phase 3 affected shipments or disrupted/discovered ports. Phase 3 and Phase 4 remain authoritative. JSON/mock repositories are for offline tool tests only and cannot be used to claim live KG verification.

```powershell
python scripts/phase6_agent.py --interpreter llm --notice "..." --backend neo4j --mode kg_grounded
python scripts/phase6_agent.py --interpreter llm --notice "..." --investigation-request "Inspect affected shipment route legs" --backend neo4j --mode kg_grounded
python scripts/phase6_agent.py --interpreter llm --notice "..." --backend neo4j --mode kg_grounded --session-action start
python scripts/phase6_agent.py --interpreter llm --notice "..." --backend neo4j --mode kg_grounded --session-action inspect --session-id <session-id>
python scripts/phase6_agent.py --interpreter llm --notice "..." --backend neo4j --mode kg_grounded --session-action resume --session-id <session-id> --reply "..."
```

Use the same mode, Neo4j configuration, model configuration, dataset, and policy on session start and resume. Provider-free inspection remains available. See [`docs/phase6_3C_kg_grounded_reasoning_report.md`](docs/phase6_3C_kg_grounded_reasoning_report.md) for limits and current verification evidence.

The v2 planner can ask a targeted follow-up about a user-supplied latest-arrival or additional-cost requirement only when Phase 4 evidence shows an unresolved recovery outcome. The request resumes through the existing checkpointed clarification flow; any accepted input change triggers normal validation and recomputation. This behavior and the bounded query/error handling have passed the offline suite. The updated v2 prompt has not yet had a live LLM/Neo4j evaluation.

Run the current three-session live development canary with a pre-recorded maximum of 27 calls:

```powershell
python scripts/phase6_3c_live_canary.py --execute --call-budget 27
```

It uses the configured LLM and the isolated, parity-checked Neo4j service, persists each iteration separately, and does not touch formal held-out data.

## Phase 4 deterministic recovery

Phase 4 searches the existing directed modeled service graph from the first reachable recovery port. It uses canonical service frequency, transit time, modeled cost, cargo classes, and individual shipment capacity. Departures repeat from simulation day zero at each service's modeled frequency; these are synthetic schedules, not carrier bookings. The solver validates every selected route independently and keeps Phase 3 No Recovery results for comparison.

```powershell
python scripts/phase4_recovery.py validate-scenario --dataset data/builds/research_1500 --scenario examples/phase3/service_suspension.json
python scripts/phase4_recovery.py recover --dataset data/builds/research_1500 --scenario examples/phase3/service_suspension.json --output data/simulations/phase4/service_suspension
python scripts/phase4_recovery.py run-examples --dataset data/builds/research_1500 --examples examples/phase3 --output data/simulations/phase4/examples
```

Outputs stay under ignored `data/simulations/`. The result is shipment-level maritime recovery on a simulated graph. It does not establish real schedule availability, residual shared capacity, inland transport, or geographic chokepoint safety. See [`docs/phase4_deterministic_recovery_report.md`](docs/phase4_deterministic_recovery_report.md).

The final remediation adds pre-planner endpoint verification for disrupted services, compact allowed-target descriptions, and state-dependent structured action schemas (planner schema v3). Rejected and repeated targets remain checked by the controller. A failed supplementary KG read returns an incomplete result while preserving current-revision Phase 4 rows. The focused scripted integration checks are in `tests/test_phase6_investigation.py`.

The final 6.3C live harness is `scripts/phase6_3c_final_live_verification.py`; it enforces an eight-attempt per-case cap and records every provider attempt. `scripts/phase6_3c_prepare_references.py` independently prepares direct Phase 3/4 and Neo4j references for the 12-case development matrix and keeps C13-C15 outside its denominator. See [`docs/phase6_3C_kg_grounded_reasoning_report.md`](docs/phase6_3C_kg_grounded_reasoning_report.md) for its identities and results. Phase 6.3D is implemented and partly live-tested; its broader readiness gates remain open.

### Phase 6.3D adaptive mode

The explicit `adaptive` mode adds a bounded search effort profile to the KG planner. The controller offers `EXPAND_SEARCH` only when current Phase 4 evidence marks at least one shipment `SEARCH_LIMIT_REACHED`. `EXTENDED_BOUNDED` doubles Phase 4 expansion, candidate, and per-port label caps, up to 40,000, 4,000, and 2,000. It does not change the canonical policy file, objective, hop limit, horizon, schedules, or user constraints. It reruns the authoritative batch engine and keeps its independent route validation. `deterministic` remains the default; `kg_grounded` retains the 6.3C behavior.

```powershell
# Run offline regressions
python -m pytest -q

# Use the same checked dataset, policy, Neo4j configuration, and model on start/inspect/resume
python scripts/phase6_agent.py --interpreter llm --notice "<disruption notice>" --backend neo4j --mode adaptive --session-action start
python scripts/phase6_agent.py --interpreter mock --fixture tests/fixtures/phase6/clarification.json --backend neo4j --mode adaptive --session-action inspect --session-id <session-id>
python scripts/phase6_agent.py --interpreter llm --notice "<disruption notice>" --backend neo4j --mode adaptive --session-action resume --session-id <session-id> --reply "<reply>"
```

Use an isolated Neo4j instance and the repository's parity-checked `research_1500` graph. The preserved three-repeat AD04 plan can be replayed with:

```powershell
python scripts/phase6_3d_live_verification.py --execute --trials 3 --call-budget 27 --plan-dir data/agent-runs/phase6_3d_remediation_candidate_v2_20261230T --output data/agent-runs/phase6_3d_remediation_candidate_v2_20261230T/replay
```

Adaptive sessions can also evaluate a cost or deadline trade-off when Phase 4 shows that a user requirement excluded recovery. Include a requirement in the initial notice, such as “Keep additional modeled cost at or below $500 per shipment.” When the response offers an option, resume with its option ID, then resume with `Confirm` to authorize recomputation. Reply `No` to keep the current result.

Replay the frozen deadline approval case with the same runner:

```powershell
python scripts/phase6_3d_live_verification.py --execute --trials 3 --call-budget 27 --plan-dir data/agent-runs/phase6_3d_practical_deadline_v3 --output data/agent-runs/phase6_3d_practical_deadline_v3/replay
```

See the [Phase 6.3D report](docs/phase6_3D_adaptive_recovery_report.md) for comparison results and verification coverage.
