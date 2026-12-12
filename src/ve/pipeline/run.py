"""Run the stages in order for one brief. Resumable: a run stores its resolved config at
start and each finished stage's output; `resume` continues where it stopped (usually
because AI tasks were waiting in the queue)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ve.ai.router import AI
from ve.core.config import config_hash
from ve.core.config_model import Config
from ve.core.runlog import CostMeter, new_run_id
from ve.core.store import Store
from ve.pipeline.base import Ctx, StageResult
from ve.stages import s00_brief, s02_research, s03_dna, s04_ideas, s05_dedupe, s06_gates, s07_rank

STAGES: list[tuple[str, Callable[[Ctx], StageResult]]] = [
    ("s00_brief", s00_brief.run),
    ("s02_research", s02_research.run),
    ("s03_dna", s03_dna.run),
    ("s04_ideas", s04_ideas.run),
    ("s05_dedupe", s05_dedupe.run),
    ("s06_gates", s06_gates.run),
    ("s07_rank", s07_rank.run),
]
DONE = ("ok", "degraded")
NON_AUTHORIZED = {"s02_research", "s03_dna"}  # hold platform data: expire with it (docs/08)
RETENTION_S = 30 * 24 * 3600


def create_run(store: Store, cfg: Config, brief: dict[str, Any]) -> str:
    run_id = new_run_id()
    tenant = brief.get("tenant_id", "acc_owner")
    store.save_run(run_id, {
        "run_id": run_id, "tenant_id": tenant, "brief": brief, "status": "created",
        "config_hash": config_hash(cfg), "resolved_config": cfg.model_dump(mode="json"),
        "stages": [], "created_at": time.time(),
    })
    return run_id


def load_run(store: Store, run_id: str) -> dict[str, Any]:
    for r in store.runs(limit=100000):
        if r["run_id"] == run_id:
            return r
    raise KeyError(f"run not found: {run_id}")


def stage_output(store: Store, run: dict[str, Any], stage: str) -> dict[str, Any] | None:
    return store.get(run["tenant_id"], "stage_output", f"{run['run_id']}:{stage}")


def resume(store: Store, run_id: str, services: dict[str, Any] | None = None,
           backends: dict[str, Any] | None = None, until: str | None = None) -> dict[str, Any]:
    run = load_run(store, run_id)
    cfg = Config.model_validate(run["resolved_config"])  # the config frozen at run start
    meter = CostMeter(cfg.budget)
    ai = AI(cfg, store, meter=meter, backends=backends)
    outputs: dict[str, dict[str, Any]] = {}
    log: list[dict[str, Any]] = []
    status = "done"
    for name, fn in STAGES:
        saved = stage_output(store, run, name)
        if saved and saved["status"] in DONE:
            outputs[name] = saved["output"]
            log.append({"stage": name, "status": saved["status"], "reasons": saved["reasons"],
                        "cached": True})
            if until == name:
                status = "stopped"
                break
            continue
        ctx = Ctx(cfg=cfg, store=store, ai=ai, run_id=run_id, tenant_id=run["tenant_id"],
                  brief=run["brief"], outputs=outputs, services=services or {})
        started = time.monotonic()
        try:
            res = fn(ctx)
        except Exception as exc:  # noqa: BLE001 - a stage bug must not lose the run
            res = StageResult(status="failed", reasons=[f"{type(exc).__name__}: {exc}"])
        stage_log = meter.stage(name)
        reasons = res.reasons + [r for r in stage_log.reasons if r not in res.reasons]
        status_ = "degraded" if res.status == "ok" and stage_log.status == "degraded" else res.status
        store.put(run["tenant_id"], "stage_output", f"{run_id}:{name}", {
            "status": status_, "output": res.output, "reasons": reasons, "waiting": res.waiting,
            "seconds": round(time.monotonic() - started, 2), "usd_list": round(stage_log.usd, 4),
        }, expires_at=time.time() + RETENTION_S if name in NON_AUTHORIZED else None)
        log.append({"stage": name, "status": status_, "reasons": reasons, "waiting": res.waiting})
        if status_ in DONE:
            outputs[name] = res.output
            if until == name:
                status = "stopped"
                break
            continue
        status = "waiting" if status_ == "pending" else "failed"
        break
    run.update({"status": status, "stages": log, "updated_at": time.time(),
                "usd_list_total": round(meter.usd_list_total, 4)})
    store.save_run(run_id, run)
    return run
