from __future__ import annotations
import os
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .feasibility import KnowledgeBrainClient
from .pipeline import Pipeline
from .store import ApprovalRequired, Store


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class MeetingIn(BaseModel):
    transcript: str = Field(min_length=20, max_length=500_000)
    kind: str = Field(default="initial", pattern="^(initial|followup)$")
    meeting_date: str | None = None


class ReviewIn(BaseModel):
    reviewer: str = Field(min_length=2)
    reason: str = ""


class SendIn(BaseModel):
    to_client: str = Field(min_length=3)


def create_app(pipeline: Pipeline | None = None) -> FastAPI:
    if not pipeline:
        os.makedirs("data", exist_ok=True)
        pipeline = Pipeline(Store(os.getenv("SCOPE_DB", "data/scope.sqlite3")), KnowledgeBrainClient())
    store = pipeline.store
    app = FastAPI(title="Meeting to Scope API", version="1.0.0")

    @app.get("/health")
    def health():
        return {"status": "ok", "llm": "claude" if pipeline.llm.available else "offline-heuristic"}

    @app.post("/projects", status_code=201)
    def new_project(p: ProjectIn):
        return {"id": store.create_project(p.name)}

    @app.post("/projects/{pid}/meetings", status_code=201)
    async def meeting(pid: int, m: MeetingIn):
        try:
            n = await (pipeline.initial(pid, m.transcript, m.meeting_date) if m.kind == "initial" else pipeline.followup(pid, m.transcript, m.meeting_date))
        except PermissionError as e:
            raise HTTPException(409, str(e))
        return {"version": n, "status": "pending_review"}

    @app.get("/projects/{pid}/versions")
    def versions(pid: int):
        return store.versions(pid)

    @app.get("/projects/{pid}/versions/{n}")
    def version(pid: int, n: int):
        try:
            return store.get(pid, n)
        except KeyError:
            raise HTTPException(404, "version not found")

    @app.post("/projects/{pid}/versions/{n}/approve")
    def approve(pid: int, n: int, r: ReviewIn):
        store.approve(pid, n, r.reviewer); return store.get(pid, n)["status"]

    @app.post("/projects/{pid}/versions/{n}/reject")
    def reject(pid: int, n: int, r: ReviewIn):
        store.reject(pid, n, r.reviewer, r.reason); return {"status": "rejected"}

    @app.post("/projects/{pid}/versions/{n}/send")
    def send(pid: int, n: int, s: SendIn):
        try:
            return {"outbox_id": store.send(pid, n, s.to_client), "simulated": True}
        except ApprovalRequired as e:
            raise HTTPException(409, str(e))

    @app.get("/projects/{pid}/audit")
    def audit(pid: int):
        return store.audit_log(pid)

    @app.get("/samples/{mid}", include_in_schema=False)
    def sample(mid: str):
        names = {"A": "meeting_A_website_improvements", "B": "meeting_B_ecommerce_workflow", "C": "meeting_C_followup_to_A"}
        if mid not in names:
            raise HTTPException(404)
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse(open(os.path.join(os.path.dirname(__file__), "..", "transcripts", names[mid] + ".txt")).read())

    @app.get("/", include_in_schema=False)
    def ui():
        return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))

    return app
