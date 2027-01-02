---
name: verify-implementation
description: Independently verify a code change against its requirements, tests, interfaces, and safety constraints.
---

# Verify an implementation

Compare the original acceptance criteria with the actual diff and code paths. Run existing, relevant offline tests through `python scripts/verify.py --quick`; use `--full` when the task warrants a full suite. Add focused independent checks for invariants the unit tests do not cover. Inspect interface compatibility, evidence freshness, failure behavior, and accidental scope changes.

Separate failures by layer (environment, extraction/planning, validation, graph access, deterministic solver, persistence, or evaluator). Record exact commands, actual outcomes, and missing prerequisites. A quick pass is not a full-suite pass. When asked for read-only verification, do not edit. Otherwise fix only confirmed defects within assigned scope and repeat checks.
