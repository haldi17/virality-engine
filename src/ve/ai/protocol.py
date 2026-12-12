"""The AI backends protocol (docs/11-ai-backends.md).

One AIRequest -> one AIResponse, whatever answered it (a worker on the task queue, the
subscription CLI, the API, or a recorded replay). Stage code only sees this module.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from ve.core.config_model import Price

BackendName = Literal["queue", "claude_cli", "anthropic_api", "replay"]
Status = Literal["ok", "refused", "invalid", "error", "pending"]


class Usage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0


class AIRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = ""
    role: str
    task: str
    prompt: str  # "<stage>/<name>@<version>"
    system: str
    user: str
    images: list[str] = Field(default_factory=list)
    output_schema: dict[str, Any]
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    max_tokens: int = 16000
    meta: dict[str, Any] = Field(default_factory=dict)  # not hashed

    def with_id(self) -> AIRequest:
        return self.model_copy(update={"request_id": request_id(self)})


class AIResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    backend: BackendName
    model: str | None = None
    status: Status
    output: Any = None
    raw_text: str | None = None
    usage: Usage = Field(default_factory=Usage)
    usd_billed: float | None = 0.0
    usd_list: float | None = None
    latency_s: float | None = None
    error: str | None = None
    retry_after_s: float | None = None
    attempts: int = 1
    from_cache: bool = False


def _image_digest(path: str) -> str:
    p = Path(path)
    if not p.exists():
        return f"missing:{path}"
    return hashlib.sha256(p.read_bytes()).hexdigest()


def request_id(req: AIRequest) -> str:
    """sha256 over everything that changes the answer. Images count by content, not path."""
    payload = {
        "role": req.role,
        "task": req.task,
        "prompt": req.prompt,
        "system": req.system,
        "user": req.user,
        "images": [_image_digest(p) for p in req.images],
        "output_schema": req.output_schema,
        "model": req.model,
        "effort": req.effort,
        "max_tokens": req.max_tokens,
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def list_price(usage: Usage, model: str | None, prices: dict[str, Price]) -> float | None:
    """What these tokens cost at API list price. None when the model has no price entry."""
    if not model or model not in prices:
        return None
    p = prices[model]
    return (
        usage.input * p.input
        + usage.output * p.output
        + usage.cache_read * p.cache_read
        + usage.cache_write * p.cache_write
    ) / 1_000_000


class Backend(Protocol):
    name: BackendName

    def submit(self, requests: list[AIRequest]) -> list[AIResponse]:
        """Answer each request. Order of the result matches the input. Never raises for a
        single failed call: it returns status error/refused/pending instead."""
        ...
