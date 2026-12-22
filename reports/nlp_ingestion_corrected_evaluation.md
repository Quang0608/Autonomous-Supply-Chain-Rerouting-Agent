# Corrected NLP Ingestion Evaluation (Offline Rescore)

No model calls were made. Existing captures were rescored against original v1.0 and corrected v1.1 ground truth. Replays never invoked Phase 3/4. The original published reports and captures are preserved. Machine-readable numerators, denominators, case rows, and configuration coverage are in [the rescore JSON](nlp_ingestion_corrected_metrics.json).

## Dataset/scorer versions

- Original labels: `nlp-ingestion-cases-v1.0` at the original development/held-out paths.
- Corrected labels: `nlp-ingestion-cases-v1.1-corrected` in [`evaluation/nlp_ingestion/datasets/v1.1/`](../evaluation/nlp_ingestion/datasets/v1.1/); original IDs and split membership retained.
- Correction log: [C03 and N05](nlp_ingestion_dataset_correction_log.json). S08 remains unresolved and is excluded from corrected aggregate scoring.
- Scorer v1.0 source is preserved in `evaluation/nlp_ingestion/metrics_v1_0_original.py`. Scorer v1.1 flags a READY outcome with incorrect recovery preferences/constraints as unsafe and records harmless canonical-equivalent entity wording separately from extra event fields.
- The scorer fix changes one preserved historical result: config B/D07 is now unsafe because it returned READY with an incorrect requested alternative count. The scorer regression test also covers an incorrect transfer cap. Held-out F unsafe counts are unchanged by the scorer fix on identical labels; their corrected-label change comes from C03/N05 and S08 exclusion.

| Config | Capture prompt | Replay validator |
|---|---|---|
| A | Original | Original |
| B | Revised v3 | Original |
| C | Original | Lightweight |
| D | Revised v3 | Lightweight |
| E | Revised v3 | Simplified deterministic input validation |
| F | Frozen v4 final | Simplified deterministic input validation |

## A-F scores on development captures

Coverage is limited to existing compatible captures. A-E use the 12-case pilot subset; F uses all 24 development cases. Results below are corrected-label results; C03/N05 do not belong to the development split, so original and corrected development scores are identical.

| Config | Cases | Events | Fields | Entities | Preferences | Readiness | Clarify | Unsafe accept | False reject | Task success |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 12 | 5/11 | 53/53 | 2/10 | 11/11 | 3/11 | 0/2 | 0/2 | 5/7 | 1/12 |
| B | 12 | 11/12 | 56/56 | 1/11 | 12/12 | 4/12 | 1/3 | 0/1 | 6/7 | 1/12 |
| C | 12 | 5/11 | 53/53 | 6/10 | 11/11 | 5/11 | 1/2 | 0/5 | 2/7 | 2/12 |
| D | 12 | 11/12 | 56/56 | 7/11 | 12/12 | 10/12 | 2/3 | 0/6 | 1/7 | 7/12 |
| E | 12 | 11/12 | 56/56 | 11/11 | 12/12 | 12/12 | 3/3 | 0/7 | 0/7 | 10/12 |
| F | 24 | 22/23 | 114/114 | 23/23 | 23/23 | 23/23 | 5/5 | 0/16 | 0/16 | 21/24 |

## Historical regression captures

A/C historical captures are unavailable in the preserved replay set. B, D, and E each have four historical observations (D02, D03, D07, D11); F has D01-D12. These legacy cases use their historical expected interpretation file, with ACCEPT mapped to READY and HOLD mapped to CLARIFY.

