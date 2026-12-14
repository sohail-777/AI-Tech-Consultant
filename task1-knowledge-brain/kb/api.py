from __future__ import annotations
import asyncio
import uuid
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import db as dbmod
from .config import Settings, get_settings
from .crawler import PoliteFetcher
from .ingest import Ingestor
from .models import EscalationCreate, EscalationResolve, QueryRequest, QueryResponse
from .qa import QAService
from .retrieval import Retriever
from .store import Store

VERSION = "1.0.0"


def create_app(settings: Settings | None = None, fetcher: PoliteFetcher | None = None, start_scheduler: bool = False) -> FastAPI:
    s = settings or get_settings()
    conn = dbmod.connect(s.db_path)
    store = Store(conn)
    qa = QAService(s, store, Retriever(conn))
    state = {"running": False, "last_report": None}

    async def scheduled():
        while True:
            from datetime import datetime, timedelta, timezone
            now = datetime.now(timezone.utc)
            nxt = now.replace(hour=s.ingest_hour_utc, minute=0, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
            await asyncio.sleep((nxt - now).total_seconds())
            await run_ingest(None)

    async def run_ingest(limit):
        if state["running"]:
            return
        state["running"] = True
        f = fetcher or PoliteFetcher(s)
        try:
            state["last_report"] = (await Ingestor(s, store, f, qa.llm).run(limit)).dict()
        finally:
            state["running"] = False
            if fetcher is None:
                await f.aclose()

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(scheduled()) if start_scheduler else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Knowledge Brain API", version=VERSION, lifespan=lifespan,
                  description="Shared knowledge service. Query with citations, ingest/refresh, and human escalations.")
    app.state.qa, app.state.store, app.state.run_ingest, app.state.state = qa, store, run_ingest, state

    def auth(authorization: str | None = Header(default=None)):
        if s.service_token and authorization != f"Bearer {s.service_token}":
            raise HTTPException(401, "invalid or missing bearer token")

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        resp = await call_next(request)
        resp.headers["x-request-id"] = rid
        return resp

    @app.exception_handler(Exception)
    async def boom(request, exc):
        return JSONResponse({"error": "internal_error", "detail": str(exc)[:200]}, status_code=500)

    @app.get("/health")
    def health():
        n = conn.execute("SELECT COUNT(*) c FROM chunks WHERE active=1").fetchone()["c"]
        return {"status": "ok", "version": VERSION, "active_chunks": n, "llm": "claude" if qa.llm.available else "offline-fallback"}

    @app.post("/query", response_model=QueryResponse, dependencies=[Depends(auth)])
    async def query(req: QueryRequest, request: Request):
        req.request_id = req.request_id or request.headers.get("x-request-id")
        try:
            return await asyncio.wait_for(qa.query(req), timeout=45)
        except asyncio.TimeoutError:
            raise HTTPException(504, "query timed out")

    @app.post("/ingestion/run", status_code=202, dependencies=[Depends(auth)])
    async def ingestion_run(bg: BackgroundTasks, limit: int | None = None):
        if state["running"]:
            raise HTTPException(409, "ingestion already running")
        bg.add_task(run_ingest, limit)
        return {"accepted": True}

    @app.get("/ingestion/status", dependencies=[Depends(auth)])
    def ingestion_status():
        counts = {r["status"]: r["c"] for r in conn.execute("SELECT status, COUNT(*) c FROM manifest GROUP BY status")}
        last = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return {"running": state["running"], "manifest": counts, "last_run": dict(last) if last else None, "last_report": state["last_report"]}

    @app.post("/escalations", status_code=201, dependencies=[Depends(auth)])
    def esc_create(body: EscalationCreate):
        return {"id": qa.create_escalation(body.question, body.reason)}

    @app.get("/escalations", dependencies=[Depends(auth)])
    def esc_list(status: str = "open"):
        return [dict(r) for r in conn.execute("SELECT * FROM escalations WHERE status=? ORDER BY id", (status,))]

    @app.post("/escalations/{esc_id}/resolve", dependencies=[Depends(auth)])
    def esc_resolve(esc_id: int, body: EscalationResolve):
        try:
            return qa.resolve(esc_id, body)
        except KeyError:
            raise HTTPException(404, "escalation not found")

    @app.get("/", include_in_schema=False)
    def ui():
        return FileResponse(__file__.replace("api.py", "static/chat.html"))

    return app
