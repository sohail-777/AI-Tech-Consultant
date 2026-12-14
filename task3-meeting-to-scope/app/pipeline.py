"""Orchestrates the agent team. Each stage has typed input/output and is timed; any stage failure is surfaced, never swallowed."""
from __future__ import annotations
import time
from .analyst import analyse
from .diff import compare
from .estimate import estimate, hours_by_req
from .feasibility import KnowledgeBrainClient, check_all
from .llm import Claude
from .models import Analysis
from .scope import build_proposal_md, build_scope_md
from .store import Store
from .transcript import parse_transcript


class Pipeline:
    def __init__(self, store: Store, kb: KnowledgeBrainClient, llm: Claude | None = None, model: str = "claude-sonnet-4-5"):
        self.store, self.kb, self.llm, self.model = store, kb, llm or Claude(), model

    async def _stage(self, log: list, name: str, coro):
        t0 = time.perf_counter()
        try:
            r = await coro
            log.append({"stage": name, "ms": round((time.perf_counter() - t0) * 1000, 1), "status": "ok"})
            return r
        except Exception as e:
            log.append({"stage": name, "ms": round((time.perf_counter() - t0) * 1000, 1), "status": f"error: {e}"})
            raise

    async def _finish(self, pid: int, a: Analysis, kind: str, log: list, change=None, hours_before: float = 0.0, base_est=None) -> int:
        name = self.store.db.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()["name"]
        to_check = [r for r in a.requirements if not r.removed and r.feasibility is None]
        await self._stage(log, "feasibility(KnowledgeBrain API)", check_all(to_check, self.kb))
        t0 = time.perf_counter()
        est = estimate(a.requirements)
        log.append({"stage": "estimation", "ms": round((time.perf_counter() - t0) * 1000, 1), "status": "ok"})
        for r in a.requirements:
            if not r.removed:
                from .scope import acceptance
                r.acceptance_criteria = acceptance(r, a.facts.success_criteria)
        if change:
            change.hours_before, change.hours_after = hours_before, est.total_expected
            hrs = hours_by_req(est)
            for c in change.changes:
                if c.kind in ("added", "modified") and c.requirement_id in hrs:
                    c.detail = (c.detail + f" Estimated {hrs[c.requirement_id]} expected h for this item.").strip()
        n_next = (self.store.db.execute("SELECT COALESCE(MAX(n),0)+1 m FROM versions WHERE project_id=?", (pid,)).fetchone()["m"])
        scope_md = build_scope_md(name, a, est, n_next)
        proposal_md = build_proposal_md(name, a, est, n_next, change)
        payload = {"analysis": a.model_dump(), "estimate": est.model_dump(), "scope_md": scope_md, "proposal_md": proposal_md,
                   "change_report": change.model_dump() if change else None, "stage_log": log}
        return self.store.add_version(pid, kind, payload)

    async def initial(self, pid: int, raw: str, meeting_date: str | None = None) -> int:
        log: list = []
        tr = parse_transcript(raw)
        self.store.save_transcript(pid, tr.meeting_id, meeting_date or tr.meta.get("date"), raw)
        a, meta = await self._stage(log, "transcript_analyst", analyse(tr, self.llm, self.model))
        log[-1]["detail"] = meta
        return await self._finish(pid, a, "baseline", log)

    async def followup(self, pid: int, raw: str, meeting_date: str | None = None) -> int:
        base = self.store.latest_approved(pid)
        if base is None:  # compare against the APPROVED baseline only
            raise PermissionError("No approved baseline: a human must approve the first scope before a follow-up can be compared.")
        log: list = []
        tr = parse_transcript(raw)
        self.store.save_transcript(pid, tr.meeting_id, meeting_date or tr.meta.get("date"), raw)
        fa, meta = await self._stage(log, "transcript_analyst", analyse(tr, self.llm, self.model))
        log[-1]["detail"] = meta
        ba = Analysis(**base["payload"]["analysis"])
        t0 = time.perf_counter()
        revised, change = compare(ba, fa, base["n"])
        log.append({"stage": "scope_diff", "ms": round((time.perf_counter() - t0) * 1000, 1), "status": "ok"})
        # keep feasibility for unchanged items, re-check only added/modified ones
        for r in revised.requirements:
            if r.estimate_status in ("needs_review", "not_estimated") and r.feasibility is not None and r.id in {c.requirement_id for c in change.changes if c.kind in ("added", "modified")}:
                r.feasibility = None
        return await self._finish(pid, revised, "revision", log, change, base["payload"]["estimate"]["total_expected"])
