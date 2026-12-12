"""Subscription backend: answers each AIRequest with a headless `claude -p` call.

Command (per request):
    claude -p --output-format json --json-schema <schema> --model <id> --effort <e>
           --system-prompt-file <tmp> --tools "" --no-session-persistence
           --strict-mcp-config --setting-sources ""
The user text goes on stdin. With images: --tools Read --allowedTools Read --add-dir <dirs>,
and the image paths are listed at the end of the user text.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ve.ai.protocol import AIRequest, AIResponse, Usage, list_price
from ve.core.config_model import CliCfg, Price

LIMIT_WORDS = ("usage limit", "rate limit", "rate_limit", "overloaded", "429", "529")
DEFAULT_RETRY_AFTER_S = 300.0


def resolve_binary(binary: str) -> str:
    """Find the real executable. On Windows npm installs a .cmd wrapper that mangles JSON
    arguments; call the claude.exe it points at instead."""
    found = shutil.which(binary)
    if not found:
        raise FileNotFoundError(f"claude CLI not found on PATH: {binary!r}")
    path = Path(found)
    if path.suffix.lower() == ".cmd":
        text = path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'"%dp0%\\([^"]+?\.exe)"', text)
        if m:
            exe = path.parent / m.group(1)
            if exe.exists():
                return str(exe)
    return str(path)


def build_command(binary: str, req: AIRequest, system_file: Path) -> list[str]:
    cmd = [
        binary, "-p",
        "--output-format", "json",
        "--json-schema", json.dumps(req.output_schema, separators=(",", ":")),
        "--model", req.model,
        "--effort", req.effort,
        "--system-prompt-file", str(system_file),
        "--no-session-persistence",
        "--strict-mcp-config",
        "--setting-sources", "",
    ]
    if req.images:
        dirs = sorted({str(Path(p).resolve().parent) for p in req.images})
        cmd += ["--tools", "Read", "--allowedTools", "Read", "--add-dir", *dirs]
    else:
        cmd += ["--tools", ""]
    return cmd


def user_text(req: AIRequest) -> str:
    if not req.images:
        return req.user
    listing = "\n".join(f"- {Path(p).resolve()}" for p in req.images)
    return (
        f"{req.user}\n\nImages for this task (open each one with the Read tool, look at it, "
        f"then answer):\n{listing}"
    )


def parse_result(req: AIRequest, stdout: str, prices: dict[str, Price], latency: float) -> AIResponse:
    base: dict[str, Any] = {"request_id": req.request_id, "backend": "claude_cli", "latency_s": latency}
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return AIResponse(**base, status="error", error=f"CLI output is not JSON: {stdout[:300]!r}")

    model_usage = data.get("modelUsage") or {}
    model = next(iter(model_usage), None) or req.model
    u = data.get("usage") or {}
    usage = Usage(
        input=int(u.get("input_tokens") or 0),
        output=int(u.get("output_tokens") or 0),
        cache_read=int(u.get("cache_read_input_tokens") or 0),
        cache_write=int(u.get("cache_creation_input_tokens") or 0),
    )
    cli_cost = data.get("total_cost_usd")
    usd_list = float(cli_cost) if cli_cost is not None else list_price(usage, model, prices)
    base.update(model=model, usage=usage, usd_billed=0.0, usd_list=usd_list,
                raw_text=data.get("result"))

    if data.get("is_error"):
        text = str(data.get("result") or data.get("subtype") or "CLI error")
        status_code = data.get("api_error_status")
        limited = status_code in (429, 529) or any(w in text.lower() for w in LIMIT_WORDS)
        return AIResponse(**base, status="error", error=text[:500],
                          retry_after_s=DEFAULT_RETRY_AFTER_S if limited else None)
    if data.get("stop_reason") == "refusal":
        return AIResponse(**base, status="refused", error="model declined (refusal)")

    output = data.get("structured_output")
    if output is None and isinstance(data.get("result"), str):
        try:
            output = json.loads(data["result"])
        except json.JSONDecodeError:
            return AIResponse(**base, status="invalid", error="no structured_output and result is not JSON")
    return AIResponse(**base, status="ok", output=output)


class ClaudeCliBackend:
    name = "claude_cli"

    def __init__(self, cfg: CliCfg, prices: dict[str, Price], runner: Any = subprocess.run):
        self.cfg = cfg
        self.prices = prices
        self._runner = runner  # injectable for tests
        self._binary: str | None = None

    @property
    def binary(self) -> str:
        if self._binary is None:
            self._binary = resolve_binary(self.cfg.binary)
        return self._binary

    def _one(self, req: AIRequest) -> AIResponse:
        with tempfile.TemporaryDirectory(prefix="ve_cli_") as tmp:
            sys_file = Path(tmp) / "system.txt"
            sys_file.write_text(req.system, encoding="utf-8")
            try:
                cmd = build_command(self.binary, req, sys_file)
            except FileNotFoundError as exc:
                return AIResponse(request_id=req.request_id, backend="claude_cli",
                                  status="error", error=str(exc))
            start = time.monotonic()
            try:
                proc = self._runner(
                    cmd, input=user_text(req), capture_output=True, text=True,
                    encoding="utf-8", timeout=self.cfg.timeout_s, cwd=tmp,
                )
            except subprocess.TimeoutExpired:
                return AIResponse(request_id=req.request_id, backend="claude_cli", status="error",
                                  error=f"timeout after {self.cfg.timeout_s}s")
            latency = time.monotonic() - start
            if proc.returncode != 0 and not proc.stdout.strip():
                err = (proc.stderr or "").strip()[:500]
                limited = any(w in err.lower() for w in LIMIT_WORDS)
                return AIResponse(request_id=req.request_id, backend="claude_cli", status="error",
                                  error=f"exit {proc.returncode}: {err}", latency_s=latency,
                                  retry_after_s=DEFAULT_RETRY_AFTER_S if limited else None)
            return parse_result(req, proc.stdout, self.prices, latency)

    def submit(self, requests: list[AIRequest]) -> list[AIResponse]:
        if not requests:
            return []
        with ThreadPoolExecutor(max_workers=self.cfg.max_parallel) as pool:
            return list(pool.map(self._one, requests))
