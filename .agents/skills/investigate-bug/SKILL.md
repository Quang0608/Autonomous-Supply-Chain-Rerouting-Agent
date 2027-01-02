---
name: investigate-bug
description: Diagnose and fix a reported project defect from a concrete failure, trace, or minimal reproduction.
---

# Investigate a bug

Start from the actual failing artifact, trace, or smallest reproducible input. Preserve it and its provenance. Reproduce before editing when feasible. Locate the first incorrect state transition and distinguish infrastructure, model extraction/planning, semantic validation, entity linking, Neo4j, deterministic Phase 3/4, checkpoint persistence, and evaluator failures.

Check current evidence references and revisions before treating a symptom as a root cause. Make the smallest authorized fix, add a regression case, and rerun the affected check plus relevant neighboring regressions. Report root cause, changed paths, exact results, and any untested layer; do not turn an unavailable dependency into a product defect.
