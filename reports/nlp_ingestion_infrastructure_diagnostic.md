# NLP Ingestion Infrastructure Diagnostic

Date: 2026-12-19  
Reviewed ledger value: 60 (preserved)  
Live diagnostic authorization: at most two calls; stop if the first fails

## Root cause of the prior connection errors

- The configured credential variable is `OPENAI_API_KEY`; a non-empty value is available from `.env`. Its value was not printed or copied into this report.
- DNS resolution for `api.openai.com:443` succeeded.
- No HTTP, HTTPS, or ALL proxy is configured, and Python reports no active urllib proxy.
- No custom API base URL is configured. The constructed SDK client uses `https://api.openai.com/v1/`.
- In the sandbox, an unauthenticated HTTPS request failed with `PermissionError(13)`. Repeating that connectivity check with approved network access reached the API endpoint and returned HTTP 401, as expected for an unauthenticated request.
- The prior model-call errors were `OpenAIConnectionError`. The independent network check reproduces the underlying sandbox egress denial. Credentials, DNS, proxy/base URL, and client construction were not the cause.
- Installed versions are `openai 3.65.0`, `langchain-openai 1.8.7`, `langchain-core 1.9.1`, and `httpx 0.29.0`. `ChatOpenAI` constructs successfully for `gpt-5.4-mini` with zero SDK retries, 4000 max output tokens, temperature 0, and reasoning effort `none`.

## Offline capture reliability

Mocked checks verified the original capture worker, revised capture path, completed-record persistence after temporary directory cleanup, persistence of earlier records after an interrupted run, and reservation accounting. A mocked original/revised pair also replayed successfully through the original and revised validators. The tests run for this diagnostic are:

- `test_baseline_capture_worker_success_survives_temp_cleanup`
- `test_baseline_capture_worker_persists_mocked_provider_failure`
- `test_mocked_capture_persists_each_response_and_enforces_existing_budget`
- `test_interrupted_capture_preserves_completed_records_and_reservations`
- `test_mocked_diagnostic_pair_replays_original_and_revised_without_provider`

The runner now persists baseline worker output to an absolute path. Baseline validator replay receives the existing frozen dataset and recovery policy by read-only path because those ignored files are not present in the isolated Git archive. No frozen files or semantic validator code were changed for this diagnostic.

## Authorized live diagnostic

The same complete notice was used for the original request:

> Port Singapore is closed to arrivals from 2027-01-04T00:00Z until 2027-01-05T00:00Z.

One original-prompt request was made. Provider response and Pydantic structured parsing succeeded. The response was captured to `nlp_ingestion_diagnostic_pair.jsonl`; the recorded actual model was `gpt-5.4-mini-2026-03-17`, schema version `3.0`, original prompt hash `72fffc4c49fffe8c3828aadc6b29bc58c17a4062dfe343962d80a6a4baada8bf`, usage 1267 input / 283 output / 1550 total tokens, and latency 3.891 seconds. Settings were temperature 0, timeout 60 seconds, max output tokens 4000, reasoning effort `none`, zero provider retries, one interpretation attempt, and external tracing disabled.

Original-validator replay completed and reached **READY**. All five expected event fields matched, canonical port grounding matched, and normalized canonical events matched. Exact raw event extraction did not: the model additionally emitted `semantics: "PORT_CLOSURE"`, an inapplicable value for a port closure. The ingestion gate discarded that field and produced the expected canonical event, but the exact task-success score was 0 for the extra raw field. The diagnostic therefore stopped after the first request, as instructed. **No revised-prompt request was sent.** This is a reproduced extraction mismatch; no semantic validator change was made.

The separate diagnostic ledger records one of two authorized invocations. The original `live_dev_invocation_budget.json` remains at 60. The capture and result are in `nlp_ingestion_diagnostic_pair.jsonl` and `nlp_ingestion_diagnostic_pair.json`.

## Result

The previous connection failures were caused by sandbox network denial. The authorized original request succeeded once network access was approved. Capture persistence, telemetry, token usage, and offline replay worked. The first output did not satisfy exact raw extraction, so the revised request was correctly withheld. A revised-versus-original live comparison is unavailable. Request separate authorization before any more model invocations.

## Revised request after separate authorization

The remaining diagnostic slot was used for one revised-prompt request on S01 with approved network access. Both requests used the same notice and settings, including zero retries. Both resolved to `gpt-5.4-mini-2026-03-17`. The revised request returned valid structured output in 2.303 seconds and reported 3,837 input tokens and 170 output tokens, for 4,007 total. The capture file contains both responses and their telemetry. The diagnostic ledger records two calls and the historical pilot ledger remains at 60.

| Configuration | Exact raw event | Raw semantics | Canonical event | Readiness |
|---|---|---|---|---|
| A, original prompt and original validator | No | `PORT_CLOSURE` | Matches | READY |
| B, revised prompt and original validator | Yes | Unset | Matches | READY |
| C, original prompt and revised validator | No | `PORT_CLOSURE` | Matches | READY |
| D, revised prompt and revised validator | Yes | Unset | Matches | READY |

All four replays produced the same canonical arrival closure at SGSIN from 2027-01-04 00:00 UTC to 2027-01-05 00:00 UTC. The revised raw extraction matched all five expected event fields and left the inapplicable semantics field unset. The full replay is in `nlp_ingestion_diagnostic_replay.jsonl`.

The diagnostic confirms that provider access, structured parsing, capture, telemetry, and both offline validator paths work for this case. The existing full pilot command still enforces the exhausted 32-to-60 reservation window. A full pilot requires separate authorization and a new ledger allocation that preserves the existing counts. This single development case does not establish pilot accuracy or Phase 6.3 readiness.
