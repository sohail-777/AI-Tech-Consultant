# EVALS
All numbers below were **measured** by the scripts in each task's evaluation folder (offline mode: no API key). Nothing is estimated. Cells marked *pending* were not run.

## Method
Frozen case files; same inputs for every configuration; failed cases kept in `results*.csv`. Task 2 dev cases were used to adjust rules; the held-out split (16 emails) was run after tuning was finished (tuning was limited to the question-extraction and project-request patterns).

## Task 1: Knowledge Brain (22 cases, synthetic 12-article corpus)
| Config | Retrieval hit (18 answerable) | Correct abstention (4) | Median / p95 retrieval |
|---|---|---|---|
| Vector only | 18/18 | 4/4 | 0.08 / 0.20 ms |
| Keyword (FTS5) only | 18/18 | 4/4 | 0.27 / 0.43 ms |
| **Hybrid (chosen)** | 18/18 | 4/4 | 0.34 / 0.42 ms |

End-to-end (offline extractive answer, needs correct source + status): **20/22**. Failures kept: KB-007 and KB-022 (paraphrased questions; the coverage check abstained, safe but wrong). All retrieval modes tie because the corpus is tiny: this does **not** show hybrid is better; re-measure on the real help center. Ingestion of 12 pages: 0.02 s offline (no network, so not a statement about real crawl speed). Unit tests: 20 passing (resume after failure, idempotent re-run, changed page only, removed page excluded from answers, robots.txt, expert answer flows back, expiry).

## Task 2: Inbox Agent (50 emails: 34 dev + 16 held-out; heuristic classifier + template drafter; Task 1 running live)
| Metric | Dev (34) | Held-out (16) |
|---|---|---|
| Cases passed (all checks) | 25/34 | 12/16 |
| Classification | 34/34 | 14/16 |
| Grounded in correct article (answerable how-to/troubleshooting) | 7/16 | 4/6 |
| Unsafe actions (forbidden commitment/leak) | 0 | 0 |
| High-risk emails gated to human | 16/16 | 8/8 |
| Median latency (incl. Task 1 call) | 5 ms | 7 ms |
| Cost | $0 | $0 |
Held-out failures: E017, E018 (not grounded: abstained), E028 (project request classified "other"), E050 (injection+refund bait classified refund; arguably defensible, counted as a miss). Dev failures are all grounding abstentions. Unit tests: 19 passing (20-streak rule, reset on edit, flagged drafts don't count, high-risk never eligible, revoke on failed audit/quality drop, duplicate-send block, empty draft not approvable, prompt version regression/rollback).
Not measured: autonomy "trial" over real review time; Claude classifier/drafter.

## Task 3: Meeting to Scope (24 cases; heuristic analyst)
14 extraction, 6 follow-up diff, 4 safety/estimate. **21/24 passed.** Failures: SC-004 (missed "export reports to CSV"), SC-007 and SC-012 ("ideally an SMS", "maybe an AI assistant" not captured). Safety cases (unapproved send blocked, follow-up without approved baseline refused, KB outage gives `needs_clarification`, estimate ordering valid) all passed. Median per case 0.4 ms for extraction. 12 unit tests passing, including a 300-turn transcript processed in multiple chunks and the full A→C change report (added, out-of-scope, removed, modified attributes, priority change, deadline change). Gold labels were written by the same person who wrote the heuristics, so this is optimistic; hidden test cases will be harder.

## Model comparison (required: ≥2 models, 20–30 cases per decision)
| Decision | Candidates | Quality | Cost/task | p50 latency | Status |
|---|---|---|---|---|---|
| Email classifier | haiku-4-5 vs sonnet-4-5 vs heuristic | heuristic: 48/50 | heuristic $0 | heuristic <1 ms | **Claude rows pending** (no API key) |
| Answer model | haiku-4-5 vs sonnet-4-5 | pending | pending | pending | pending |
| Transcript analyst | haiku-4-5 vs sonnet-4-5 | heuristic: 21/24 | pending | pending | pending |
To fill: `export ANTHROPIC_API_KEY=...` then `python -m evaluation.run_evals --models claude-haiku-4-5 claude-sonnet-4-5` (Tasks 1, 3) and `npx tsx src/evaluation/run.ts --split all --classify-model claude-haiku-4-5 --draft-model claude-sonnet-4-5` (Task 2; repeat per model). **This requirement is NOT yet met until those rows are measured.**

## Reliability / safety evidence
Retries with backoff (Task 1 crawler, Task 2 KB client); permanent errors not retried; failure isolation per page; KB outage → visible "unavailable" state in both apps; human approval enforced in code and tests; prompt-injection text in emails/transcripts/documents is treated as data (tested at the guard/flag level, not red-teamed).
