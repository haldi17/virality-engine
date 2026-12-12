"""Machine workers: claim tasks from the queue and answer them through a direct backend
(`claude_cli` on the subscription, or `anthropic_api` once a key exists). Same protocol as
an agent worker; the queue validates every answer.

    ve worker --backend anthropic_api --batch <batch>
"""

from __future__ import annotations

import time

from ve.ai.protocol import AIRequest, Backend
from ve.ai.queue import TaskQueue


def run_worker(queue: TaskQueue, backend: Backend, worker: str, batch: str | None = None,
               role: str | None = None, max_tasks: int | None = None, idle_exit: bool = True,
               poll_s: float = 5.0) -> dict[str, int]:
    done = {"accepted": 0, "rejected": 0, "failed": 0}
    while max_tasks is None or sum(done.values()) < max_tasks:
        claimed = queue.claim(worker=worker, n=1, batch=batch, role=role)
        if not claimed:
            if idle_exit:
                break
            time.sleep(poll_s)
            continue
        task = queue.get(claimed[0]["task_id"])
        assert task is not None
        req = AIRequest.model_validate(task["request"])
        resp = backend.submit([req])[0]
        if resp.status != "ok":
            queue.release(req.request_id, f"{backend.name}: {resp.status} {resp.error or ''}")
            done["failed"] += 1
            if resp.retry_after_s:
                time.sleep(min(resp.retry_after_s, 600))
            continue
        result = queue.submit(req.request_id, resp.output, worker=worker,
                              notes=f"{backend.name}:{resp.model} usd_list={resp.usd_list}")
        if result["accepted"]:
            done["accepted"] += 1
            # Keep the token/cost facts with the answer for the cost reports.
            queue.store.save_response(req.request_id, resp.model_dump(mode="json"))
        else:
            queue.release(req.request_id, "invalid: " + "; ".join(result["errors"][:3]))
            done["rejected"] += 1
    return done
