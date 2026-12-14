"""Seed a SQLite DB from the bundled demo corpus and serve the API (for Task 2/3 demos and evals, no internet needed)."""
import asyncio, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import httpx, uvicorn
from kb.config import Settings
from kb.crawler import PoliteFetcher
from kb.api import create_app
from evaluation.corpus import transport

db = os.getenv("KB_DB_PATH", "data/demo.sqlite3")
port = int(os.getenv("PORT", "8000"))

try:
    response = httpx.get(f"http://127.0.0.1:{port}/health", timeout=1)
except httpx.RequestError:
    response = None

if response is not None and response.is_success:
    try:
        health = response.json()
    except ValueError:
        health = {}
    if health.get("status") == "ok" and health.get("version") == "1.0.0":
        print(
            f"Knowledge Brain is already running on port {port}. "
            "Stop its current process before reseeding the demo database.",
            file=sys.stderr,
        )
        raise SystemExit(1)

if os.path.exists(db):
    try:
        os.remove(db)
    except PermissionError as exc:
        raise SystemExit(
            f"Cannot replace {db}: another process is using it. "
            f"Stop the process using the database, then rerun seed_demo.py."
        ) from exc
s = Settings(sitemap_url="https://help.example.com/sitemap.xml", db_path=db, request_delay_s=0)
app = create_app(s, fetcher=PoliteFetcher(s, httpx.AsyncClient(transport=transport())))
asyncio.run(app.state.run_ingest(None))
print("seeded", app.state.state["last_report"], flush=True)
uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
