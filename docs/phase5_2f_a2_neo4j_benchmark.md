# Phase 5.2f-A2 — Isolated Neo4j benchmark parity

## Diagnosis

The existing local development graph was inspected read-only through Neo4j 5.26.32 Community. Its schema has eight uniqueness constraints (`Company.name`, `Country.name`, and IDs for `Port`, `ServiceLeg`, `Shipment`, `RoutePlan`, `PlannedLeg`, and `Disruption`). Matching range indexes are online; two additional lookup indexes are Neo4j-managed. The development graph was not modified.

The audit found every canonical `research_1500` ID and the expected canonical relationships, but the graph was neither a clean snapshot nor property-complete. It contained 5 extra ports, 96 extra services, 20 extra shipments, 20 extra plans, 44 extra planned legs, and a disruption. The canonical service records lacked 15 scheduling/cargo/cost/source fields; the plans lacked `estimated_arrival`, `status`, and `plan_version`; shipments lacked country and location fields.

There are two causes:

1. The audited graph appears to have been loaded by an older importer/schema revision: fields that the current `--canonical` branch explicitly sets (such as service frequency and plan metadata) are absent from its nodes.
2. The current importer is still incomplete for an exact canonical representation. It maps `source_type` although canonical services use `source_class` and `source_version`; it omits `vessel_speed_knots` and `port_handling_days`. Shipment `delivery_deadline`/`release_time`, gateway assumptions, and source edge alias are not all persisted. Route-plan lists/source-class counts and planned-leg endpoints, transfer time, and ordered-leg source JSON are not all represented. Its count checks only assert a lower bound for records in several cases. `MERGE` is idempotent for matching IDs but cannot remove stale or unrelated rows.

Property-level findings from the development graph:

| Entity | Missing or mismatched canonical fields |
|---|---|
| Port | All 6,779 canonical IDs and importer-mapped fields matched. The canonical `source` field is not mapped by the legacy importer. |
| Service | All 122 IDs/endpoints matched. Every service was missing `departure_frequency_days`, `min_transfer_hours`, `cost_per_teu_usd`, capacity/cargo fields, distance/transit/cost methods, source URL/version, and service evidence. `source_type` has no canonical source field; `source_class` is the correct property. The current importer also omits vessel speed and port handling days. |
| Shipment | IDs, endpoints, companies, source edge, cargo, priority, and day aliases were present. `supplier_country`, `customer_country`, `location_source_class`, and expansion bucket were absent (the first three on all shipments; the bucket on 500 expansion shipments). `release_time`/`delivery_deadline`, gateway assumptions, and source supplier-edge alias were not represented by the current importer. |
| RoutePlan | All 1,500 IDs/ownership and existing cost/transit values matched. The development graph lacked `estimated_arrival`, `status`, and `plan_version`, despite those being set by the current importer. The current mapper also omits canonical `service_ids`, `total_cost_usd`, and source class counts. |
| PlannedLeg | All 2,936 IDs, sequence/day/cost subset, parent-plan links, and service links matched. The legacy graph did not store port endpoints, `min_transfer_hours`, or the complete canonical leg object as properties. |

No numeric value coercion was found in the canonical source values that the old graph did store: examples such as `transit_days`, `cost_units`, and day offsets remain numeric. The source itself represents `commercial_service_claim` and `observed_movement_count` as strings (for example, `"False"` and `"0"`); the benchmark preserves those exact source types instead of coercing them. `provenance` is a nested JSON object, which Neo4j cannot store as a native property map; the old importer stored it as a string. The benchmark uses a named `provenance_json` string plus `canonical_json` so the original nested structure round-trips exactly. The audit rejects both value and Python-type mismatches.

The authorized upstream `supplychainKG_clean.csv` was found at the path referenced by the source metadata. Its SHA-256 is `e5192809c1334d46893eea44c53cd2b527c939c2fb88c0e81c9e4e8bf60c784a`, matching every frozen shipment provenance record. The benchmark importer validates every shipment's stable source edge ID, supplier/customer names, and countries against that CSV before writing any graph data.

Canonical numbers and JSON scalar types are retained. Neo4j cannot store arbitrary JSON objects as native properties, so nested source values are stored in deterministic `*_json` properties and every record also retains the exact canonical object in `canonical_json`. Query-critical scalar and list values (including service schedule, cost, capacity, cargo classes, transfer times, deadlines, and plan sequence fields) are separately stored as native Neo4j properties.

## Isolated benchmark instance

[`docker-compose.benchmark.yml`](../docker-compose.benchmark.yml) defines a separate Compose project, fixed container name, persistent named volume, and ports 7475/7688. It requires `NEO4J_BENCHMARK_PASSWORD`; there is no default password. The existing `docker-compose.yml` and its `neo4j_data` volume are not used by these commands.

