---
name: review-code
description: Review a proposed diff for correctness, safety, evidence consistency, regressions, and research integrity.
---

# Review code

Read the diff and follow affected execution paths into their contracts and tests. Look for concrete correctness, security, state/evidence freshness, persistence, compatibility, and research-validity issues. Check whether tests cover the changed behavior and whether claims match actual results.

Return findings first, ordered by severity, with file and line, impact, and an actionable fix. Then list open questions or checks not run. Do not invent findings, repeat style preferences as defects, or edit unless the user asked for changes.
