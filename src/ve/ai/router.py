"""The one entry point stages use for AI: build requests from prompts + roles, answer them
through the configured backend, validate, cache, meter.

    ai = AI(cfg, store)
    req = ai.build("s07/pairwise_judge@1", task="s07.pairwise", values={...}, meta={...})
    [resp] = ai.ask([req], stage="s07_rank")
    if resp.status == "ok": use resp.output     # validated against the prompt's schema
    elif resp.status == "pending": stage pauses  # workers haven't answered yet
    else: stage runs its rule fallback and marks itself degraded
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ve.ai import prompts
from ve.ai.protocol import AIRequest, AIResponse, Backend
from ve.ai.queue import QueueBackend, TaskQueue
from ve.core.config_model import Config
from ve.core.runlog import CostMeter
from ve.core.schemas import schema_errors
from ve.core.store import Store

ROOT = Path(__file__).resolve().parents[3]


class RoleError(ValueError):
    pass


def make_backend(name: str, cfg: Config, store: Store) -> Backend:
    if name == "queue":
        return QueueBackend(TaskQueue(store, cfg.ai.queue.lease_s), cfg.ai.queue.wait_s,
                            cfg.ai.queue.poll_s)
    if name == "claude_cli":
        from ve.ai.backends.claude_cli import ClaudeCliBackend
        return ClaudeCliBackend(cfg.ai.cli, cfg.ai.prices)
    if name == "anthropic_api":
        from ve.ai.backends.anthropic_api import AnthropicApiBackend
        return AnthropicApiBackend(cfg.ai.prices, fallbacks=cfg.ai.api.fallbacks)
    if name == "replay":
        from ve.ai.backends.replay import ReplayBackend
        return ReplayBackend(ROOT / cfg.ai.replay_dir)
    raise ValueError(f"unknown backend {name}")


class AI:
    def __init__(self, cfg: Config, store: Store, meter: CostMeter | None = None,
                 backends: dict[str, Backend] | None = None,
                 prompt_dir: Path = prompts.PROMPT_DIR):
        self.cfg = cfg
        self.store = store
        self.meter = meter or CostMeter(cfg.budget)
        self._backends: dict[str, Backend] = dict(backends or {})
        self.prompt_dir = prompt_dir

    def backend_for(self, role: str) -> Backend:
        name = self.cfg.ai.role_backends.get(role, self.cfg.ai.backend)
        if name not in self._backends:
            self._backends[name] = make_backend(name, self.cfg, self.store)
        return self._backends[name]

    def build(self, prompt_id: str, task: str, values: dict[str, Any],
              images: list[str] | None = None, role: str | None = None,
              meta: dict[str, Any] | None = None) -> AIRequest:
        p = prompts.load(prompt_id, self.prompt_dir)
        role = role or p.role
        rm = self.cfg.models.get(role)
        if rm is None or not rm.model:
            raise RoleError(f"role {role!r} has no model in config `models:`")
        return AIRequest(
            role=role, task=task, prompt=prompt_id, system=p.system,
            user=p.render_user(**values), images=[str(i) for i in images or []],
            output_schema=p.output_schema, model=rm.model, effort=rm.effort,
            max_tokens=rm.max_tokens, meta=meta or {},
        ).with_id()

    def ask(self, requests: list[AIRequest], stage: str) -> list[AIResponse]:
        results: dict[str, AIResponse] = {}
        todo: list[AIRequest] = []
        for req in requests:
            if self.cfg.ai.cache:
                hit = self.store.cached_response(req.request_id)
                if hit and hit.get("status") == "ok":
                    resp = AIResponse.model_validate(hit).model_copy(update={"from_cache": True})
                    results[req.request_id] = resp
                    self.meter.record(stage, req, resp)
                    continue
            todo.append(req)

        allowed, why = self.meter.allows(stage)
        if not allowed and todo:
            self.meter.mark(stage, "degraded", why)
            for req in todo:
                results[req.request_id] = AIResponse(request_id=req.request_id,
                                                     backend=self.cfg.ai.backend, status="error",
                                                     error=why)
            todo = []

        by_backend: dict[str, list[AIRequest]] = {}
        for req in todo:
            by_backend.setdefault(self.cfg.ai.role_backends.get(req.role, self.cfg.ai.backend), []).append(req)
        for reqs in by_backend.values():
            backend = self.backend_for(reqs[0].role)
            for req, resp in zip(reqs, backend.submit(reqs)):
                resp = self._check(req, resp, backend)
                results[req.request_id] = resp
                self.meter.record(stage, req, resp)
                if resp.status == "ok" and self.cfg.ai.cache:
                    self.store.save_response(req.request_id, resp.model_dump(mode="json"))
                elif resp.status in ("invalid", "error", "refused"):
                    self.meter.mark(stage, "degraded", f"{req.prompt}: {resp.status} {resp.error or ''}".strip())
        return [results[r.request_id] for r in requests]

    def _check(self, req: AIRequest, resp: AIResponse, backend: Backend) -> AIResponse:
        """Validate every answer ourselves; direct backends get repair retries."""
        attempts = 1
        while resp.status == "ok":
            errs = schema_errors(req.output_schema, resp.output)
            if not errs:
                return resp.model_copy(update={"attempts": attempts})
            if backend.name == "queue" or attempts > self.cfg.ai.repair_retries:
                return resp.model_copy(update={"status": "invalid", "attempts": attempts,
                                               "error": "; ".join(errs[:5])})
            attempts += 1
            repair = req.model_copy(update={
                "user": f"{req.user}\n\nYour previous answer did not match the required format. "
                        f"Errors:\n- " + "\n- ".join(errs[:10]) + "\nAnswer again in the right format.",
            }).with_id()
            prev_usd = resp.usd_list or 0.0
            resp = backend.submit([repair])[0]
            resp = resp.model_copy(update={"request_id": req.request_id,
                                           "usd_list": (resp.usd_list or 0.0) + prev_usd})
        return resp.model_copy(update={"attempts": attempts})
