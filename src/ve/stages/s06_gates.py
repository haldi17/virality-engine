"""S6 · Kill gates: rules first (logline length), then a strict judge for the rest. Hard
fails kill, soft fails cost rank. Every killed idea keeps its reasons (shown to the owner)."""

from __future__ import annotations

import json
import re
from typing import Any

from ve.pipeline.base import Ctx, StageResult, ask_all, chunks, pending_result

STAGE = "s06_gates"
JUDGED = ("glance_one_second", "thumbnailable", "new_viewer_ok", "promise_deliverable",
          "feasible_with_resources", "not_saturated", "not_known_trivia")


def logline_gate(logline: str, max_words: int) -> tuple[bool, str]:
    words = len(logline.split())
    sentences = len([s for s in re.split(r"[.!?]+\s", logline.strip()) if s])
    if words > max_words:
        return False, f"logline has {words} words (max {max_words})"
    if sentences > 1:
        return False, "logline is more than one sentence"
    return True, f"{words} words, one sentence"


def run(ctx: Ctx) -> StageResult:
    brief = ctx.outputs["s00_brief"]["brief"]
    ideas = [dict(i) for i in ctx.outputs["s05_dedupe"]["ideas"]]
    kc = ctx.cfg.kill
    modes = kc.gates.model_dump()
    brief_text = json.dumps({k: brief.get(k) for k in ("topic", "audience", "resources", "notes")},
                            ensure_ascii=False, indent=1)
    reqs = []
    for batch in chunks(ideas, kc.ideas_per_task):
        rows = [{"idea_id": i["idea_id"], "logline": i["logline"], "title": i["title"],
                 "thumbnail": i["thumbnail"]} for i in batch]
        reqs.append(ctx.ai.build("s06/gates@1", task="s06.gates", meta=ctx.meta(STAGE), values={
            "brief": brief_text, "ideas": json.dumps(rows, ensure_ascii=False, indent=1)}))
    asked = ask_all(ctx, reqs, STAGE)
    if asked.pending:
        return pending_result(asked, "kill-gate")
    verdicts: dict[str, dict[str, Any]] = {}
    for out in asked.ok.values():
        for v in out["ideas"]:
            verdicts[v["idea_id"]] = v

    alive: list[dict[str, Any]] = []
    killed: list[dict[str, Any]] = []
    for i in ideas:
        gates: dict[str, Any] = {}
        ok, why = logline_gate(i["logline"], kc.logline_max_words)
        gates["logline_one_line"] = {"pass": ok, "mode": modes["logline_one_line"], "reason": why, "by": "rule"}
        v = verdicts.get(i["idea_id"])
        if v is None:
            i["gates"] = gates
            i["status"] = "killed"
            i["kill_reasons"] = ["no gate verdict came back"]
            killed.append(i)
            continue
        for g in JUDGED:
            gates[g] = {**v["gates"][g], "mode": modes[g], "by": "judge"}
        i["gates"] = gates
        i["audience_overlap"] = v["audience_overlap"]
        hard = [f"{g}: {d['reason']}" for g, d in gates.items() if not d["pass"] and d["mode"] == "hard"]
        soft = [g for g, d in gates.items() if not d["pass"] and d["mode"] == "soft"]
        if v["audience_overlap"] < kc.audience_overlap_min and not i.get("experiment"):
            hard.append(f"audience overlap {v['audience_overlap']:.2f} < {kc.audience_overlap_min}")
        i["soft_fails"] = soft
        i["penalty"] = round(len(soft) * kc.soft_penalty, 3)
        if hard:
            i["status"] = "killed"
            i["kill_reasons"] = hard
            killed.append(i)
        else:
            alive.append(i)
    alive.sort(key=lambda i: (len(i["soft_fails"]), -i["audience_overlap"]))
    survivors = alive[: kc.survivors]
    for i in alive[kc.survivors:]:
        i["status"] = "killed"
        i["kill_reasons"] = [f"cut by survivor limit ({kc.survivors}): more soft fails / lower overlap"]
        killed.append(i)
    for i in survivors:
        i["status"] = "survived"
    reasons = list(asked.failed)
    if not survivors:
        return StageResult(status="failed", output={"survivors": [], "killed": killed},
                           reasons=reasons + ["every idea was killed: see killed list"])
    return StageResult(status="degraded" if reasons else "ok", reasons=reasons, output={
        "survivors": survivors, "killed": killed,
        "stats": {"in": len(ideas), "survived": len(survivors), "killed": len(killed)}})
