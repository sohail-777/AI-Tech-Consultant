"""Incremental, resumable ingestion. Every page is checkpointed in `manifest`; a failure never stops the run."""
from __future__ import annotations
import logging
import mimetypes
from dataclasses import dataclass, asdict

from .chunker import Chunk, chunk_article, _cid
from .config import Settings
from .crawler import PoliteFetcher, PermanentFetchError, TemporaryFetchError
from .llm import Claude, LLMUnavailable
from .parser import parse_article
from .store import Store

log = logging.getLogger("kb.ingest")


@dataclass
class RunReport:
    added: int = 0
    updated: int = 0
    removed: int = 0
    failed: int = 0
    unchanged: int = 0
    resumed: int = 0
    image_descriptions: int = 0
    llm_cost_usd: float = 0.0

    def dict(self):
        return asdict(self)


class Ingestor:
    def __init__(self, settings: Settings, store: Store, fetcher: PoliteFetcher, llm: Claude | None = None):
        self.s, self.store, self.f, self.llm = settings, store, fetcher, llm or Claude(settings)
        self.db = store.db

    def plan(self, entries):
        """Classify sitemap entries against the saved manifest: new / changed / retry / unchanged / removed."""
        known = {r["url"]: r for r in self.db.execute("SELECT * FROM manifest")}
        cur = {e.url: e for e in entries}
        new, changed, retry, same = [], [], [], []
        for url, e in cur.items():
            k = known.get(url)
            if k is None:
                new.append(e)
            elif k["status"] in ("pending", "failed") or not k["active"]:
                retry.append(e)  # resume after interruption / retry failures
            elif (e.lastmod or None) != (k["lastmod"] or None):
                changed.append(e)
            else:
                same.append(e)
        removed = [u for u, k in known.items() if k["active"] and u not in cur]
        return new, changed, retry, same, removed

    async def run(self, limit: int | None = None) -> RunReport:
        rep = RunReport()
        run_id = self.db.execute("INSERT INTO runs(status) VALUES('running')").lastrowid
        self.db.commit()
        try:
            entries = await self.f.load_sitemap(self.s.sitemap_url)
            new, changed, retry, same, removed = self.plan(entries)
            rep.unchanged = len(same)
            with self.db:  # register everything first so a crash can resume
                for e in new:
                    self.db.execute("INSERT OR IGNORE INTO manifest(url,lastmod,status) VALUES(?,?,'pending')", (e.url, e.lastmod))
            todo = [(e, "new") for e in new] + [(e, "changed") for e in changed] + [(e, "retry") for e in retry]
            if limit:
                todo = todo[:limit]
            for e, kind in todo:
                await self._process(e, kind, rep)
            for url in removed:
                self.store.deactivate_url(url)
                with self.db:
                    self.db.execute("UPDATE manifest SET active=0,status='removed',updated_at=CURRENT_TIMESTAMP WHERE url=?", (url,))
                rep.removed += 1
            status = "ok" if rep.failed == 0 else "partial"
        except Exception as e:  # sitemap itself failed
            log.exception("run failed")
            status = f"error: {e}"
        with self.db:
            self.db.execute("UPDATE runs SET finished_at=CURRENT_TIMESTAMP,status=?,added=?,updated=?,removed=?,failed=?,unchanged=? WHERE id=?",
                            (status, rep.added, rep.updated, rep.removed, rep.failed, rep.unchanged, run_id))
        return rep

    async def _process(self, e, kind: str, rep: RunReport):
        url = e.url
        try:
            with self.db:
                self.db.execute("""INSERT INTO manifest(url,lastmod,status,attempts) VALUES(?,?,'pending',1)
                    ON CONFLICT(url) DO UPDATE SET attempts=attempts+1,lastmod=excluded.lastmod""", (url, e.lastmod))
            r = await self.f.get(url)
            art = parse_article(url, r.text)
            if not art.blocks:
                raise PermanentFetchError("no extractable content")
            prev = self.db.execute("SELECT content_hash FROM articles WHERE url=? AND active=1", (url,)).fetchone()
            if prev and prev["content_hash"] == art.content_hash:
                self._mark(url, e.lastmod, art.content_hash, "ok")
                rep.unchanged += 1
                return
            chunks = chunk_article(art)
            chunks += await self._image_chunks(art, rep)
            self.store.replace_article_chunks(url, chunks)
            self.store.upsert_article(url, art.title, art.category, art.folder, art.content_hash, e.lastmod)
            self._mark(url, e.lastmod, art.content_hash, "ok")
            if prev:
                rep.updated += 1
            else:
                rep.added += 1
        except (PermanentFetchError, TemporaryFetchError, Exception) as ex:  # failure isolation
            log.warning("page failed %s: %s", url, ex)
            with self.db:
                self.db.execute("UPDATE manifest SET status='failed',error=?,updated_at=CURRENT_TIMESTAMP WHERE url=?", (str(ex)[:300], url))
            rep.failed += 1

    def _mark(self, url, lastmod, h, status):
        with self.db:
            self.db.execute("UPDATE manifest SET status=?,content_hash=?,lastmod=?,error=NULL,active=1,updated_at=CURRENT_TIMESTAMP WHERE url=?",
                            (status, h, lastmod, url))

    async def _image_chunks(self, art, rep: RunReport) -> list[Chunk]:
        out: list[Chunk] = []
        for b in [b for b in art.blocks if b.type == "image"][:12]:
            desc, verified = None, False
            try:
                if self.llm.available:
                    r = await self.f.get(b.src)
                    mt = r.headers.get("content-type", "").split(";")[0] or mimetypes.guess_type(b.src)[0] or "image/png"
                    if mt in ("image/png", "image/jpeg", "image/gif", "image/webp") and len(r.content) < 4_500_000:
                        res = await self.llm.describe_image(r.content, mt, b.context)
                        desc, verified = res.text.strip(), True
                        rep.llm_cost_usd += res.cost_usd
                        rep.image_descriptions += 1
            except (LLMUnavailable, PermanentFetchError, TemporaryFetchError, Exception) as ex:
                log.info("image skipped %s: %s", b.src, ex)
            if not desc and b.alt:  # fallback: alt text only; marked unverified
                desc = f"(alt text only, unverified) {b.alt}"
            if not desc:
                continue
            section = b.context[:80] or art.title
            text = f"Screenshot in article '{art.title}' near: \"{b.context[:160]}\". Visible content: {desc}"
            out.append(Chunk(_cid(art.url, section, text, "image"), art.url, art.title, section, "image", text, b.src))
        return out
