from __future__ import annotations
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS manifest(
  url TEXT PRIMARY KEY, lastmod TEXT, content_hash TEXT,
  status TEXT NOT NULL DEFAULT 'pending',  -- pending|ok|failed|removed
  attempts INTEGER NOT NULL DEFAULT 0, error TEXT, active INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS articles(
  url TEXT PRIMARY KEY, title TEXT, category TEXT, folder TEXT, content_hash TEXT,
  lastmod TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS chunks(
  id TEXT PRIMARY KEY, url TEXT NOT NULL, title TEXT, section TEXT, kind TEXT NOT NULL DEFAULT 'article',
  text TEXT NOT NULL, image_url TEXT, embedding BLOB, active INTEGER NOT NULL DEFAULT 1,
  expires_at TEXT, version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS idx_chunks_url ON chunks(url);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, title, section, id UNINDEXED, tokenize='porter');
CREATE TABLE IF NOT EXISTS escalations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL, reason TEXT, evidence TEXT,
  status TEXT NOT NULL DEFAULT 'open', answer TEXT, expert TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  resolved_at TEXT);
CREATE TABLE IF NOT EXISTS eval_questions(id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT, source TEXT, escalation_id INTEGER);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT DEFAULT CURRENT_TIMESTAMP, finished_at TEXT,
  status TEXT, added INTEGER DEFAULT 0, updated INTEGER DEFAULT 0, removed INTEGER DEFAULT 0,
  failed INTEGER DEFAULT 0, unchanged INTEGER DEFAULT 0);
"""


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL") if path != ":memory:" else None
    conn.executescript(SCHEMA)
    return conn
