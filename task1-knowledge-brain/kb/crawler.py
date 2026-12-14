"""Polite, resumable fetching: rate limit, bounded concurrency, exponential backoff, robots.txt."""
from __future__ import annotations
import asyncio
import random
from dataclasses import dataclass
from urllib import robotparser
from urllib.parse import urlparse, urldefrag
from xml.etree import ElementTree as ET

import httpx

from .config import Settings

NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class PermanentFetchError(Exception):
    pass


class TemporaryFetchError(Exception):
    pass


@dataclass
class SitemapEntry:
    url: str
    lastmod: str | None = None


def parse_sitemap(xml_text: str) -> tuple[list[SitemapEntry], list[str]]:
    """Return (page entries, nested sitemap urls). Validates + de-duplicates URLs."""
    root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    entries: dict[str, SitemapEntry] = {}
    nested: list[str] = []
    tag = root.tag.split("}")[-1]
    for node in root:
        loc = node.findtext("s:loc", namespaces=NS) or node.findtext("loc")
        if not loc:
            continue
        loc = urldefrag(loc.strip())[0]
        p = urlparse(loc)
        if p.scheme not in ("http", "https") or not p.netloc:
            continue
        lastmod = node.findtext("s:lastmod", namespaces=NS) or node.findtext("lastmod")
        if tag == "sitemapindex":
            nested.append(loc)
        elif loc not in entries:
            entries[loc] = SitemapEntry(loc, lastmod.strip() if lastmod else None)
    return list(entries.values()), nested


class PoliteFetcher:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        self.s = settings
        self.client = client or httpx.AsyncClient(
            headers={"User-Agent": settings.user_agent}, timeout=settings.timeout_s, follow_redirects=True)
        self._sem = asyncio.Semaphore(settings.max_concurrency)
        self._rate_lock = asyncio.Lock()
        self._robots: dict[str, robotparser.RobotFileParser] = {}
        self.sleep = asyncio.sleep  # injectable for tests

    async def aclose(self):
        await self.client.aclose()

    async def _rate_limit(self):
        async with self._rate_lock:
            await self.sleep(self.s.request_delay_s)

    async def allowed(self, url: str) -> bool:
        if not self.s.respect_robots:
            return True
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = robotparser.RobotFileParser()
            try:
                r = await self.client.get(base + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except httpx.HTTPError:
                rp.parse([])  # unreachable robots.txt: proceed politely (rate-limited)
            self._robots[base] = rp
        return self._robots[base].can_fetch(self.s.user_agent, url)

    async def get(self, url: str, *, binary: bool = False) -> httpx.Response:
        if not await self.allowed(url):
            raise PermanentFetchError(f"blocked by robots.txt: {url}")
        last: Exception | None = None
        for attempt in range(1, self.s.max_attempts + 1):
            async with self._sem:
                await self._rate_limit()
                try:
                    r = await self.client.get(url)
                    if r.status_code in RETRY_STATUS:
                        last = TemporaryFetchError(f"HTTP {r.status_code}")
                        ra = r.headers.get("retry-after")
                        if ra and ra.isdigit():
                            await self.sleep(min(int(ra), 60))
                    elif r.status_code >= 400:
                        raise PermanentFetchError(f"HTTP {r.status_code}")  # never retried
                    else:
                        return r
                except (httpx.TransportError, httpx.TimeoutException) as e:
                    last = TemporaryFetchError(str(e))
            if attempt < self.s.max_attempts:
                await self.sleep(min(2 ** attempt + random.random(), 60))  # exponential backoff + jitter
        raise TemporaryFetchError(f"gave up after {self.s.max_attempts} attempts: {last}")

    async def load_sitemap(self, url: str, depth: int = 0) -> list[SitemapEntry]:
        r = await self.get(url)
        entries, nested = parse_sitemap(r.text)
        if depth < 2:
            for n in nested:
                entries += await self.load_sitemap(n, depth + 1)
        seen: dict[str, SitemapEntry] = {}
        for e in entries:
            seen.setdefault(e.url, e)
        return list(seen.values())
