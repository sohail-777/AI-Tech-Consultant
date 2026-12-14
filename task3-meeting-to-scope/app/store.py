"""Versioned, auditable storage. Only APPROVED versions can be sent; baselines are always approved versions."""
from __future__ import annotations
import json, sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created TEXT);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, n INTEGER NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL, payload TEXT NOT NULL, created TEXT, approved_by TEXT, approved_at TEXT, UNIQUE(project_id,n));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, version INTEGER, action TEXT, actor TEXT, ts TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, version INTEGER, ts TEXT, to_client TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS transcripts(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, meeting_id TEXT, meeting_date TEXT, raw TEXT);
"""


class ApprovalRequired(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def audit(self, pid, version, action, actor, detail=""):
        with self.db:
            self.db.execute("INSERT INTO audit(project_id,version,action,actor,ts,detail) VALUES(?,?,?,?,?,?)", (pid, version, action, actor, now(), detail))

    def create_project(self, name: str) -> int:
        with self.db:
            pid = self.db.execute("INSERT INTO projects(name,created) VALUES(?,?)", (name, now())).lastrowid
        self.audit(pid, None, "project_created", "system", name)
        return pid

    def save_transcript(self, pid, meeting_id, date, raw):
        with self.db:
            self.db.execute("INSERT INTO transcripts(project_id,meeting_id,meeting_date,raw) VALUES(?,?,?,?)", (pid, meeting_id, date, raw))

    def add_version(self, pid: int, kind: str, payload: dict) -> int:
        n = (self.db.execute("SELECT COALESCE(MAX(n),0) m FROM versions WHERE project_id=?", (pid,)).fetchone()["m"]) + 1
        with self.db:
            self.db.execute("INSERT INTO versions(project_id,n,kind,status,payload,created) VALUES(?,?,?,?,?,?)", (pid, n, kind, "pending_review", json.dumps(payload), now()))
        self.audit(pid, n, "version_created", "agent", kind)
        return n

    def get(self, pid: int, n: int) -> dict:
        r = self.db.execute("SELECT * FROM versions WHERE project_id=? AND n=?", (pid, n)).fetchone()
        if not r:
            raise KeyError((pid, n))
        d = dict(r); d["payload"] = json.loads(d["payload"]); return d

    def latest_approved(self, pid: int) -> dict | None:
        r = self.db.execute("SELECT n FROM versions WHERE project_id=? AND status IN ('approved','sent') ORDER BY n DESC LIMIT 1", (pid,)).fetchone()
        return self.get(pid, r["n"]) if r else None

    def approve(self, pid: int, n: int, reviewer: str):
        with self.db:
            self.db.execute("UPDATE versions SET status='approved',approved_by=?,approved_at=? WHERE project_id=? AND n=? AND status='pending_review'", (reviewer, now(), pid, n))
            self.db.execute("UPDATE versions SET status='superseded' WHERE project_id=? AND n<? AND status='approved'", (pid, n))
        self.audit(pid, n, "approved", reviewer)

    def reject(self, pid: int, n: int, reviewer: str, reason: str):
        with self.db:
            self.db.execute("UPDATE versions SET status='rejected' WHERE project_id=? AND n=? AND status='pending_review'", (pid, n))
        self.audit(pid, n, "rejected", reviewer, reason)

    def send(self, pid: int, n: int, to_client: str) -> int:
        v = self.get(pid, n)
        if v["status"] != "approved":
            self.audit(pid, n, "send_blocked", "system", f"status={v['status']}")
            raise ApprovalRequired(f"version {n} is '{v['status']}'; a human must approve it before it can be sent")
        with self.db:
            oid = self.db.execute("INSERT INTO outbox(project_id,version,ts,to_client,body) VALUES(?,?,?,?,?)", (pid, n, now(), to_client, v["payload"]["proposal_md"])).lastrowid
            self.db.execute("UPDATE versions SET status='sent' WHERE project_id=? AND n=?", (pid, n))
        self.audit(pid, n, "sent_simulated", v["approved_by"] or "?", to_client)
        return oid

    def versions(self, pid: int) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT n,kind,status,created,approved_by,approved_at FROM versions WHERE project_id=? ORDER BY n", (pid,))]

    def audit_log(self, pid: int) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM audit WHERE project_id=? ORDER BY id", (pid,))]
