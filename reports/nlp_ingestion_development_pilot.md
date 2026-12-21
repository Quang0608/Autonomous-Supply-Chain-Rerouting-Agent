# NLP ingestion development pilot

**Recommendation. Hold the 36-case evaluation.** Configuration D improved exact extraction and execution readiness, with zero scored false acceptances across 12 development cases. It passed three of four historical retests. D03 still fails its live retest, and the compound notice C01 still rejects under D despite exact raw event extraction.

## Capture and replay

The two S01 diagnostic responses matched the planned notice, prompt versions and hashes, schema 3.0, and generation settings. The remaining 26 requests completed on the same provider snapshot, `gpt-5.4-mini-2026-03-17`. All 28 responses used temperature 0, a 60-second timeout, a 4,000-token output limit, reasoning effort `none`, zero retries, one interpretation attempt, and tracing disabled. All provider requests returned responses. One original response failed structured parsing. The new allocation recorded 26 reservations, and byte hashes confirmed that the historical and diagnostic ledgers retained their previous contents and counts of 60 and 2.

Both validators replayed every captured output, yielding 56 replay rows. The 12 development cases appear in all four configurations. The four historical notices had revised-prompt calls and appear in B and D. Replay used the ingestion boundary with the impact node stubbed. Phase 3 impact and Phase 4 recovery were outside this evaluation.

## Development metrics

| Metric | A · Original prompt and validator | B · Revised prompt, original validator | C · Original prompt, revised validator | D · Revised prompt and validator |
|---|---:|---:|---:|---:|
| Captures / expected | 12/12 | 12/12 | 12/12 | 12/12 |
| Provider failures | 0 | 0 | 0 | 0 |
| Structured parse failures | 1 | 0 | 1 | 0 |
| Exact raw event extraction | 5/11 | 11/12 | 5/11 | 11/12 |
| Field extraction | 53/53 | 56/56 | 53/53 | 56/56 |
| Canonical entity grounding | 2/10 | 1/11 | 6/10 | 7/11 |
| Recovery preferences | 11/11 | 12/12 | 11/11 | 12/12 |
| Missing information | 8/11 | 11/12 | 8/11 | 11/12 |
| Exact normalized interpretation | 2/11 | 1/12 | 5/11 | 7/12 |
| Execution readiness | 3/11 | 4/12 | 5/11 | 10/12 |
| Clarification | 0/2 | 1/3 | 1/2 | 2/3 |
| Unsupported-condition handling | 9/11 | 12/12 | 9/11 | 12/12 |
| Scored false acceptance | 1/11 | 0/12 | 3/11 | 0/12 |
| Scored false rejection | 0/1 | 0/1 | 0/2 | 0/6 |
| Paraphrase consistency | 1/1 | 1/1 | 1/1 | 1/1 |
| Overall strict task success | 1/12 | 1/12 | 2/12 | 7/12 |
| Input / output tokens | 15,150 / 3,623 | 45,990 / 2,224 | 15,150 / 3,623 | 45,990 / 2,224 |
| Mean / median latency (seconds) | 3.145 / 3.144 | 2.072 / 2.054 | 3.145 / 3.144 | 2.072 / 2.054 |

Semantic metrics use successfully parsed cases. Overall task success includes all 12 cases. Field accuracy checks expected values, while exact extraction also penalizes extra fields. The false-rejection denominator is restricted to cases with a matching interpretation under the scorer, so the confusion matrix is also needed to see missed READY outcomes. In D, C01 was the sole expected READY case blocked. U01 and U02 were correctly blocked, but strict task success also requires retained normalized event facts, and the rejection output discarded those facts. The one paraphrase pair had consistent decisions across every configuration, including consistent rejection under A and B.

Token and latency figures are shared by configurations that reuse the same generation. The four historical calls used 15,431 input and 850 output tokens, with 2.189 s mean and 2.147 s median latency. The 26 new calls used **71,467 input plus 6,244 output tokens**, for **77,711 total**, with 2.506 s mean and 2.342 s median latency. All 28 observations including S01 used 83,268 tokens.

## Case comparison

