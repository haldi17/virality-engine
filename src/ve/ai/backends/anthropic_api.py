"""API backend (official `anthropic` SDK). Off until the owner adds credentials
(`ant auth login` on a dev machine, or ANTHROPIC_API_KEY on a server) and sets
`ai.backend: anthropic_api`.

Per docs/06-ai-layer.md: claude-opus-5-5, adaptive thinking (always on; we omit `thinking`),
explicit effort, structured outputs via output_config.format, prompt caching on the stable
system prefix, streaming for long outputs, server-side refusal fallbacks on live calls,
Message Batches for lab jobs (batches reject `fallbacks`).
"""

from __future__ import annotations

import base64
import mimetypes
import time
from pathlib import Path
from typing import Any

from ve.ai.protocol import AIRequest, AIResponse, Usage, list_price
from ve.core.config_model import Price

FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _content(req: AIRequest) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for path in req.images:
        media = mimetypes.guess_type(path)[0] or "image/png"
        data = base64.standard_b64encode(Path(path).read_bytes()).decode("ascii")
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": data}})
    blocks.append({"type": "text", "text": req.user})
    return blocks


def params_for(req: AIRequest) -> dict[str, Any]:
    """Messages API params (shared by live calls and batches)."""
    return {
        "model": req.model,
        "max_tokens": req.max_tokens,
        "system": [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": _content(req)}],
        "output_config": {
            "effort": req.effort,
            "format": {"type": "json_schema", "schema": req.output_schema},
        },
    }


def _usage(u: Any) -> Usage:
    return Usage(
        input=int(getattr(u, "input_tokens", 0) or 0),
        output=int(getattr(u, "output_tokens", 0) or 0),
        cache_read=int(getattr(u, "cache_read_input_tokens", 0) or 0),
        cache_write=int(getattr(u, "cache_creation_input_tokens", 0) or 0),
    )


def response_from_message(req: AIRequest, msg: Any, prices: dict[str, Price],
                          latency: float | None, batch: bool = False) -> AIResponse:
    import json

    usage = _usage(msg.usage)
    usd = list_price(usage, msg.model, prices)
    if usd is not None and batch:
        usd *= 0.5  # batches bill at 50%
    base: dict[str, Any] = {"request_id": req.request_id, "backend": "anthropic_api",
                            "model": msg.model, "usage": usage, "usd_billed": usd,
                            "usd_list": usd, "latency_s": latency}
    if msg.stop_reason == "refusal":
        details = getattr(msg, "stop_details", None)
        cat = getattr(details, "category", None) if details else None
        return AIResponse(**base, status="refused", error=f"refusal ({cat})")
    if msg.stop_reason == "max_tokens":
        return AIResponse(**base, status="invalid", error="hit max_tokens; answer cut off")
    text = next((b.text for b in msg.content if getattr(b, "type", None) == "text"), "")
    try:
        return AIResponse(**base, status="ok", output=json.loads(text), raw_text=text)
    except json.JSONDecodeError:
        return AIResponse(**base, status="invalid", raw_text=text, error="answer is not JSON")


class AnthropicApiBackend:
    name = "anthropic_api"

    def __init__(self, prices: dict[str, Price], fallbacks: bool = True, client: Any = None):
        self.prices = prices
        self.fallbacks = fallbacks
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic  # optional dependency: pip install -e .[api]

            self._client = anthropic.Anthropic()
        return self._client

    def _one(self, req: AIRequest) -> AIResponse:
        import anthropic

        start = time.monotonic()
        try:
            if self.fallbacks:
                with self.client.beta.messages.stream(
                    betas=[FALLBACK_BETA], fallbacks="default", **params_for(req)
                ) as stream:
                    msg = stream.get_final_message()
            else:
                with self.client.messages.stream(**params_for(req)) as stream:
                    msg = stream.get_final_message()
        except anthropic.RateLimitError as exc:
            return AIResponse(request_id=req.request_id, backend="anthropic_api", status="error",
                              error=f"rate limited: {exc}", retry_after_s=60.0)
        except anthropic.APIStatusError as exc:
            return AIResponse(request_id=req.request_id, backend="anthropic_api", status="error",
                              error=f"API {exc.status_code}: {exc.message}")
        except anthropic.APIConnectionError as exc:
            return AIResponse(request_id=req.request_id, backend="anthropic_api", status="error",
                              error=f"connection: {exc}")
        return response_from_message(req, msg, self.prices, time.monotonic() - start)

    def submit(self, requests: list[AIRequest]) -> list[AIResponse]:
        return [self._one(r) for r in requests]

    # ---- lab jobs: Message Batches (50% cost, asynchronous) ----------------------------

    def submit_batch(self, requests: list[AIRequest]) -> str:
        batch = self.client.messages.batches.create(
            requests=[{"custom_id": r.request_id[:64], "params": params_for(r)} for r in requests]
        )
        return str(batch.id)

    def collect_batch(self, batch_id: str, requests: list[AIRequest]) -> list[AIResponse] | None:
        """None while the batch is still running. Results are keyed by custom_id."""
        if self.client.messages.batches.retrieve(batch_id).processing_status != "ended":
            return None
        by_id = {r.request_id[:64]: r for r in requests}
        got: dict[str, AIResponse] = {}
        for res in self.client.messages.batches.results(batch_id):
            req = by_id.get(res.custom_id)
            if req is None:
                continue
            if res.result.type == "succeeded":
                got[req.request_id] = response_from_message(req, res.result.message, self.prices,
                                                            None, batch=True)
            else:
                got[req.request_id] = AIResponse(request_id=req.request_id, backend="anthropic_api",
                                                 status="error", error=f"batch: {res.result.type}")
        return [got.get(r.request_id) or AIResponse(request_id=r.request_id, backend="anthropic_api",
                                                    status="error", error="missing from batch")
                for r in requests]
