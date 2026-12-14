# AI_LOG

**Status: INCOMPLETE: you must fill this in yourself.**

The brief requires your 5 most useful prompts to ONE coding assistant (Claude Code / Cursor / Antigravity / Codex), the full chat history of that tool, and one real example where you rejected the AI's answer and why. This repository was generated in a Claude chat session, not in one of those tools, and I cannot invent prompts you did not write or a rejection you did not make. Fabricating this file would break the brief's honesty rule.

What to do:
1. Re-create or extend this project inside ONE allowed tool and keep every conversation thread.
2. List your 5 best real prompts here, each with what it produced.
3. Record one real rejection. Candidates you can genuinely evaluate in this code: (a) the first Task 3 removal matcher linked "AI search" removal to the *search quality* requirement because it matched on a shared word; I fixed it by matching on exact topic first (see `diff.py`, test `test_followup_change_report_against_approved_baseline`). (b) The first Task 2 knowledge query sent the whole email and caused abstentions; changed to a focused question (`extractQuestion`). Only list these if you reviewed and decided on them yourself.
