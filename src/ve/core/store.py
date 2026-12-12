"""SQLite store: the AI task queue, the AI response cache, run records, and generic records.

One file (config `store.path`). Opened per call with a short-lived connection, so the
engine, the MCP server and the web server can share it as separate processes.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
  task_id      TEXT PRIMARY KEY,          -- = AIRequest.request_id
  batch        TEXT NOT NULL,
  run_id       TEXT,
  stage        TEXT,
  role         TEXT NOT NULL,
  prompt       TEXT NOT NULL,
  status       TEXT NOT NULL,             -- open | leased | answered | cancelled
  request_json TEXT NOT NULL,
  answer_json  TEXT,
  notes        TEXT,
  worker       TEXT,
  lease_until  REAL,
  rejections   INTEGER NOT NULL DEFAULT 0,
  last_errors  TEXT,
  created_at   REAL NOT NULL,
  answered_at  REAL
);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status, batch);
CREATE TABLE IF NOT EXISTS ai_responses (
  request_id   TEXT PRIMARY KEY,
  response_json TEXT NOT NULL,
  created_at   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  run_id       TEXT PRIMARY KEY,
  record_json  TEXT NOT NULL,
  updated_at   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
  tenant_id    TEXT NOT NULL,
  kind         TEXT NOT NULL,
  record_id    TEXT NOT NULL,
  record_json  TEXT NOT NULL,
  expires_at   REAL,                      -- non-authorized platform data: <= 30 days
  created_at   REAL NOT NULL,
  PRIMARY KEY (tenant_id, kind, record_id)
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA_SQL)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=30000")
        try:
            yield c
        finally:
            c.close()

    # ---- AI response cache -------------------------------------------------------------

    def cached_response(self, request_id: str) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute("SELECT response_json FROM ai_responses WHERE request_id=?",
                            (request_id,)).fetchone()
        return json.loads(row["response_json"]) if row else None

    def save_response(self, request_id: str, response: dict[str, Any]) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO ai_responses VALUES (?,?,?)",
                      (request_id, json.dumps(response, ensure_ascii=False), time.time()))

    # ---- runs --------------------------------------------------------------------------

    def save_run(self, run_id: str, record: dict[str, Any]) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?)",
                      (run_id, json.dumps(record, ensure_ascii=False), time.time()))

    def runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute("SELECT record_json FROM runs ORDER BY updated_at DESC LIMIT ?",
                             (limit,)).fetchall()
        return [json.loads(r["record_json"]) for r in rows]

    # ---- generic records with retention ------------------------------------------------

    def put(self, tenant_id: str, kind: str, record_id: str, record: dict[str, Any],
            expires_at: float | None = None) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO records VALUES (?,?,?,?,?,?)",
                      (tenant_id, kind, record_id, json.dumps(record, ensure_ascii=False),
                       expires_at, time.time()))

    def get(self, tenant_id: str, kind: str, record_id: str) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute("SELECT record_json FROM records WHERE tenant_id=? AND kind=? AND record_id=?",
                            (tenant_id, kind, record_id)).fetchone()
        return json.loads(row["record_json"]) if row else None

    def list_records(self, tenant_id: str, kind: str) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute("SELECT record_json FROM records WHERE tenant_id=? AND kind=? "
                             "ORDER BY created_at", (tenant_id, kind)).fetchall()
        return [json.loads(r["record_json"]) for r in rows]

    def purge_expired(self, now: float | None = None) -> int:
        """Delete records past expires_at (platform retention rules, docs/08). Records of
        kind 'file' also delete the file they point to (e.g. downloaded thumbnails)."""
        t = now if now is not None else time.time()
        with self.conn() as c:
            for row in c.execute("SELECT record_json FROM records WHERE kind='file' AND "
                                 "expires_at IS NOT NULL AND expires_at <= ?", (t,)).fetchall():
                Path(json.loads(row["record_json"])["path"]).unlink(missing_ok=True)
            cur = c.execute("DELETE FROM records WHERE expires_at IS NOT NULL AND expires_at <= ?", (t,))
            return cur.rowcount
