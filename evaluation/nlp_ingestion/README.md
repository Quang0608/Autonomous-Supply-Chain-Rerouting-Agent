# Natural language ingestion evaluation

This suite contains 60 independently authored notices, split into 24 development and 36 held out cases. The six paraphrase groups stay wholly within one split. Each case records expected event types, unresolved facts, preferences, execution gate, explanation, and category. The source rows in `build_dataset.py` are the editable dataset; running it deterministically writes the two JSONL files.

The held out answers must not be provided to the runtime interpreter. The replay runner takes already captured observations and makes no provider calls:

```powershell
python evaluation/nlp_ingestion/evaluation_runner.py --split development --replay observations.jsonl --output reports/development.json
```

Replay JSONL rows contain `case_id`, `raw_extraction` (structured model output), `execution_decision` (`READY`, `CLARIFY`, or `REJECT`), `provider_status`, `parse_status`, and optional `latency_seconds`, `input_tokens`, and `output_tokens`. A `normalized_interpretation` object may be retained by the capture system for separate field-level comparisons; `execution_decision` must reflect the actual fail-closed gate. Provider and parsing failures are reported separately and excluded from semantic accuracy denominators. Captures must identify prompt version/hash, schema version, validator revision, model, generation settings, source suite and timestamp.

The current minimal gold representation makes exact event-type accuracy and gate correctness directly scoreable. It does not yet assert normalized field values, canonical IDs, or deterministic downstream impact/recovery outcomes; those require a separately reviewed richer gold extension before claiming those metrics. No LLM outputs are checked in as expected answers. D01–D12 remain historical integration regressions and are not part of this suite. The formal Phase 5 benchmark is separate.
