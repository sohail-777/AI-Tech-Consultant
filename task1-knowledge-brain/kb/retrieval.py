"""Hybrid retrieval: vector cosine + FTS5 BM25, fused with Reciprocal Rank Fusion."""
from __future__ import annotations
import re
from dataclasses import dataclass
from datetime import datetime, timezone
import numpy as np
from .embeddings import HashingEmbedder, from_blob


@dataclass
class Hit:
    id: str
    url: str
    title: str
    section: str
    kind: str
    text: str
    image_url: str | None
    score: float          # fused rank score (0..1 normalised)
    vec_sim: float        # raw cosine
    lexical: bool


def _fts_query(q: str) -> str:
    toks = [t for t in re.findall(r"[A-Za-z0-9]+", q.lower()) if len(t) > 2]
    return " OR ".join(f'"{t}"' for t in toks[:12])


class Retriever:
    def __init__(self, db, embedder: HashingEmbedder | None = None, mode: str = "hybrid"):
        self.db, self.emb, self.mode = db, embedder or HashingEmbedder(), mode

    def _active_rows(self):
        now = datetime.now(timezone.utc).date().isoformat()
        return self.db.execute("SELECT * FROM chunks WHERE active=1 AND (expires_at IS NULL OR expires_at>=?)", (now,)).fetchall()

    def search(self, query: str, k: int = 6, mode: str | None = None) -> list[Hit]:
        mode = mode or self.mode
        rows = {r["id"]: r for r in self._active_rows()}
        if not rows:
            return []
        ranks: dict[str, float] = {}
        sims: dict[str, float] = {}
        lex: set[str] = set()
        if mode in ("vector", "hybrid"):
            q = self.emb.embed(query)
            ids = list(rows)
            mat = np.vstack([from_blob(rows[i]["embedding"]) for i in ids])
            s = mat @ q
            for rank, idx in enumerate(np.argsort(-s)[: k * 4]):
                ranks[ids[idx]] = ranks.get(ids[idx], 0) + 1 / (60 + rank)
                sims[ids[idx]] = float(s[idx])
        if mode in ("keyword", "hybrid"):
            fq = _fts_query(query)
            if fq:
                for rank, r in enumerate(self.db.execute("SELECT id FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?", (fq, k * 4))):
                    if r["id"] in rows:
                        ranks[r["id"]] = ranks.get(r["id"], 0) + 1 / (60 + rank)
                        lex.add(r["id"])
        top = sorted(ranks, key=lambda i: -ranks[i])[:k]
        best = max((ranks[i] for i in top), default=1) or 1
        out = []
        for i in top:
            r = rows[i]
            out.append(Hit(i, r["url"], r["title"], r["section"], r["kind"], r["text"], r["image_url"],
                           ranks[i] / (2 / 61 if mode == "hybrid" else 1 / 60), sims.get(i, 0.0), i in lex))
        return out
