# DESIGN

## 1. The problem, in my words
Code is now cheap; the expensive part of a software business is everything around it: knowing the product, answering customers fast and correctly, and turning vague client talk into a scope someone can price. A consultant does this by hand and it does not scale 10x. I built one system for it: a **Knowledge Brain** that knows the product, an **Inbox Agent** that drafts replies from it, and a **Meeting-to-Scope** team that checks what the product already does before quoting custom work. It is built for any business that has a help center, an inbox and client meetings.

## 2. Architecture
```
                 help-center sitemap (daily)
                          |
        +-----------------v------------------+
        | TASK 1  Knowledge Brain (Python)   |  crawl -> parse -> chunk -> embed -> SQLite (FTS5 + vectors)
        | POST /query  /ingestion/*  /escalations/*  /health
        +----^------------------------^------+
   HTTP only |                        | HTTP only
  +----------+---------+    +---------+------------------+
  | TASK 2 Inbox Agent |    | TASK 3 Meeting to Scope    |
  | (TypeScript)       |    | (Python)                   |
  | classify -> ask KB |    | analyst -> feasibility(KB) |
  | -> draft -> guard  |    | -> estimate -> scope ->    |
  | -> HUMAN review    |    | proposal -> diff -> HUMAN  |
  | -> feedback store  |    | approval -> audit log      |
  +--------------------+    +----------------------------+
```
Tasks 2 and 3 contain **no** retrieval code. They use a typed HTTP client against `/query`. This is checked in tests (a fake KB over HTTP) and live (`./run.sh --demo`). A knowledge update therefore reaches both apps without copying data.

## 3. What I built and why
**Task 1.** *Polite crawler:* 3 concurrent requests, a 1 s delay, exponential backoff with jitter, `robots.txt` respected, permanent 4xx never retried. *Resumable:* a `manifest` table checkpoints every URL (pending/ok/failed/removed); a restart retries only unfinished pages. *Incremental:* the sitemap `lastmod` plus a content hash decide new/changed/unchanged/removed; removed pages are deactivated and cannot appear in answers (tested). *Idempotent:* chunk IDs are hashes, and a page's chunks are replaced atomically. *Screenshots:* each image is stored as its own chunk with the nearby article text; with an API key a Claude vision model describes it, otherwise only the alt text is used and is labelled "unverified". *Retrieval:* hybrid of vector cosine and SQLite FTS5 BM25, merged by reciprocal-rank fusion. *Answering:* Claude gets only the retrieved documents, wrapped as untrusted data, and must cite `[n]`. *Abstention:* if too few question key-terms appear in the evidence, the service answers `insufficient_evidence`, opens an escalation, and an expert's approved answer becomes a separate, expirable knowledge record and a new eval question. The `confidence` field is evidence strength, not a probability; I did not calibrate it, and the API says so.

**Task 2.** Eight categories plus "other". The reply path is: classify → focused question to Task 1 → draft → **policy guard** (regex check for refunds, prices, dates, unverified links; on violation the reply becomes a safe holding message). If Task 1 is down the draft is **empty** and cannot be approved; I never fabricate. Refunds, complaints, quotes, project requests and account security are *never* eligible for autonomy. *Learning:* every review stores draft, final text, reason tags, prompt version. "Unchanged" is a documented rule: whitespace-normalised text equality between the draft and what was sent (clicking Approve is not enough). *Autonomy:* a category becomes **eligible** after 20 consecutive unchanged, unflagged drafts; a human must still enable it, and a global switch must be on. Every 5th autonomous send is queued for audit, and an edit/reject in the audit, or 2 edits/rejections in the last 10, revokes autonomy and resets the streak. *Self-improvement:* recurring reviewer tags become candidate style rules in a **versioned prompt registry**; a candidate activates only if it does not lower the pass rate on a fixed regression set, and can be rolled back.

**Task 3.** Five single-purpose stages: Transcript Analyst (chunked, with source quotes checked against the transcript), Feasibility (Task 1 API), Estimation (low/likely/high per task, PERT, configurable rate and buffer), Scope + Proposal writers, and a Diff step. Requirements carry stable IDs, status (confirmed/unclear), priority and *explicit vs inferred*. Hedged statements ("maybe AI search") stay **unclear/optional** and are excluded from the agreed scope. A missing KB answer gives `needs_clarification`, never "not supported". The follow-up is compared against the **approved baseline**, never a draft; a follow-up with no approved baseline is refused. Output: added / modified / removed / out-of-scope (needs separate quote) and fact changes (deadline). Nothing is sent unless a human approved that version; every action is in an audit log.

## 4. Models
Claude is the central model: Haiku-class for classification and image description, Sonnet-class for answering, drafting and transcript analysis. **These are hypotheses, not results.** I could not run the Claude comparisons in the environment where this repo was generated (no API key), so `EVALS.md` marks them *pending* and contains only measured offline numbers. Run the commands in README with a key to fill them in before submitting. Embeddings: a deterministic hashing embedder (offline, reproducible); it matches words, not meaning, which is why hybrid retrieval and an abstention check exist. Swap in a neural embedder by implementing one `embed()` method.

## 5. Features I dropped (and why)
No real email send/receive (simulated outbox; 4 days). No reranker or neural embedder (needs a model download; measure first). No multi-transcript initial analysis (extra meetings go through the follow-up path). No authentication UI (one optional shared bearer token). No learned retrieval weights. Voice transcription is out of scope; transcripts are text.

## 6. What breaks / limits
- The offline transcript analyst is a rule-based baseline. It failed 3 of 24 Task 3 cases (EVALS.md): "ideally an SMS" style hedges, "export" requests. The Claude path is the intended primary; it is not measured here.
- Task 1 evals run on a 12-article **synthetic** corpus, not the real help center (the build sandbox could not reach it). 18/18 retrieval on 12 articles proves little; it must be re-run after a real crawl with cases written from real articles.
- Task 2's draft grounding is only 7/16 (dev) and 4/6 (held-out) offline: the strict abstention rule rejects paraphrased questions. Safe, but it escalates too often.
- Estimates come from template hours I made up as assumptions; they are flagged for human calibration and were not validated against real delivery data.
- Sample transcripts are placeholders I wrote. The brief requires your own recorded role-plays.
- Costs use list prices hard-coded in code; verify before reporting.

## 7. Next
Run the real crawl and write 20+ cases from real articles; run the Claude model comparisons; add a neural embedder and reranker and measure them; calibrate confidence; replace template hours with your team's history; add real email I/O.
