---
name: implement-feature
description: Implement a project feature or behavior change with focused acceptance criteria, regression coverage, verification, and documentation.
---

# Implement a feature

1. Read the applicable project rules, source paths in `docs/FEATURE_MAP.md`, contracts, tests, and current authoritative phase report.
2. State acceptance criteria and a short plan sized to the change. Identify preserved behavior and research/evidence constraints.
3. Make the smallest implementation change that meets the criteria. Reuse typed contracts, deterministic tools, existing persistence, and tests; avoid unrelated refactors and dependencies.
4. Add or update regression tests for changed behavior. Use `verify-implementation` to check the result independently; fix confirmed in-scope defects and repeat relevant checks.
5. Update only affected documentation. Report files, exact checks and results, blocked checks, and limits. Do not claim unrun checks passed.
