# Phase 5 / Benchmark Portability and Provenance Diagnosis

## Baseline and reproduction

Starting branch `phase6-agent-dev`, HEAD `a8bf00d8f550544c4b1221e236e1d1e3482f7247`, with `core.autocrlf=true`. The reported clean-start benchmark baseline was seven failures and eleven setup errors. I reproduced the exact inventory in an isolated scratch clone at the starting HEAD: 7 failed, 41 passed, 11 errors.

The failures were:

1. `test_sc007_absorbed_delay_preserves_destination_eta_and_deadline` — SC-007 candidate hash mismatch.
2. `test_all_technical_reviews_ready_with_human_dispositions_preserved` — same SC-007 candidate hash mismatch.
3. `test_regeneration_preserves_manual_annotations_and_metadata` — SC-002 frozen scenario hash mismatch.
4. `test_explicit_human_approval_and_frozen_guard` — hash failure occurred before the expected approval guard.
5. `test_frozen_baseline_exact_agreement_and_production_hash` — SC-002 frozen scenario hash mismatch.
6. `test_report_regeneration_retains_sc005_diagnostics_and_decision` — SC-002 frozen scenario hash mismatch.
7. `test_candidate_generation_preserves_existing_sc005` — SC-002 frozen scenario hash mismatch.

The eleven errors were fixture setup errors from the same SC-007 candidate revision mismatch:

- `test_all_candidates_and_frozen_artifact_identities`
- `test_historical_reconciliation_preserves_feasibility_and_resolves_eta`
- `test_bounded_and_supplementary_evidence_are_distinct`
- `test_clarification_missing_fields_and_input_isolation`
- `test_verified_no_impact_exact_match_and_undefined_ratios[SC-006]`
- `test_verified_no_impact_exact_match_and_undefined_ratios[SC-012]`
- `test_verified_no_impact_exact_match_and_undefined_ratios[SC-013]`
- `test_mixed_recovery_scores_and_compound_leg_causes`
- `test_event_equivalence_and_missing_scope`
- `test_route_feasibility_rank_and_abstention_are_separate`
- `test_manifest_gate_and_digest_mismatch`

## Root causes

Git stores some frozen inputs as LF and others as CRLF. The Windows checkout translated files according to `core.autocrlf`, but the benchmark correctly compares byte-level SHA-256 values. The affected Phase 5 SC-002/SC-007/SC-012 inputs, SC-007 candidate input snapshots, and some pin-indexed benchmark artifacts therefore did not hash to their recorded values. SC-002/SC-012 comparison records also refer to the corresponding LF scenario input hashes. These were newline-byte identity problems, not differences in scenario semantics.

The staging manifest's `workspace_head_commit` identifies the historical reference-generation source tree (`9066e1e64f705f1337aa30e94548113f72942912`). It is not intended to equal every later agent-development HEAD. The verifier now requires that the historical commit object exists and compares all other current artifact, scenario, policy and reference identities. The manifest itself was not regenerated or changed.

## Remediation and evidence

`.gitattributes` now has narrowly scoped per-path or per-artifact-class rules that preserve the pinned LF or CRLF representation. No repository-wide renormalization was used. A scratch checkout under `core.autocrlf=true` verified all 24 historical hash pins and all 11 B1.1 discrepancy-resolution pins with zero mismatches. The benchmark v2 suite passes 60/60 in the working tree. The staging manifest matches the current candidate artifacts and policy after excluding only the historical `workspace_head_commit` value.

The frozen dataset manifest and policy hashes match their required values. There were no changes to protected semantic content, expected results, reference hashes, human dispositions, SC-005 evidence content, or scoring behavior. Working-tree modifications to pinned artifacts are byte-level newline corrections to align the Windows checkout with their existing exact pins.

## Remaining governance state

Technical integrity is verified, but this does not approve or freeze benchmark v2. The staging manifest is still `STAGING_ONLY`, `freeze_eligible=false`, and has 15 explicit-approval blockers. SC-005 remains `INCONCLUSIVE`. Human adjudication and release-freeze authorization remain pending. No formal benchmark evaluation was run.
