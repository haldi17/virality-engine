"""The Agent Work Protocol: queue, router, MCP server, web API, machine worker."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from ve.ai.protocol import AIRequest, AIResponse, Usage
from ve.ai.queue import QueueBackend, TaskQueue
from ve.ai.router import AI
from ve.ai.worker import run_worker
from ve.core.runlog import CostMeter

PHRASE = "hook first then payoff"
GOOD = {"ok": True, "echo": PHRASE, "word_count": 4}


def ping(ai: AI, phrase: str = PHRASE) -> AIRequest:
    return ai.build("system/ping@1", task="system.ping", values={"phrase": phrase},
                    meta={"run_id": "t", "stage": "system"})


def test_request_id_is_stable_and_content_based(cfg, store):
    ai = AI(cfg, store)
    a, b = ping(ai), ping(ai)
    assert a.request_id == b.request_id and len(a.request_id) == 64
    assert ping(ai, "other words").request_id != a.request_id
    moved = a.model_copy(update={"meta": {"run_id": "x"}}).with_id()
    assert moved.request_id == a.request_id  # meta does not change the answer


def test_queue_roundtrip_with_rejection(cfg, store):
    ai = AI(cfg, store)
    req = ping(ai)
    [r1] = ai.ask([req], stage="system")
    assert r1.status == "pending"

    q = TaskQueue(store)
    [task] = q.claim(worker="w1")
    assert task["task_id"] == req.request_id and "Phrase:" in task["input"]
    assert q.claim(worker="w2") == []  # leased: nobody else gets it

    bad = q.submit(task["task_id"], {"ok": True, "echo": PHRASE}, worker="w1")
    assert not bad["accepted"] and any("word_count" in e for e in bad["errors"])
    assert q.get(task["task_id"])["rejections"] == 1

    assert q.submit(task["task_id"], GOOD, worker="w1")["accepted"]
    assert not q.submit(task["task_id"], GOOD, worker="w1")["accepted"]  # only once

    [r2] = ai.ask([req], stage="system")
    assert r2.status == "ok" and r2.output == GOOD and r2.backend == "queue"
    [r3] = AI(cfg, store).ask([req], stage="system")
    assert r3.from_cache  # stored answer reused, no new work


def test_lease_expires_and_release(store, cfg):
    ai = AI(cfg, store)
    req = ping(ai)
    ai.ask([req], stage="system")
    q = TaskQueue(store, lease_s=0.01)
    assert len(q.claim(worker="slow")) == 1
    time.sleep(0.05)
    assert len(q.claim(worker="fast")) == 1  # lease ran out
    assert q.release(req.request_id, "cannot answer honestly")
    assert q.get(req.request_id)["status"] == "open"


def test_queue_backend_waits_for_answer(store, cfg):
    ai = AI(cfg, store)
    req = ping(ai)
    q = TaskQueue(store)
    q.enqueue(req)
    q.claim(worker="w")
    q.submit(req.request_id, GOOD, worker="w")
    [resp] = QueueBackend(q, wait_s=1, poll_s=0.01).submit([req])
    assert resp.status == "ok"


def test_cancelled_batch(store, cfg):
    ai = AI(cfg, store)
    req = ping(ai)
    ai.ask([req], stage="system")
    q = TaskQueue(store)
    assert q.cancel_batch("t/system") == 1
    [resp] = AI(cfg, store).ask([req], stage="system")
    assert resp.status == "error"


class FakeBackend:
    """A direct backend that returns scripted answers (stands in for CLI/API)."""

    name = "claude_cli"

    def __init__(self, outputs, usd=0.01):
        self.outputs = list(outputs)
        self.calls: list[AIRequest] = []
        self.usd = usd

    def submit(self, requests):
        out = []
        for r in requests:
            self.calls.append(r)
            o = self.outputs.pop(0)
            if isinstance(o, AIResponse):
                out.append(o.model_copy(update={"request_id": r.request_id}))
            else:
                out.append(AIResponse(request_id=r.request_id, backend="claude_cli", status="ok",
                                      output=o, usage=Usage(input=10, output=5), usd_list=self.usd,
                                      usd_billed=0.0, model=r.model))
        return out


def test_repair_retry_then_ok(cfg, store):
    cfg = cfg.model_copy(update={"ai": cfg.ai.model_copy(update={"backend": "claude_cli"})})
    fake = FakeBackend([{"ok": True}, GOOD])
    ai = AI(cfg, store, backends={"claude_cli": fake})
    [resp] = ai.ask([ping(ai)], stage="system")
    assert resp.status == "ok" and resp.attempts == 2
    assert "did not match the required format" in fake.calls[1].user
    assert resp.usd_list == pytest.approx(0.02)  # both attempts counted


def test_invalid_after_retries_marks_stage_degraded(cfg, store):
    cfg = cfg.model_copy(update={"ai": cfg.ai.model_copy(update={"backend": "claude_cli"})})
    ai = AI(cfg, store, backends={"claude_cli": FakeBackend([{"ok": True}, {"ok": True}])})
    [resp] = ai.ask([ping(ai)], stage="system")
    assert resp.status == "invalid"
    assert ai.meter.stage("system").status == "degraded"


def test_budget_guard_refuses_new_calls(cfg, store):
    cfg = cfg.model_copy(update={
        "ai": cfg.ai.model_copy(update={"backend": "claude_cli", "cache": False}),
        "budget": cfg.budget.model_copy(update={"max_usd_per_run": 0.015}),
    })
    fake = FakeBackend([GOOD, GOOD, GOOD], usd=0.01)
    ai = AI(cfg, store, meter=CostMeter(cfg.budget), backends={"claude_cli": fake})
    assert ai.ask([ping(ai, "a b")], stage="s")[0].status in ("ok", "invalid")
    assert ai.ask([ping(ai, "c d")], stage="s")[0].status in ("ok", "invalid")
    [third] = ai.ask([ping(ai, "e f")], stage="s")
    assert third.status == "error" and "budget" in third.error
    assert len(fake.calls) == 2
    assert ai.meter.stage("s").status == "degraded"


def test_machine_worker_answers_queue(cfg, store):
    ai = AI(cfg, store)
    req = ping(ai)
    ai.ask([req], stage="system")
    result = run_worker(TaskQueue(store), FakeBackend([GOOD]), worker="worker:fake")
    assert result == {"accepted": 1, "rejected": 0, "failed": 0}
    assert AI(cfg, store).ask([req], stage="system")[0].status == "ok"


def test_web_api_answer_flow(cfg, store):
    from ve.web.app import create_app
    ai = AI(cfg, store)
    req = ping(ai)
    ai.ask([req], stage="system")
    client = TestClient(create_app(cfg, store))
    assert client.get("/").status_code == 200
    st = client.get("/api/status").json()
    assert st["totals"]["open"] == 1 and st["backend"] == "queue"
    [t] = client.post("/api/tasks/claim", json={"worker": "web"}).json()
    r = client.post(f"/api/tasks/{t['task_id']}/answer", json={"output": {"ok": False}}).json()
    assert not r["accepted"]
    r = client.post(f"/api/tasks/{t['task_id']}/answer", json={"output": GOOD}).json()
    assert r["accepted"]
    detail = client.get(f"/api/tasks/{t['task_id']}").json()
    assert detail["status"] == "answered" and detail["answer"] == GOOD
    assert client.get("/api/tasks/nope").status_code == 404


def test_mcp_server_tools(cfg, store):
    from ve.mcp_server import build_server
    ai = AI(cfg, store)
    req = ping(ai)
    ai.ask([req], stage="system")
    server = build_server(TaskQueue(store))

    async def flow():
        names = {t.name for t in await server.list_tools()}
        assert names == {"ve_status", "ve_claim", "ve_task_images", "ve_submit", "ve_release"}
        claimed = await server.call_tool("ve_claim", {"n": 1, "worker": "mcp-test"})
        text = json.dumps(claimed, default=str)
        assert req.request_id in text
        res = await server.call_tool("ve_submit", {"task_id": req.request_id, "output": GOOD,
                                                   "worker": "mcp-test"})
        assert "true" in json.dumps(res, default=str).lower()

    asyncio.run(flow())
    assert AI(cfg, store).ask([req], stage="system")[0].output == GOOD
