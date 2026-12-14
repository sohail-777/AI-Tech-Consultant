from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    context: str | None = Field(default=None, max_length=4000, description="Optional extra context (e.g. email thread). Treated as untrusted data.")
    top_k: int = Field(default=6, ge=1, le=20)
    request_id: str | None = None


class Source(BaseModel):
    title: str
    url: str
    section: str | None = None
    relevance: float = Field(ge=0, le=1)
    image_urls: list[str] = []
    kind: Literal["article", "image", "expert"] = "article"


class QueryResponse(BaseModel):
    answer: str
    status: Literal["answered", "insufficient_evidence"]
    sources: list[Source]
    confidence: float = Field(ge=0, le=1, description="Retrieval-based evidence strength (NOT a calibrated probability).")
    needs_human: bool
    escalation_id: int | None = None
    request_id: str | None = None
    model: str | None = None


class EscalationCreate(BaseModel):
    question: str = Field(min_length=3)
    reason: str = "manual"


class EscalationResolve(BaseModel):
    answer: str = Field(min_length=3)
    expert: str = "expert"
    review_status: Literal["approved", "rejected"] = "approved"
    expires_at: str | None = Field(default=None, description="ISO date; after this the expert record stops being retrieved.")
    supporting_url: str | None = None