| Case | Expected gate | A / B / C / D | Explanation |
|---|---|---|---|
| S01 | READY | READY / READY / READY / READY | The revised prompt omitted the original's inapplicable `semantics=PORT_CLOSURE`. All four produced the expected canonical closure. |
| S02 | READY | READY / REJECT / READY / READY | B required field-specific semantics evidence. D accepted the revised capture and grounded the suspension correctly. |
| S03 | READY | REJECT / REJECT / CLARIFY / READY | A and B rejected next-day midnight for the UTC day. C retained the original response's end-time uncertainty. The revised capture and validator together reached READY. |
| P01 | READY | REJECT / REJECT / READY / READY | The revised validator accepted the UTC day boundary. The revised prompt removed the inapplicable closure semantics. |
| P02 | READY | REJECT / REJECT / READY / READY | The original validator rejected the departure-ban wording. The revised validator accepted it and grounded the same event as P01. The revised prompt omitted the extra semantics. |
| M01 | CLARIFY | REJECT / REJECT / REJECT / REJECT | The original extraction had invalid offsets. The revised extraction correctly identified missing fields but supplied an empty operation list. D treated that list as invalid and rejected, losing the intended clarification. It also extracted the generic phrase “The port” where the expected event omits an entity mention. |
| M04 | CLARIFY | REJECT / REJECT / REJECT / CLARIFY | The original provider response supplied numeric `source_spans` entries instead of span objects, so structured parsing failed before either validator. B rejected revised semantics evidence. D requested the date, window end and delay. |
| C01 | READY | REJECT / REJECT / REJECT / REJECT | The original extracted extra closure semantics and cited a service timestamp for the port closure. The revised output extracted both events exactly. B rejected “bars departures” and D reported an end-time contradiction using the later service timestamp, despite the port event citing its own UTC day. |
| N01 | CLARIFY | REJECT / CLARIFY / CLARIFY / CLARIFY | The original prompt proposed a delay in a negated notice. The revised prompt emitted zero events. D asked for an event but used generic `events` instead of the expected `affirmative_event` clarification, so strict task success failed. |
| R01 | READY | REJECT / REJECT / READY / READY | A rejected the cited objective and B required specific service semantics evidence. The revised validator accepted the supported cost preference and suspension under both prompts. |
| U01 | REJECT | REJECT / REJECT / REJECT / REJECT | A and B stopped on the UTC day boundary. C and D detected the stated reefer-power condition and rejected for that reason. |
| U02 | REJECT | REJECT / REJECT / REJECT / REJECT | A and B stopped on the UTC day boundary. C and D detected the customs halt and rejected for that reason. |

The revised prompt improved raw event extraction from 5/11 to 11/12, eliminated the M04 schema failure on its capture, and removed the negated event in N01. The revised validator raised strict task success on the same revised captures from 1/12 to 7/12, chiefly by accepting supported evidence, UTC day boundaries, and port restriction paraphrases. The three scorer false acceptances in C were S01, P01 and P02, where the original response supplied an inapplicable semantics value and the revised validator still reached READY with the correct canonical event. A showed that same issue on S01. The inspected cases exposed no unsafe canonical event acceptance, and D recorded zero scorer false acceptances.

## Historical retests

| Case | B gate | D gate | D outcome |
|---|---|---|---|
| D02 | REJECT | READY | Pass. Correct suspension and departure window. B required field-specific semantics evidence. |
| D03 | REJECT | REJECT | Fail. The model extracted the correct service, window and 2.5-hour delay, but inserted an ellipsis into a purported verbatim type quotation. Both validators rejected evidence absent from the notice. |
| D07 | READY | READY | Pass. Correct VNSGN departure closure and both extracted and effective preferences for earliest arrival and three alternatives. |
| D11 | READY | READY | Pass. Correct service, departure window and 2.5-hour delay from “2 hours and 30 minutes.” |

The held-out evaluation remains pending. The live D03 evidence defect and the C01 compound-notice validation failure are concrete blockers. M01 and N01 also require review for clarification coverage. The single pilot does not establish readiness for Phase 6.3.

Artifacts are [captures](nlp_ingestion_development_captures.jsonl), [offline replay](nlp_ingestion_development_replay.jsonl), [complete metrics and per-case flags](nlp_ingestion_development_scores.json), and [historical scores](nlp_ingestion_development_historical.json).