```powershell
$env:NEO4J_BENCHMARK_PASSWORD = "<local secret, at least 8 characters>"
docker compose -f docker-compose.benchmark.yml up -d
docker compose -f docker-compose.benchmark.yml ps
```

The benchmark CLI refuses non-local targets and any Bolt port other than 7688. It targets database `neo4j`. Import into an empty database is allowed; a non-empty graph must first pass exhaustive parity. Repeated import uses stable `MERGE` keys and is followed by the same exact audit.

```powershell
python scripts/neo4j_benchmark.py import `
  --data-dir data/builds/research_1500 `
  --upstream ../almahri-upstream/dataset/supplychainKG_clean.csv
python scripts/neo4j_benchmark.py import `
  --data-dir data/builds/research_1500 `
  --upstream ../almahri-upstream/dataset/supplychainKG_clean.csv
python scripts/neo4j_benchmark.py audit `
  --data-dir data/builds/research_1500 `
  --upstream ../almahri-upstream/dataset/supplychainKG_clean.csv
```

The machine-readable audit defaults to `data/benchmark-results/neo4j_research_1500_parity.json`. It records the target URI/database, Compose project/container/volume, Neo4j version, importer version, manifest and canonical file hashes, expected/actual node and relationship counts, schema constraints, and every field/ID/relationship mismatch.

## Expected graph

Canonical records: 6,779 ports, 122 directed services, 1,500 shipments, 1,500 plans, and 2,936 ordered planned legs. The authorized source graph contributes 16,640 `suppliesTo` relationships plus its source-derived Company/Country nodes and `locatedIn` links. Canonical relationships include directed service endpoints, shipment supplier/customer and port endpoints, one plan per shipment, and ordered plan-leg/service links. No disruption data is imported.

## Execution record

The benchmark-only importer (`phase5.2f-A2-neo4j-benchmark-1.0.0`) completed an initial import, a second `MERGE` replay, and a separate exhaustive audit. Both import executions and the final audit passed with zero mismatches. The second import reported `MERGE_REPLAY`; it created no duplicate records. The isolated container is healthy and the development container/volume remain separate.

Target identity: Compose project `maritime-reroute-benchmark`, container `maritime-reroute-benchmark-neo4j`, named volume `maritime-reroute-benchmark-data`, Bolt `bolt://127.0.0.1:7688`, database `neo4j`, Neo4j Community `5.26.32`, Python driver `5.28.8`.

Frozen source hashes:

| File | SHA-256 |
|---|---|
| `dataset_manifest.json` | `b2323fc9c0b3d251bb234346157770e66746eaeaed4c51063a3cd59b9759ff46` |
| `ports.json` | `d6c5eb8baf1499e322283771acc208ccba2a6a1eefdb7bdc4b85467179f713ed` |
| `services.json` | `e39e0e5ec162e469a96c379ba8b0b52fcd29ba41960ccbc7dc9518455a727bc0` |
| `shipments.json` | `5b22521748fa2ee68e38bcad5464e58f0e326d42b29e47a8b4f38a3864524e95` |
| `route_plans.json` | `d2e2fef7184ab0b957369ff9c3dd442e6e052a0131d5901ad1400234564740cf` |
| upstream `supplychainKG_clean.csv` | `e5192809c1334d46893eea44c53cd2b527c939c2fb88c0e81c9e4e8bf60c784a` |

Final graph counts match exactly: 6,222 Company nodes, 96 Country nodes, 6,779 Port nodes, 122 ServiceLeg nodes, 1,500 Shipment nodes, 1,500 RoutePlan nodes, and 2,936 PlannedLeg nodes. Relationships match exactly: 16,640 `suppliesTo`, 6,222 `locatedIn`, 122 each `DEPARTS_FROM`/`ARRIVES_AT`, 1,500 each shipment/supplier/customer/port/plan relation, and 2,936 each `HAS_LEG`/`USES_SERVICE`. No other node labels or relationship types remain. The audit compared all canonical properties with strict Python types, all directed endpoint links, source-edge IDs, and ordered plan-leg sequence; mismatch list is empty.

Machine-readable reports: [`neo4j_research_1500_parity.json`](../data/benchmark-results/neo4j_research_1500_parity.json) records the replay import and its post-import audit; `neo4j_research_1500_final_audit.json` records the separate final read-only audit. Both report `PASS`, `mismatch_count: 0`.

The exact frozen graph is ready for the SC-004 ranked-ground-truth pilot. This task did not construct or alter any SC-004 labels. Frozen JSON, Phase 3/4 algorithms, recovery policy, and existing development Neo4j data were not changed.
