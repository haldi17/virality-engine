"""Direct backends without network: the CLI (recorded output shapes) and the API (fake SDK objects)."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from ve.ai.backends.anthropic_api import params_for, response_from_message
from ve.ai.backends.claude_cli import ClaudeCliBackend, build_command, parse_result, resolve_binary
from ve.ai.backends.replay import ReplayBackend
from ve.ai.protocol import AIRequest, AIResponse, Usage, list_price
from ve.core.config_model import CliCfg, Price

PRICES = {"claude-opus-5-5": Price(input=4.0, output=20.0, cache_read=0.2, cache_write=5.0)}
SCHEMA = {"type": "object", "properties": {"winner": {"enum": ["A", "B"]}}, "required": ["winner"]}


def req(images=None) -> AIRequest:
    return AIRequest(role="judge", task="t", prompt="system/ping@1", system="be strict", user="A or B?",
                     images=images or [], output_schema=SCHEMA, model="claude-opus-5-5",
                     effort="low").with_id()


# Shape recorded from a real `claude -p --output-format json --json-schema` run (2026-12-12).
CLI_OK = {"type": "result", "subtype": "success", "is_error": False, "stop_reason": "tool_use",
          "total_cost_usd": 0.013356, "result": "{\"winner\":\"B\"}",
          "structured_output": {"winner": "B"},
          "usage": {"input_tokens": 2, "cache_creation_input_tokens": 1241,
                    "cache_read_input_tokens": 0, "output_tokens": 171},
          "modelUsage": {"claude-opus-5-5": {"costUSD": 0.013356}}}


def test_list_price():
    assert list_price(Usage(input=1_000_000), "claude-opus-5-5", PRICES) == pytest.approx(4.0)
    assert list_price(Usage(input=10), "unknown", PRICES) is None


def test_cli_parse_ok():
    r = req()
    resp = parse_result(r, json.dumps(CLI_OK), PRICES, 2.7)
    assert resp.status == "ok" and resp.output == {"winner": "B"}
    assert resp.usd_billed == 0.0 and resp.usd_list == pytest.approx(0.013356)
    assert resp.usage.cache_write == 1241 and resp.model == "claude-opus-5-5"


def test_cli_parse_limit_error_sets_retry():
    out = dict(CLI_OK, is_error=True, result="Claude usage limit reached", api_error_status=429)
    resp = parse_result(req(), json.dumps(out), PRICES, 1.0)
    assert resp.status == "error" and resp.retry_after_s


def test_cli_parse_refusal_and_garbage():
    assert parse_result(req(), json.dumps(dict(CLI_OK, stop_reason="refusal")), PRICES, 1).status == "refused"
    assert parse_result(req(), "not json", PRICES, 1).status == "error"
    no_struct = dict(CLI_OK, structured_output=None, result="hello")
    assert parse_result(req(), json.dumps(no_struct), PRICES, 1).status == "invalid"


def test_cli_command_without_and_with_images(tmp_path):
    sysf = tmp_path / "s.txt"
    cmd = build_command("claude.exe", req(), sysf)
    assert cmd[cmd.index("--tools") + 1] == "" and "--json-schema" in cmd
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    img = tmp_path / "thumb.png"
    img.write_bytes(b"\x89PNG")
    cmd = build_command("claude.exe", req([str(img)]), sysf)
    assert cmd[cmd.index("--tools") + 1] == "Read" and str(tmp_path.resolve()) in cmd


def test_cli_backend_with_fake_runner(monkeypatch):
    calls = []

    def runner(cmd, **kw):
        calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(CLI_OK), stderr="")

    b = ClaudeCliBackend(CliCfg(), PRICES, runner=runner)
    b._binary = "claude.exe"
    [resp] = b.submit([req()])
    assert resp.status == "ok" and calls[0][1]["input"] == "A or B?"


def test_resolve_binary_reads_npm_cmd_wrapper(tmp_path, monkeypatch):
    exe = tmp_path / "node_modules" / "x" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    cmdf = tmp_path / "claude.cmd"
    cmdf.write_text('"%dp0%\\node_modules\\x\\claude.exe"   %*\r\n', encoding="utf-8")
    monkeypatch.setattr("shutil.which", lambda _: str(cmdf))
    assert resolve_binary("claude") == str(exe)


def fake_msg(stop="end_turn", text='{"winner":"A"}'):
    return SimpleNamespace(model="claude-opus-5-5", stop_reason=stop, stop_details=None,
                           content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=100, output_tokens=50,
                                                 cache_read_input_tokens=1000, cache_creation_input_tokens=0))


def test_api_params_follow_current_api(tmp_path):
    img = tmp_path / "c.png"
    img.write_bytes(b"\x89PNG")
    p = params_for(req([str(img)]))
    assert p["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert p["output_config"]["effort"] == "low"
    assert "thinking" not in p and "temperature" not in p  # Opus 5.5: adaptive always, no sampling params
    assert p["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert [b["type"] for b in p["messages"][0]["content"]] == ["image", "text"]


def test_api_response_mapping():
    r = req()
    ok = response_from_message(r, fake_msg(), PRICES, 1.0)
    assert ok.status == "ok" and ok.output == {"winner": "A"}
    assert ok.usd_list == pytest.approx((100 * 4 + 50 * 20 + 1000 * 0.2) / 1e6)
    batch = response_from_message(r, fake_msg(), PRICES, None, batch=True)
    assert batch.usd_billed == pytest.approx(ok.usd_billed / 2)
    assert response_from_message(r, fake_msg(stop="refusal"), PRICES, 1).status == "refused"
    assert response_from_message(r, fake_msg(stop="max_tokens"), PRICES, 1).status == "invalid"
    assert response_from_message(r, fake_msg(text="nope"), PRICES, 1).status == "invalid"


def test_replay_backend(tmp_path):
    r = req()
    rb = ReplayBackend(tmp_path)
    assert rb.submit([r])[0].status == "error"
    rb.record(AIResponse(request_id=r.request_id, backend="claude_cli", status="ok", output={"winner": "A"}))
    got = rb.submit([r])[0]
    assert got.status == "ok" and got.backend == "replay"
