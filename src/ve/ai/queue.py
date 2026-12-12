"""The Agent Work Protocol: a task queue that workers pull from.

The engine enqueues AIRequests. Workers (a Claude Code session over MCP on the
subscription, the web page, an API worker, a CLI worker) claim tasks, answer them, and
the queue validates every answer against the task's output_schema before accepting it.
A rejected answer returns the exact errors so the worker can fix and resubmit.

This module is the single implementation; the MCP server and the web API are thin
wrappers around it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ve.ai.protocol import AIRequest, AIResponse
from ve.core.schemas import schema_errors
from ve.core.store import Store

MAX_REJECTIONS = 3  # after this many invalid answers the task is shown as stuck


def batch_of(req: AIRequest) -> str:
    run = str(req.meta.get("run_id") or "adhoc")
    stage = str(req.meta.get("stage") or req.task.split(".")[0] or "misc")
    return f"{run}/{stage}"


class TaskQueue:
    def __init__(self, store: Store, lease_s: float = 900):
        self.store = store
        self.lease_s = lease_s

    # ---- engine side -------------------------------------------------------------------

    def enqueue(self, req: AIRequest) -> None:
        with self.store.conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO tasks (task_id,batch,run_id,stage,role,prompt,status,"
                "request_json,created_at) VALUES (?,?,?,?,?,?,'open',?,?)",
                (req.request_id, batch_of(req), req.meta.get("run_id"), req.meta.get("stage"),
                 req.role, req.prompt, req.model_dump_json(), time.time()),
            )

    def response_for(self, req: AIRequest) -> AIResponse:
        with self.store.conn() as c:
            row = c.execute("SELECT status, answer_json, notes, worker, rejections, last_errors "
                            "FROM tasks WHERE task_id=?", (req.request_id,)).fetchone()
        if row is None or row["status"] in ("open", "leased"):
            err = None
            if row is not None and row["rejections"]:
                err = f"{row['rejections']} answer(s) rejected; last: {row['last_errors']}"
            return AIResponse(request_id=req.request_id, backend="queue", status="pending",
                              usd_billed=0.0, usd_list=None, error=err)
        if row["status"] == "cancelled":
            return AIResponse(request_id=req.request_id, backend="queue", status="error",
                              error="task cancelled")
        return AIResponse(request_id=req.request_id, backend="queue", model=row["worker"],
                          status="ok", output=json.loads(row["answer_json"]), raw_text=row["notes"],
                          usd_billed=0.0, usd_list=None)

    # ---- worker side -------------------------------------------------------------------

    def claim(self, worker: str, n: int = 1, batch: str | None = None,
              role: str | None = None) -> list[dict[str, Any]]:
        """Lease up to n open tasks (or tasks whose lease ran out). Returns full requests."""
        now = time.time()
        where = ["(status='open' OR (status='leased' AND lease_until < ?))"]
        args: list[Any] = [now]
        if batch:
            where.append("batch=?")
            args.append(batch)
        if role:
            where.append("role=?")
            args.append(role)
        with self.store.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute(f"SELECT task_id, request_json FROM tasks WHERE {' AND '.join(where)} "
                             "ORDER BY created_at LIMIT ?", (*args, max(1, n))).fetchall()
            for r in rows:
                c.execute("UPDATE tasks SET status='leased', worker=?, lease_until=? WHERE task_id=?",
                          (worker, now + self.lease_s, r["task_id"]))
            c.execute("COMMIT")
        return [self._public(json.loads(r["request_json"])) for r in rows]

    @staticmethod
    def _public(req: dict[str, Any]) -> dict[str, Any]:
        return {
            "task_id": req["request_id"],
            "role": req["role"],
            "task": req["task"],
            "prompt": req["prompt"],
            "instructions": req["system"],
            "input": req["user"],
            "image_count": len(req.get("images") or []),
            "output_schema": req["output_schema"],
        }

    def submit(self, task_id: str, output: Any, worker: str, notes: str = "") -> dict[str, Any]:
        """Validate and store an answer. Returns {"accepted": bool, "errors": [...]}."""
        with self.store.conn() as c:
            row = c.execute("SELECT status, request_json FROM tasks WHERE task_id=?",
                            (task_id,)).fetchone()
            if row is None:
                return {"accepted": False, "errors": [f"unknown task_id {task_id}"]}
            if row["status"] == "answered":
                return {"accepted": False, "errors": ["task already answered"]}
            if row["status"] == "cancelled":
                return {"accepted": False, "errors": ["task cancelled"]}
            req = json.loads(row["request_json"])
            errs = schema_errors(req["output_schema"], output)
            if errs:
                c.execute("UPDATE tasks SET rejections=rejections+1, last_errors=? WHERE task_id=?",
                          (json.dumps(errs[:10], ensure_ascii=False), task_id))
                return {"accepted": False, "errors": errs[:20],
                        "hint": "fix the output so it matches output_schema and submit again"}
            c.execute("UPDATE tasks SET status='answered', answer_json=?, notes=?, worker=?, "
                      "answered_at=?, lease_until=NULL WHERE task_id=?",
                      (json.dumps(output, ensure_ascii=False), notes, worker, time.time(), task_id))
        return {"accepted": True, "errors": []}

    def release(self, task_id: str, reason: str = "") -> bool:
        with self.store.conn() as c:
            cur = c.execute("UPDATE tasks SET status='open', worker=NULL, lease_until=NULL, notes=? "
                            "WHERE task_id=? AND status='leased'", (reason, task_id))
            return cur.rowcount > 0

    def cancel_batch(self, batch: str) -> int:
        with self.store.conn() as c:
            cur = c.execute("UPDATE tasks SET status='cancelled' WHERE batch=? AND status IN "
                            "('open','leased')", (batch,))
            return cur.rowcount

    # ---- views (web page, MCP status) --------------------------------------------------

    def status(self) -> dict[str, Any]:
        now = time.time()
        with self.store.conn() as c:
            rows = c.execute(
                "SELECT batch, "
                "SUM(status='open' OR (status='leased' AND lease_until < ?)) AS open, "
                "SUM(status='leased' AND lease_until >= ?) AS leased, "
                "SUM(status='answered') AS answered, SUM(status='cancelled') AS cancelled, "
                "SUM(rejections >= ? AND status!='answered') AS stuck, "
                "COUNT(*) AS total, MAX(created_at) AS last "
                "FROM tasks GROUP BY batch ORDER BY last DESC", (now, now, MAX_REJECTIONS)
            ).fetchall()
        batches = [dict(r) for r in rows]
        totals = {k: sum(int(b[k] or 0) for b in batches)
                  for k in ("open", "leased", "answered", "cancelled", "stuck", "total")}
        return {"totals": totals, "batches": batches}

    def list(self, status: str | None = None, batch: str | None = None,
             limit: int = 200) -> list[dict[str, Any]]:
        where, args = [], []
        if status:
            where.append("status=?")
            args.append(status)
        if batch:
            where.append("batch=?")
            args.append(batch)
        sql = ("SELECT task_id, batch, stage, role, prompt, status, worker, rejections, "
               "created_at, answered_at FROM tasks")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC LIMIT ?"
        with self.store.conn() as c:
            return [dict(r) for r in c.execute(sql, (*args, limit)).fetchall()]

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self.store.conn() as c:
            row = c.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["request"] = json.loads(d.pop("request_json"))
        d["answer"] = json.loads(d["answer_json"]) if d.get("answer_json") else None
        d.pop("answer_json", None)
        d["last_errors"] = json.loads(d["last_errors"]) if d.get("last_errors") else None
        return d

    def image_path(self, task_id: str, index: int) -> Path | None:
        t = self.get(task_id)
        if not t:
            return None
        images = t["request"].get("images") or []
        if not 0 <= index < len(images):
            return None
        p = Path(images[index])
        return p if p.exists() else None


class QueueBackend:
    """Router backend: enqueue, then optionally wait for workers to answer."""

    name = "queue"

    def __init__(self, queue: TaskQueue, wait_s: float = 0, poll_s: float = 2.0):
        self.queue = queue
        self.wait_s = wait_s
        self.poll_s = poll_s

    def submit(self, requests: list[AIRequest]) -> list[AIResponse]:
        for r in requests:
            self.queue.enqueue(r)
        deadline = time.monotonic() + self.wait_s
        while True:
            out = [self.queue.response_for(r) for r in requests]
            if all(o.status != "pending" for o in out) or time.monotonic() >= deadline:
                return out
            time.sleep(self.poll_s)
