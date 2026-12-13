"""S4 · Idea generation: many ideas from proven outliers, across persona pools; the
proven/experiment mix follows the channel's age stage."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from ve.pipeline.base import Ctx, StageResult, ask_all, pending_result

STAGE = "s04_ideas"
NEW_CHANNEL_GENERATORS = ("adapt", "recombine", "raise_ceiling", "crossover")


def idea_id(logline: str, title: str) -> str:
    return "i_" + hashlib.sha256(f"{logline}|{title}".encode()).hexdigest()[:10]


def run(ctx: Ctx) -> StageResult:
    brief = ctx.outputs["s00_brief"]["brief"]
    research = ctx.outputs["s02_research"]
    dna = ctx.outputs["s03_dna"]
    ic = ctx.cfg.ideas
    outliers = {o["video_id"]: o for o in research["outliers"]}
    usable = {vid for vid, d in dna["dna"].items() if d.get("transferable", True)}
    # a family whose members we can't make (presenter-led, TV clips, off-topic) can't steer ideas
    families = [f for f in dna["families"] if usable & set(f["member_ids"])] or dna["families"]

    gens = ic.generators.model_dump()
    if brief["channel_age_stage"] == "new":
        gens = {k: v for k, v in gens.items() if k in NEW_CHANNEL_GENERATORS}  # no own winners yet
    gens = {k: round(v, 2) for k, v in gens.items() if v > 0}
    exp_share = brief["idea_mix"]["experiment"]

    outlier_rows = [{"id": vid, "title": o["title"], "channel": o["channel_title"],
                     "class": o["channel_class"], "multiple": o["multiple"],
                     "family_id": dna["dna"].get(vid, {}).get("family_id"),
                     "concept_motif": dna["dna"].get(vid, {}).get("concept_motif")}
                    for vid, o in outliers.items()
                    if vid in usable]
    fam_rows = [{"family_id": f["family_id"], "name": f["name"], "recipe": f["recipe"],
                 "members": len(f["member_ids"])} for f in families]
    n_tasks = max(1, math.ceil(ic.total_generated / ic.per_task))
    fam_ids = [f["family_id"] for f in families]
    reqs = []
    for t in range(n_tasks):
        persona = ic.personas[t % len(ic.personas)]
        focus = [fam_ids[(t + k) % len(fam_ids)] for k in range(min(3, len(fam_ids)))] if fam_ids else []
        n = min(ic.per_task, ic.total_generated - t * ic.per_task)
        reqs.append(ctx.ai.build("s04/ideas@2", task="s04.ideas", meta=ctx.meta(STAGE), values={
            "persona": persona.replace("_", " "),
            "brief": json.dumps({k: brief.get(k) for k in ("topic", "goal", "audience", "language",
                                                           "platforms", "resources", "notes")},
                                ensure_ascii=False, indent=1),
            "families": json.dumps(fam_rows, ensure_ascii=False, indent=1),
            "outliers": json.dumps(outlier_rows, ensure_ascii=False, indent=1),
            "n": n, "generators": json.dumps(gens), "n_experiment": round(n * exp_share),
            "batch_no": t + 1, "focus_families": ", ".join(focus) or "any",
        }))
    asked = ask_all(ctx, reqs, STAGE)
    if asked.pending:
        return pending_result(asked, "idea generation")

    ideas: list[dict[str, Any]] = []
    dropped: list[dict[str, str]] = []
    for req in reqs:
        out = asked.ok.get(req.request_id)
        if not out:
            continue
        persona = ic.personas[reqs.index(req) % len(ic.personas)]
        for raw in out["ideas"]:
            cited = [c for c in raw["source_outlier_ids"] if c in outliers]
            unknown = [c for c in raw["source_outlier_ids"] if c not in outliers]
            iid = idea_id(raw["logline"], raw["title"])
            if ic.must_cite_outlier and not raw["experiment"] and not cited:
                dropped.append({"idea_id": iid, "title": raw["title"],
                                "reason": "cites no real outlier" + (f" (unknown ids {unknown})" if unknown else "")})
                continue
            ideas.append({**raw, "idea_id": iid, "source_outlier_ids": cited, "pool": persona,
                          "label": "experiment" if raw["experiment"] else "proven",
                          "source_kind": "experiment" if raw["experiment"] else "external",
                          "status": "generated"})
    if not ideas:
        return StageResult(status="failed", reasons=asked.failed + ["no usable ideas came back"])
    reasons = list(asked.failed)
    if dropped:
        reasons.append(f"{len(dropped)} idea(s) dropped for citing no real outlier")
    return StageResult(status="degraded" if asked.failed else "ok", reasons=reasons,
                       output={"ideas": ideas, "dropped": dropped,
                               "stats": {"asked": ic.total_generated, "returned": len(ideas) + len(dropped),
                                         "kept": len(ideas), "tasks": n_tasks}})
