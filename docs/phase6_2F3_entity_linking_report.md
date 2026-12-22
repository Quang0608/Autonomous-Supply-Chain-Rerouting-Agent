# Stage 6.2-F3 entity linking and KG enrichment

The ingestion workflow preserves the LLM's original mention, normalizes structured event fields, then resolves the mention against operational ports and services. The normalized interpretation evidence records the input mention and ID, result, candidate IDs, matching methods, similarity scores and available geography. Only resolved IDs enter the canonical scenario. Unknown entities, terminal references and conflicting context produce clarification.

## Sources and implementation

- [Port metadata v1](../data/reference/port_entity_metadata_v1.json) covers all 6,779 frozen ports. Names, country, ISO codes and coordinates come from the canonical UN/LOCODE snapshot. Region and broader region use the [UN Statistics Division M49 overview](https://unstats.un.org/unsd/methodology/m49/overview/). Each row retains its source reference. Generic aliases are grammatical forms of the canonical name. The separately sourced English Antwerp alias refers only to the Antwerp port area. [Port of Antwerp-Bruges locations](https://www.portofantwerpbruges.com/en/contact/our-locations).
- Explicit IDs, canonical names and aliases can bind directly when unique and consistent with the supplied context. Typographical suggestions use character sequence similarity with a development-calibrated cutoff of 84 and up to five candidates. They always require confirmation. Geographic hints can resolve exact-name collisions or block a contradictory match. Terminal mentions cannot bind to a whole port.
- Services resolve by exact ID or name, or by a directed route with two confidently resolved endpoints and a unique service. Multiple services and routes with uncertain endpoints require confirmation. The frozen graph has no parallel services with identical directed endpoints, so that case is covered using a test fixture.
- The benchmark graph importer applies the enrichment after canonical import. The standalone script updates the existing graph in place by canonical ID. It adds dedicated metadata properties, range indexes for name, country and region, and a full-text index for names and aliases. Canonical reads and Phase 3/4 inputs retain their existing shape. The Neo4j entity metadata reader checks the live properties against the versioned reference.

Build the metadata with `python scripts/build_port_entity_metadata.py <saved-M49-overview.html>`. Update and verify the isolated graph with `python scripts/enrich_neo4j_ports.py --report reports/phase6_2F3_neo4j_runtime_verification.json`. Compare the resolver configurations with `python evaluation/entity_linking/evaluate.py`.

## Entity evaluation

The [108 structured test cases](../evaluation/entity_linking/cases.jsonl) comprise 54 development and 54 held-out cases. Labels came from frozen IDs, canonical names, verified geography and directed service records. Case groups group variants of the same primary target or service pair. Some ports appear as route endpoints across splits. The development label for “Port Melbourne” was corrected because it matches both AUPOR directly and a grammatical alias of AUMEL. The [freeze](../evaluation/entity_linking/freeze.json) records the development calibration and the evaluated case hash. The cutoff remained 84 after the development label correction. No model or embedding calls were used.

The table uses correctly bound cases over expected resolvable cases, candidate hits over expected candidates, and incorrect automatic bindings over all automatic bindings. Ambiguity and unknown detection use their respective expected classes as denominators. Latency is the median warm resolver call in milliseconds. The [case-level results](../reports/phase6_2F3_entity_linking_results.json) include timing for each request, including slower fuzzy lookups.

| Split | Configuration | Canonical links | Recall@5 | Incorrect bindings | Ambiguity | Unknown | Auto coverage | Median ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Development | F2 baseline | 25/35 | 38/53 | 8/33 | 2/15 | 3/4 | 33/54 | 3.640 |
| Development | A, aliases | 33/35 | 47/53 | 6/39 | 3/15 | 4/4 | 39/54 | 0.009 |
| Development | B, fuzzy candidates | 33/35 | 53/53 | 6/39 | 9/15 | 4/4 | 39/54 | 0.011 |
| Development | C, geography | 35/35 | 53/53 | 0/35 | 15/15 | 4/4 | 35/54 | 0.012 |
| Held out | F2 baseline | 26/36 | 38/52 | 6/32 | 2/14 | 4/4 | 32/54 | 4.455 |
| Held out | A, aliases | 34/36 | 46/52 | 6/40 | 2/14 | 4/4 | 40/54 | 0.008 |
| Held out | B, fuzzy candidates | 34/36 | 51/52 | 6/40 | 7/14 | 4/4 | 40/54 | 0.022 |
| Held out | C, geography | 36/36 | 51/52 | 0/36 | 13/14 | 4/4 | 36/54 | 0.022 |

The production configuration had zero incorrect automatic bindings across 71 automatic bindings. Held-out EL059 (“Durbna” with country ZA) fell below the frozen threshold. It asked for clarification without suggesting Durban. Unsupported location levels, patchy alternative-name coverage and the limited sample of unknown names constrain generalization. Exact matches still depend on the accuracy of the LLM's structured mention. The evaluation labels received source checks and automated consistency checks. Independent reviewer sign-off remains outstanding.

## Live verification

The [initial live enrichment report](../reports/phase6_2F3_neo4j_verification.json) records 6,779 metadata updates, zero missing or conflicting ports, and zero changes on immediate replay. The canonical audit passed before and after with identical operational node and relationship counts. The JSON and Neo4j repositories returned identical reference metadata for all ports and identical linking outcomes and candidates across all 108 cases.

The [second live verification](../reports/phase6_2F3_neo4j_runtime_verification.json) confirmed the graph was still idempotent after the dataset label correction. The SC-001 smoke test returned the same Phase 3 impact and Phase 4 recovery results from both repositories. The report records canonical file hashes and the recovery policy hash. The full repository suite passed 361 tests and 25 subtests.

## Stage recommendation

**REVIEW_REQUIRED** pending independent review of the 108 entity labels. The implementation, live graph verification, parity checks and software tests passed. Retain the frozen cutoff and clarify EL059 without automatic binding.
