# AI Tech Consultant

One system, three connected tasks. Task 1 is a shared knowledge service; Tasks 2 and 3 call it **only over its HTTP API**.

| Task | Folder | Language | Port | What it does |
|---|---|---|---|---|
| 1 Knowledge Brain | `task1-knowledge-brain` | Python (FastAPI) | 8000 | Crawls a help center, understands screenshots, answers with citations, escalates unknowns |
| 2 Inbox Agent | `task2-inbox-agent` | TypeScript (strict, Express) | 3000 | Classifies emails, drafts grounded replies, human review, learns from edits |
| 3 Meeting to Scope | `task3-meeting-to-scope` | Python (FastAPI) | 8100 | Transcript → requirements → feasibility → estimate → scope + proposal → change report, human approval |

## Prerequisites
Python 3.11+, Node 20+. Optional: `ANTHROPIC_API_KEY` (without it everything runs in a clearly labelled offline fallback mode).

## Run
```bash
cp .env.example .env      # add ANTHROPIC_API_KEY; keep secrets out of git
./run.sh --demo           # one command; Knowledge Brain seeded from the bundled demo corpus
./run.sh                  # real mode: Knowledge Brain crawls KB_SITEMAP_URL (polite: 1 req/s, 3 concurrent)
./run.sh --test           # all test suites
```
Then open `http://localhost:8000` (chat), `http://localhost:3000` (inbox review; click "Load sample emails"), and `http://localhost:8100` (scope builder).

First real crawl: `curl -X POST "localhost:8000/ingestion/run?limit=15"` (start small), then `GET /ingestion/status`. API docs: `localhost:8000/docs`.

## Evals
`cd task1-knowledge-brain && python -m evaluation.run_evals` · `cd task2-inbox-agent && npx tsx src/evaluation/run.ts --split heldout` (needs Task 1 running) · `cd task3-meeting-to-scope && python -m evaluation.run_evals`. Add `--models claude-haiku-4-5 claude-sonnet-4-5` (Task 1/3) with an API key to compare models. Results: see `EVALS.md`.

## Honest limits
See `DESIGN.md` §6. Simulated: email sending and client delivery (outbox tables). Sample transcripts are placeholders; replace with your own recorded meetings.
