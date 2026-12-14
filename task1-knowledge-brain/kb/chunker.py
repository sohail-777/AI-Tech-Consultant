"""Heading-aware chunking with a stable id so re-ingest is idempotent."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass
from .parser import Article

MAX_CHARS = 1100


@dataclass
class Chunk:
    id: str
    url: str
    title: str
    section: str
    kind: str  # article | image
    text: str
    image_url: str | None = None


def _cid(url: str, section: str, text: str, kind: str) -> str:
    return hashlib.sha1(f"{url}|{kind}|{section}|{text}".encode()).hexdigest()[:20]


def chunk_article(art: Article, max_chars: int = MAX_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    section = art.title
    paras: list[str] = []

    def flush():
        nonlocal paras
        if not paras:
            return
        buf: list[str] = []
        size = 0
        for p in paras:
            if size + len(p) > max_chars and buf:
                text = "\n".join(buf)
                chunks.append(Chunk(_cid(art.url, section, text, "article"), art.url, art.title, section, "article", text))
                buf = buf[-1:]  # one-paragraph overlap keeps prerequisites with the steps
                size = len(buf[0]) if buf else 0
            buf.append(p)
            size += len(p)
        text = "\n".join(buf)
        chunks.append(Chunk(_cid(art.url, section, text, "article"), art.url, art.title, section, "article", text))
        paras = []

    for b in art.blocks:
        if b.type == "heading":
            flush()
            section = b.text
        elif b.type in ("text", "list_item", "table"):
            paras.append(("- " if b.type == "list_item" else "") + b.text)
        elif b.type == "image":
            flush_pending = None  # images are emitted separately once described (see ingest)
    flush()
    return chunks
