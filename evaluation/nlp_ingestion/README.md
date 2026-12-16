# Natural-language ingestion evaluation

This suite contains 60 independently authored notices: 24 development and 36 held-out cases. Paraphrase groups remain within one split. The source rows in `build_dataset.py` define the authored cases; the generated JSONL stores raw extraction expectations separately from canonical normalized expectations. Each case represents known, unknown, and inapplicable facts, preferences, unsupported conditions, and expected execution readiness. The runtime receives only the notice, never the expected answer.

Canonical service references are resolved from the frozen `services.json`; the only deliberately unknown service is M06. Port IDs use frozen canonical data. D01–D12 remain separate historical integration regressions.

## Offline workflow

Install project dependencies and use the project virtual environment. The runner has three modes:

```powershell
python evaluation/nlp_ingestion/evaluation_runner.py replay --observations captures.jsonl --output reports/replayed.jsonl
python evaluation/nlp_ingestion/evaluation_runner.py score --split development --configuration D --replay reports/replayed.jsonl --output reports/development-D.json
python evaluation/nlp_ingestion/evaluation_runner.py score --split development --pilot --configuration A --replay reports/replayed.jsonl --output reports/pilot-A.json
```

Replay sends every saved output through both the original validator from the preserved Git baseline and the revised production validator. The original source is extracted into a temporary isolated directory; no duplicate original validator is kept in production. Outputs from each prompt are reused across both validator runs. `score` selects configuration A, B, C, or D.

Each observation preserves the raw provider response, parsed extraction, normalized interpretation, verification outcome, canonical events, execution decision, prompt hash/version, schema, model settings, source/validator revisions, token usage, and latency. The ingestion workflow stops immediately before Phase 3 impact analysis; replay does not run the recovery engine.

Unsupported-condition scoring checks identification and fail-closed handling, not exact wording, so a correct paraphrase of an unsupported condition can still score correctly.

## Guarded pilot capture

`pilot_cases.json` selects 12 development notices spanning standard events, paraphrases, missing information, compound events, negation, preferences, unsupported conditions, and embedded instructions. The proposed pilot sends those notices once with each prompt and sends D02, D03, D07, and D11 once with the revised prompt: 28 calls total.

Live capture is locked unless the caller explicitly passes `--execute-live --authorized-calls 28`. The command also checks that the historical ledger remains at 32; it never resets or edits that ledger. No calls are made as part of implementation or tests.

```powershell
python evaluation/nlp_ingestion/evaluation_runner.py capture --output reports/pilot-captures.jsonl --execute-live --authorized-calls 28
```

Capture outputs remain separate from expected answers. Held-out cases must not be used for prompt tuning. Provider and parsing failures have separate counters; the metric report provides conditional accuracy on successfully parsed output and overall task success with all expected cases in its denominator. Missing predictions are reported explicitly.

The suite does not measure Phase 3 impact correctness or Phase 4 recovery quality. Real model accuracy remains unverified until the pilot is explicitly authorized and run.
