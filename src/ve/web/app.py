"""Web server: dashboard page + REST API over the same task queue as the MCP server.

    ve serve            -> http://127.0.0.1:8765
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from ve.ai.queue import TaskQueue
from ve.core.config import ROOT, config_hash, resolve
from ve.core.config_model import Config
from ve.core.store import Store

STATIC = Path(__file__).parent / "static"


class ClaimBody(BaseModel):
    worker: str = "web"
    n: int = 1
    batch: str | None = None
    role: str | None = None


class AnswerBody(BaseModel):
    output: Any
    notes: str = ""
    worker: str = "web"


class ReleaseBody(BaseModel):
    reason: str = ""


def create_app(cfg: Config | None = None, store: Store | None = None) -> FastAPI:
    cfg = cfg or resolve()
    store = store or Store(ROOT / cfg.store.path)
    queue = TaskQueue(store, cfg.ai.queue.lease_s)
    app = FastAPI(title="Virality Engine", version="0.1.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        s = queue.status()
        s["backend"] = cfg.ai.backend
        s["config_hash"] = config_hash(cfg)
        return s

    @app.get("/api/tasks")
    def tasks(status: str | None = None, batch: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        return queue.list(status=status, batch=batch, limit=min(limit, 1000))

    @app.get("/api/tasks/{task_id}")
    def task(task_id: str) -> dict[str, Any]:
        t = queue.get(task_id)
        if not t:
            raise HTTPException(404, "task not found")
        cached = store.cached_response(task_id)
        t["cost"] = ({k: cached.get(k) for k in ("usage", "usd_list", "usd_billed", "model", "backend")}
                     if cached else None)
        return t

    @app.get("/api/tasks/{task_id}/images/{index}")
    def image(task_id: str, index: int) -> FileResponse:
        p = queue.image_path(task_id, index)
        if not p:
            raise HTTPException(404, "image not found")
        return FileResponse(p)

    @app.post("/api/tasks/claim")
    def claim(body: ClaimBody) -> list[dict[str, Any]]:
        return queue.claim(worker=body.worker, n=min(max(body.n, 1), 20), batch=body.batch, role=body.role)

    @app.post("/api/tasks/{task_id}/answer")
    def answer(task_id: str, body: AnswerBody) -> dict[str, Any]:
        return queue.submit(task_id, body.output, worker=body.worker, notes=body.notes)

    @app.post("/api/tasks/{task_id}/release")
    def release(task_id: str, body: ReleaseBody) -> dict[str, Any]:
        return {"released": queue.release(task_id, body.reason)}

    @app.get("/api/runs")
    def runs() -> list[dict[str, Any]]:
        return store.runs()

    @app.get("/api/config")
    def config() -> dict[str, Any]:
        return {"hash": config_hash(cfg), "config": cfg.model_dump(mode="json")}

    return app
