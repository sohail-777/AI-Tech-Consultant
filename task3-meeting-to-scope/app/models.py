from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

Status = Literal["confirmed", "unclear", "disputed"]
Priority = Literal["must", "should", "optional"]
FeasibilityClass = Literal["existing_configuration", "existing_feature_with_limitation", "potential_custom_development", "needs_clarification"]


class SourceRef(BaseModel):
    meeting_id: str
    timestamp: str
    speaker: str
    quote: str


class Feasibility(BaseModel):
    classification: FeasibilityClass
    evidence_answer: str = ""
    sources: list[str] = []
    kb_status: str = "n/a"
    escalation_id: int | None = None
    note: str = ""


class Requirement(BaseModel):
    id: str
    description: str
    topic: str
    attributes: list[str] = []
    refs: list[SourceRef]
    status: Status = "confirmed"
    priority: Priority = "should"
    origin: Literal["explicit", "inferred"] = "explicit"
    feasibility: Feasibility | None = None
    acceptance_criteria: list[str] = []
    dependencies: list[str] = []
    estimate_status: Literal["not_estimated", "estimated", "needs_review"] = "not_estimated"
    removed: bool = False


class Facts(BaseModel):
    deadline: str | None = None
    deadline_ref: SourceRef | None = None
    budget: str | None = None
    budget_ref: SourceRef | None = None
    problems: list[str] = []
    client_responsibilities: list[str] = []
    open_questions: list[str] = []
    success_criteria: list[str] = []


class Removal(BaseModel):
    topic: str
    description: str
    attributes: list[str] = []
    ref: SourceRef


class Analysis(BaseModel):
    meeting_ids: list[str]
    requirements: list[Requirement]
    removals: list[Removal] = []
    facts: Facts
    verified: bool = True
    unverified_quotes: list[str] = []


class TaskEstimate(BaseModel):
    requirement_id: str
    task: str
    low: float
    likely: float
    high: float
    assumptions: list[str] = []
    expected: float = 0


class Estimate(BaseModel):
    tasks: list[TaskEstimate]
    total_low: float
    total_likely: float
    total_high: float
    total_expected: float
    risk_buffer_pct: float
    hourly_rate: float
    currency: str
    indicative_price_expected: float
    notes: list[str] = []


class Change(BaseModel):
    kind: Literal["added", "modified", "removed", "unchanged", "out_of_scope", "conflict"]
    requirement_id: str
    summary: str
    detail: str = ""
    needs_quote: bool = False


class ChangeReport(BaseModel):
    baseline_version: int
    changes: list[Change]
    fact_changes: list[str] = []
    hours_before: float = 0
    hours_after: float = 0
