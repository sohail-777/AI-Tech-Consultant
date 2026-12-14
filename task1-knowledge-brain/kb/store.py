from __future__ import annotations
import sqlite3
from .chunker import Chunk
from .embeddings import HashingEmbedder, to_blob


class Store:
    def __init__(self, conn: sqlite3.Connection, embedder: HashingEmbedder | None = None):
        self.db = conn
        self.emb = embedder or HashingEmbedder()

    def replace_article_chunks(self, url: str, chunks: list[Chunk]):
        """Atomic + idempotent: old chunks for the URL are removed, new ones inserted (stable ids)."""
        with self.db:
            ids = [r["id"] for r in self.db.execute("SELECT id FROM chunks WHERE url=? AND kind!='expert'", (url,))]
            for i in ids:
                self.db.execute("DELETE FROM chunks_fts WHERE id=?", (i,))
            self.db.execute("DELETE FROM chunks WHERE url=? AND kind!='expert'", (url,))
            for c in chunks:
                self._insert(c)

    def _insert(self, c: Chunk, expires_at: str | None = None):
        emb = to_blob(self.emb.embed(f"{c.title}\n{c.section}\n{c.text}"))
        self.db.execute("INSERT OR REPLACE INTO chunks(id,url,title,section,kind,text,image_url,embedding,active,expires_at) VALUES(?,?,?,?,?,?,?,?,1,?)",
                        (c.id, c.url, c.title, c.section, c.kind, c.text, c.image_url, emb, expires_at))
        self.db.execute("DELETE FROM chunks_fts WHERE id=?", (c.id,))
        self.db.execute("INSERT INTO chunks_fts(text,title,section,id) VALUES(?,?,?,?)", (c.text, c.title, c.section, c.id))

    def add_expert_chunk(self, c: Chunk, expires_at: str | None):
        with self.db:
            self._insert(c, expires_at)

    def deactivate_url(self, url: str):
        with self.db:
            self.db.execute("UPDATE chunks SET active=0 WHERE url=?", (url,))
            self.db.execute("UPDATE articles SET active=0 WHERE url=?", (url,))
            for r in self.db.execute("SELECT id FROM chunks WHERE url=?", (url,)).fetchall():
                self.db.execute("DELETE FROM chunks_fts WHERE id=?", (r["id"],))

    def upsert_article(self, url, title, category, folder, content_hash, lastmod):
        with self.db:
            self.db.execute("""INSERT INTO articles(url,title,category,folder,content_hash,lastmod,active) VALUES(?,?,?,?,?,?,1)
              ON CONFLICT(url) DO UPDATE SET title=excluded.title,category=excluded.category,folder=excluded.folder,
              content_hash=excluded.content_hash,lastmod=excluded.lastmod,active=1,ingested_at=CURRENT_TIMESTAMP""",
                            (url, title, category, folder, content_hash, lastmod))
