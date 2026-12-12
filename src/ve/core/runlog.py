"""Run records and the cost meter (budget guard counts API list price on every backend)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ve.ai.protocol import AIRequest, AIResponse
from ve.core.config_model import BudgetCfg


def new_run_id() -> str:
    return time.strftime("run_%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]


@dataclass
class StageLog:
    stage: str
    status: str = "ok"
    reasons: list[str] = field(default_factory=list)
    seconds: float = 0.0
    usd: float = 0.0
    model_calls: list[dict[str, Any]] = field(default_factory=list)


class CostMeter:
    def __init__(self, budget: BudgetCfg):
        self.budget = budget
        self.stages: dict[str, StageLog] = {}
        self.usd_list_total = 0.0
        self.usd_billed_total = 0.0

    def stage(self, name: str) -> StageLog:
        return self.stages.setdefault(name, StageLog(stage=name))

    def allows(self, stage: str) -> tuple[bool, str]:
        if self.usd_list_total >= self.budget.max_usd_per_run:
            return False, f"run budget reached (${self.usd_list_total:.2f} >= ${self.budget.max_usd_per_run})"
        cap = self.budget.max_usd_per_stage.get(stage)
        if cap is not None and self.stage(stage).usd >= cap:
            return False, f"stage {stage} budget reached (${self.stage(stage).usd:.2f} >= ${cap})"
        return True, ""

    def record(self, stage: str, req: AIRequest, resp: AIResponse) -> None:
        log = self.stage(stage)
        usd = resp.usd_list or 0.0
        if not resp.from_cache:
            log.usd += usd
            self.usd_list_total += usd
            self.usd_billed_total += resp.usd_billed or 0.0
        log.model_calls.append({
            "role": req.role, "model": resp.model or req.model, "prompt": req.prompt,
            "input_tokens": resp.usage.input, "output_tokens": resp.usage.output,
            "cache_read_tokens": resp.usage.cache_read, "cache_write_tokens": resp.usage.cache_write,
            "usd": 0.0 if resp.from_cache else usd, "stop_reason": resp.status,
            "served_by_fallback": False, "batched": False, "cached_response": resp.from_cache,
        })

    def mark(self, stage: str, status: str, reason: str) -> None:
        log = self.stage(stage)
        order = {"ok": 0, "degraded": 1, "failed": 2}
        if order[status] > order[log.status]:
            log.status = status
        log.reasons.append(reason)

    def stage_dicts(self) -> list[dict[str, Any]]:
        return [vars(s) for s in self.stages.values()]
