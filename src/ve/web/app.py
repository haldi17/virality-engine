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


class LabelBody(BaseModel):
    idea_id: str
    kind: str  # pick | reject | rescue
    reason: str = ""
    by: str = "owner"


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

    @app.get("/runs", response_class=HTMLResponse)
    def runs_page() -> str:
        return (STATIC / "runs.html").read_text(encoding="utf-8")

    @app.get("/api/runs")
    def runs() -> list[dict[str, Any]]:
        return [{k: r.get(k) for k in ("run_id", "status", "config_hash", "created_at", "updated_at",
                                       "stages", "usd_list_total")} | {"topic": r["brief"].get("topic")}
                for r in store.runs()]

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str) -> dict[str, Any]:
        from ve.pipeline.run import STAGES, load_run, stage_output
        try:
            run = load_run(store, run_id)
        except KeyError:
            raise HTTPException(404, "run not found") from None
        run.pop("resolved_config", None)
        run["outputs"] = {name: stage_output(store, run, name) for name, _ in STAGES}
        run["labels"] = [l for l in store.list_records(run["tenant_id"], "label")
                         if l.get("run_id") == run_id]
        return run

    @app.post("/api/runs/{run_id}/labels")
    def add_label(run_id: str, body: LabelBody) -> dict[str, Any]:
        import time

        from ve.pipeline.run import load_run
        if body.kind not in ("pick", "reject", "rescue"):
            raise HTTPException(400, "kind must be pick, reject or rescue")
        run = load_run(store, run_id)
        rec = {"run_id": run_id, "kind": body.kind, "subject_id": body.idea_id,
               "reason": body.reason, "by": body.by, "at": time.time()}
        store.put(run["tenant_id"], "label", f"{run_id}:{body.idea_id}:{body.kind}", rec)
        return {"saved": True}

    @app.get("/api/config")
    def config() -> dict[str, Any]:
        return {"hash": config_hash(cfg), "config": cfg.model_dump(mode="json")}

    return app
