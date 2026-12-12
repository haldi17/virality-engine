"""What every stage gets (Ctx) and returns (StageResult)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ve.ai.protocol import AIRequest, AIResponse
from ve.ai.router import AI
from ve.core.config_model import Config
from ve.core.store import Store

Status = Literal["ok", "degraded", "pending", "failed"]


@dataclass
class StageResult:
    status: Status
    output: dict[str, Any] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    waiting: int = 0  # tasks still open in the queue


@dataclass
class Ctx:
    cfg: Config
    store: Store
    ai: AI
    run_id: str
    tenant_id: str
    brief: dict[str, Any]
    outputs: dict[str, dict[str, Any]]  # earlier stages' outputs by stage name
    services: dict[str, Any] = field(default_factory=dict)  # injectable: youtube, fetch_image

    def meta(self, stage: str) -> dict[str, Any]:
        return {"tenant_id": self.tenant_id, "run_id": self.run_id, "stage": stage}


@dataclass
class Asked:
    ok: dict[str, Any]           # request_id -> validated output
    pending: int
    failed: list[str]            # human-readable reasons
    responses: list[AIResponse]


def ask_all(ctx: Ctx, requests: list[AIRequest], stage: str) -> Asked:
    responses = ctx.ai.ask(requests, stage=stage)
    ok = {r.request_id: r.output for r in responses if r.status == "ok"}
    pending = sum(1 for r in responses if r.status == "pending")
    failed = [f"{q.task}: {r.status} {r.error or ''}".strip()
              for q, r in zip(requests, responses) if r.status in ("invalid", "error", "refused")]
    return Asked(ok=ok, pending=pending, failed=failed, responses=responses)


def pending_result(asked: Asked, what: str) -> StageResult:
    return StageResult(status="pending", waiting=asked.pending,
                       reasons=[f"{asked.pending} {what} task(s) waiting in the queue"])


def chunks(items: list[Any], n: int) -> list[list[Any]]:
    return [items[i:i + n] for i in range(0, len(items), max(1, n))]
