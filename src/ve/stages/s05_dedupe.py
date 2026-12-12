"""S5 · Dedupe: merge near-duplicate ideas (lexical TF-IDF until an embedding model is
chosen, D4). Keeps the better-sourced idea of each near-duplicate group."""

from __future__ import annotations

from ve.pipeline.base import Ctx, StageResult
from ve.stats.text import cosine_matrix


def run(ctx: Ctx) -> StageResult:
    ideas = [dict(i) for i in ctx.outputs["s04_ideas"]["ideas"]]
    dc = ctx.cfg.dedupe
    reasons = []
    if dc.method == "embedding":
        reasons.append("embedding dedupe not available yet (D4): used lexical")
    sims = cosine_matrix([f"{i['logline']} {i['title']}" for i in ideas])
    order = sorted(range(len(ideas)), key=lambda k: -len(ideas[k]["source_outlier_ids"]))
    kept: list[int] = []
    for k in order:
        twin = next((j for j in kept if sims[k, j] > dc.lexical_max), None)
        if twin is None:
            kept.append(k)
            ideas[k]["status"] = "unique"
        else:
            ideas[k]["status"] = "merged"
            ideas[k]["merged_into"] = ideas[twin]["idea_id"]
            ideas[k]["merge_similarity"] = round(float(sims[k, twin]), 3)
    unique = [ideas[k] for k in sorted(kept)]
    merged = [i for i in ideas if i["status"] == "merged"]
    return StageResult(status="degraded" if reasons else "ok", reasons=reasons,
                       output={"ideas": unique, "merged": merged,
                               "stats": {"in": len(ideas), "unique": len(unique), "merged": len(merged)}})