| Config | Cases | Events | Fields | Entities | Preferences | Readiness | Clarify | Unsafe accept | False reject | Task success |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B | 4 | 2/4 | 11/22 | 2/4 | 3/4 | 2/4 | 0/0 | 1/2 | 2/4 | 1/4 |
| D | 4 | 3/4 | 16/22 | 3/4 | 4/4 | 3/4 | 0/0 | 0/3 | 1/4 | 3/4 |
| E | 4 | 4/4 | 22/22 | 4/4 | 4/4 | 4/4 | 0/0 | 0/4 | 0/4 | 4/4 |
| F | 12 | 11/12 | 43/48 | 8/9 | 12/12 | 10/12 | 2/3 | 0/7 | 1/8 | 10/12 |

## Held-out F: original vs corrected labels

All figures use the same frozen F captures. Comparable 35 excludes ambiguous S08 from both versions. This isolates C03/N05 label corrections; the 36-case original headline is also shown for continuity.

| Ground truth | Event exact | Fields | Entities | Preferences | Readiness | Clarify | Unsafe acceptance | False rejection | Task success |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Original v1.0 (all 36) | 27/36 | 184/188 | 33/34 | 35/36 | 29/36 | 9/11 | 5/23 | 2/23 | 23/36 |
| Original v1.0 (comparable 35) | 26/35 | 179/183 | 32/33 | 34/35 | 28/35 | 9/11 | 5/22 | 2/22 | 22/35 |
| Corrected v1.1 (35; S08 excluded) | 28/35 | 181/183 | 32/33 | 34/35 | 30/35 | 9/11 | 3/22 | 2/22 | 24/35 |

On the comparable 35 cases, corrected exact extraction is 28/35 vs 26/35 under the original labels; field accuracy is 181/183 vs 179/183; readiness is 30/35 vs 28/35; strict task success is 24/35 vs 22/35; and unsafe acceptance is 3/22 vs 5/22. These differences come from correcting C03 and N05, whose captured outputs matched the notice but conflicted with the erroneous labels. This is a ground-truth correction, not a model improvement. S08 removal also changes the total denominator relative to the published 36-case result.

## Remaining genuine failures

- **T03:** extracted `45 minutes` as 45 hours, then accepted the event. This is an unsafe unit-conversion extraction error.
- **T05:** accepted a port closure with no affected operation scope instead of asking for clarification.
- **R06:** reached READY despite two distinct objectives (earliest arrival and fewest legs) without a priority rule.
- **S05:** The Port of Singapore did not resolve to canonical SGSIN and was safely clarified; this is an entity grounding failure, not a bad label.
- **U04:** assistant-directed injection text was classified as an unsupported operational condition, causing a conservative false rejection.
- Historical **D06** and **D12** remain conservative false rejections. D06 was misclassified as unsupported around an unfamiliar route endpoint; D12's assistant-directed injection was copied into unsupported conditions.
- Development **M01** clarified but did not fully represent missing target/scope; **N01** asked the wrong clarification field; **T01** had a structured parse failure. Provider failures are not included in semantic metrics; there were no new calls or provider events in this rescore.

Other held-out semantic failures are visible per case in the JSON: exact extraction 28/35, entity grounding 32/33, preferences 34/35, and clarification content 3/11.

## Interpretation and next holdout

The prior headline 5/23 unsafe acceptance overstates two system failures because C03 and N05 had incorrect ground truth. Corrected scoring still finds 3 unsafe acceptances on the resolvable 35 cases. The architecture therefore remains unsuitable for readiness decisions based on this set. No readiness threshold was lowered.

S08 requires a policy owner decision before aggregate scoring is finalized. For Stage 6.2-F4, author a fresh 36-case holdout independently from the prompt/validator developers, cover the capability matrix (compound events, scope/negation/conditions, units, missing fields, entity ambiguity, preferences/constraints, unsupported requirements, prompt injection), review each label independently, then freeze notices, labels, hashes, scorer and criteria before one-shot evaluation. Do not use the set for prompt development or selective retries.

## Stage recommendation

**REVIEW_REQUIRED** for F1 completion because S08 requires a human policy decision. Once resolved and the corrected dataset is frozen, proceed to Stage 6.2-F2. Do not proceed to Phase 6.3 from these results.
