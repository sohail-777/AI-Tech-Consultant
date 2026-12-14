"""HTML -> normalized article (blocks keep screenshot <-> surrounding text relationship)."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, field
from urllib.parse import urljoin
from bs4 import BeautifulSoup, Tag

NOISE = ["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "iframe"]
MAIN_SELECTORS = ["article", "main", "#article-body", ".article-body", "#content", ".content", "body"]


@dataclass
class Block:
    type: str  # heading | text | list_item | table | image
    text: str = ""
    level: int = 0
    src: str | None = None
    alt: str | None = None
    context: str = ""  # nearest preceding text (for images)


@dataclass
class Article:
    url: str
    title: str
    category: str | None
    folder: str | None
    blocks: list[Block] = field(default_factory=list)

    @property
    def content_hash(self) -> str:
        h = hashlib.sha256()
        for b in self.blocks:
            h.update(f"{b.type}|{b.level}|{b.text}|{b.src}".encode())
        return h.hexdigest()


def _table_text(t: Tag) -> str:
    rows = [[c.get_text(" ", strip=True) for c in r.find_all(["th", "td"])] for r in t.find_all("tr")]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ""
    header, body = rows[0], rows[1:]
    if not body:
        return " | ".join(header)
    # keep the header with every row so each row is self-describing
    return "\n".join("; ".join(f"{h}: {v}" for h, v in zip(header, r)) for r in body)


def parse_article(url: str, html: str) -> Article:
    soup = BeautifulSoup(html, "lxml")
    crumbs = [a.get_text(strip=True) for a in soup.select(".breadcrumb a, .breadcrumbs a, nav[aria-label=breadcrumb] a")]
    crumbs = [c for c in crumbs if c.lower() not in ("home", "support", "solution center")]
    for sel in NOISE:
        for t in soup.find_all(sel):
            t.decompose()
    h1 = soup.find("h1")
    title = (h1.get_text(strip=True) if h1 else (soup.title.get_text(strip=True) if soup.title else url))
    root = next((soup.select_one(s) for s in MAIN_SELECTORS if soup.select_one(s)), soup)
    art = Article(url, title, crumbs[0] if crumbs else None, crumbs[1] if len(crumbs) > 1 else None)
    last_text = ""
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "table", "img", "pre"]):
        if el.name == "li" and el.find_parent("table"):
            continue
        if el.name == "p" and el.find_parent("table"):
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            txt = el.get_text(" ", strip=True)
            if txt and not (el.name == "h1" and txt == title):
                art.blocks.append(Block("heading", txt, int(el.name[1])))
                last_text = txt
        elif el.name == "table":
            txt = _table_text(el)
            if txt:
                art.blocks.append(Block("table", txt))
                last_text = txt[:200]
        elif el.name == "img":
            src = el.get("src") or el.get("data-src")
            if src and not src.startswith("data:"):
                art.blocks.append(Block("image", "", src=urljoin(url, src), alt=(el.get("alt") or "").strip(), context=last_text))
        else:
            txt = el.get_text(" ", strip=True)
            if txt:
                art.blocks.append(Block("list_item" if el.name == "li" else "text", txt))
                last_text = txt
    return art
