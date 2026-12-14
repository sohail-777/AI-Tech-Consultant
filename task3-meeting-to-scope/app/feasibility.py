"""Product Feasibility agent: asks the Knowledge Brain (Task 1) over HTTP only. A missing answer never proves a feature is absent."""
from __future__ import annotations
import asyncio, os, re, uuid
import httpx
from .models import Feasibility, Requirement

LIMIT = re.compile(r"\b(not (available|supported)|cannot|can't|no (built-in|native)|does not (support|include)|only (available|supports)|limited to|requires? (a )?(custom|plugin|developer)|not possible)\b", re.I)
POSITIVE = re.compile(r"\b(go to|click|enable|turn on|choose|select|open|set up|settings?|under|toggle|available)\b", re.I)


def classify_answer(answer: str) -> str:
    limited, positive = bool(LIMIT.search(answer)), bool(POSITIVE.search(answer))
    if limited and positive:
        return "existing_feature_with_limitation"
    if limited:
        return "potential_custom_development"
    return "existing_configuration"


class KnowledgeBrainClient:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 25.0, transport: httpx.AsyncBaseTransport | None = None):
        self.base = (base_url or os.getenv("KB_URL", "http://localhost:8000")).rstrip("/")
        self.headers = {"authorization": f"Bearer {token or os.getenv('KB_SERVICE_TOKEN')}"} if (token or os.getenv("KB_SERVICE_TOKEN")) else {}
        self.client = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def query(self, question: str, request_id: str) -> dict:
        r = await self.client.post(f"{self.base}/query", json={"question": question[:2000], "request_id": request_id}, headers={**self.headers, "x-request-id": request_id})
        r.raise_for_status()
        return r.json()


async def check(req: Requirement, kb: KnowledgeBrainClient, sem: asyncio.Semaphore) -> Feasibility:
    rid = uuid.uuid4().hex[:12]
    q = f"Does the product already support: {req.description}? Which settings apply and what are the limitations?"
    async with sem:
        for attempt in range(2):
            try:
                d = await kb.query(q, rid)
                break
            except (httpx.HTTPError, ValueError) as e:
                if attempt == 1:  # no guessing when the knowledge service is down
                    return Feasibility(classification="needs_clarification", kb_status="unavailable", note=f"Knowledge Brain unavailable ({type(e).__name__}); feasibility unverified.")
                await asyncio.sleep(0.3)
    if d.get("status") != "answered":
        return Feasibility(classification="needs_clarification", kb_status="insufficient_evidence", escalation_id=d.get("escalation_id"),
                           note="No documented answer found. This does NOT prove the feature is missing; a human expert was asked.")
    cls = classify_answer(d["answer"])
    return Feasibility(classification=cls, evidence_answer=d["answer"][:600], sources=[s["url"] for s in d.get("sources", [])][:3], kb_status="answered")


async def check_all(reqs: list[Requirement], kb: KnowledgeBrainClient) -> None:
    sem = asyncio.Semaphore(4)
    res = await asyncio.gather(*(check(r, kb, sem) for r in reqs))
    for r, f in zip(reqs, res):
        r.feasibility = f
        if f.classification == "needs_clarification":
            r.dependencies = sorted(set(r.dependencies + ["Product capability to be confirmed with expert"]))
