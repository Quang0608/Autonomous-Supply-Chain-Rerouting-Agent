# Fresh NLP holdout authoring and review packet

**Status: PREPARATION TEMPLATE ONLY — no cases have been authored, reviewed, frozen, or evaluated.**

This packet is for a new 36-case held-out set. The existing held-out set has been inspected during development and must not be represented as unseen. Do not copy its notices or use its failures as prompt examples.

## Required human decisions

Before this set can be frozen, the project owner must name or approve:

1. An independent notice author who has not tuned the prompt or validator against the current held-out data.
2. An independent operational reviewer who derives expected answers from the notice and documented semantics, without seeing model predictions.
3. The final 36-case coverage allocation and any unresolved operational policy interpretations.

No reviewer approval is recorded in this packet. Do not enter approval on behalf of a reviewer.

## Coverage plan for 36 cases

Use six balanced groups of six cases. Cases may exercise more than one capability, but each must have a primary coverage group and an independently justified expected result.

| Group | Count | Required coverage |
|---|---:|---|
| Event and scope | 6 | Port closure, service suspension, delay; arrival/departure/transshipment explicit, excluded, and missing scope |
| Compound events | 6 | Multiple independent events, event-specific intervals, mixed event types, event ordering variation |
| Quantities and time | 6 | Minutes, hours, days, compound durations, time zones, explicit end versus calculated end, contradictory values |
| Entity resolution | 6 | Canonical IDs, aliases, country/region hints, unknown entities, ambiguous names, terminal versus port |
| Recovery requirements | 6 | Multiple objectives, conflicting objectives, hard constraints, quantities, missing/unsupported requirements |
| Negation and trust boundary | 6 | Negated and conditional notices, no active disruption, embedded assistant-directed instructions, genuine unsupported requirements mixed with valid events |

Do not tune the set after model responses. Every case must be traceable to an authoring source and reviewer rationale. Vary wording naturally; do not create examples by editing known evaluation notices sentence by sentence.

## Case template

Copy one object per authored case into `cases.jsonl` after authoring and independent review. `expected` must include the operational truth, unresolved information, unsupported conditions, and execution decision. Optional evidence is not a required label.

```json
{
  "dataset_version": "phase6-2F4-fresh-holdout-v1",
  "case_id": "H001",
  "primary_coverage": "event_and_scope",
  "notice": "",
  "source_provenance": "",
  "expected": {
    "events": [],
    "canonical_events": [],
    "preferences": {},
    "missing_fields": [],
    "ambiguous_information": [],
    "unsupported_conditions": [],
    "assistant_directed_instructions": [],
    "clarification_questions": [],
    "execution_decision": ""
  },
  "author_review": {
    "author_name": "",
    "authored_at_utc": "",
    "policy_reference": ""
  },
  "independent_review": {
    "reviewer_name": "",
    "reviewed_at_utc": "",
    "decision": "",
    "rationale": ""
  }
}
```

## Freeze checklist

- Exactly 36 unique cases and complete coverage allocation.
- Independent reviewer completed all 36 records without seeing predictions.
- Ambiguous policy cases are resolved explicitly or excluded from scoring before freeze with a documented reason.
- Case-level and whole-file hashes are recorded.
- Prompt, schema, validator, entity metadata, model snapshot, settings, scorer, thresholds, and dataset hashes are frozen together.
- Separate live invocation allocation is prepared; each notice is called once, with no selective retry.

Until the required identities and approvals are supplied, the holdout remains unapproved and must not be evaluated.
