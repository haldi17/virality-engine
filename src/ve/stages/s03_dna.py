"""S3 · DNA breakdown: why each outlier beat its channel, compared with its failed twins
(thumbnails included), then group outliers into DNA families."""

from __future__ import annotations

import json
import time
from typing import Any

from ve.pipeline.base import Ctx, StageResult, ask_all, chunks, pending_result

STAGE = "s03_dna"
RETENTION_S = 30 * 24 * 3600


def _fetch(url: str) -> bytes:
    import httpx
    r = httpx.get(url, timeout=20, follow_redirects=True)
    r.raise_for_status()
    return r.content


def thumb_path(ctx: Ctx, video_id: str, url: str | None) -> str | None:
    """Download a thumbnail once; it expires with the other platform data (docs/08)."""
    if not url or not ctx.cfg.dna.thumbnails:
        return None
    folder = ctx.store.path.parent / "thumbs" / ctx.tenant_id
    path = folder / f"{video_id}.jpg"
    if not path.exists():
        try:
            data = ctx.services.get("fetch_image", _fetch)(url)
        except Exception:  # noqa: BLE001 - a missing thumbnail must not stop the stage
            return None
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        ctx.store.put(ctx.tenant_id, "file", str(path), {"path": str(path)},
                      expires_at=time.time() + RETENTION_S)
    return str(path)


def run(ctx: Ctx) -> StageResult:
    research = ctx.outputs["s02_research"]
    brief = ctx.outputs["s00_brief"]["brief"]
    outliers: list[dict[str, Any]] = research["outliers"]
    niche = brief.get("topic", "")
    resources = json.dumps(brief.get("resources") or {}, ensure_ascii=False)

    reqs = []
    for batch in chunks(outliers, ctx.cfg.dna.outliers_per_task):
        images: list[str] = []
        items = []
        for o in batch:
            entry = {"video_id": o["video_id"], "channel": o["channel_title"], "title": o["title"],
                     "multiple_vs_channel_median": o["multiple"], "views": o["views"],
                     "duration_s": o["duration_s"], "published_at": o["published_at"][:10],
                     "twins": [{"title": t["title"], "multiple_vs_channel_median": t["multiple"]}
                               for t in o["twins"]]}
            p = thumb_path(ctx, o["video_id"], o.get("thumbnail_url"))
            if p:
                images.append(p)
                entry["thumbnail_image"] = f"image {len(images)}"
            for t, te in zip(o["twins"], entry["twins"]):
                tp = thumb_path(ctx, t["video_id"], t.get("thumbnail_url"))
                if tp:
                    images.append(tp)
                    te["thumbnail_image"] = f"image {len(images)}"
            items.append(entry)
        note = (f"{len(images)} thumbnail images are attached, numbered in the order listed above."
                if images else "No thumbnail images are attached; write 'not seen' for thumbnail_composition.")
        reqs.append(ctx.ai.build("s03/dna@2", task="s03.dna", meta=ctx.meta(STAGE), images=images,
                                 values={"niche": niche, "resources": resources,
                                         "items": json.dumps(items, ensure_ascii=False, indent=1),
                                         "image_note": note}))
    asked = ask_all(ctx, reqs, STAGE)
    if asked.pending:
        return pending_result(asked, "DNA breakdown")
    dna: dict[str, dict[str, Any]] = {}
    for out in asked.ok.values():
        for v in out["videos"]:
            dna[v["video_id"]] = v
    known = {o["video_id"] for o in outliers}
    dna = {k: v for k, v in dna.items() if k in known}
    if not dna:
        return StageResult(status="failed", reasons=asked.failed or ["no DNA breakdowns came back"])

    summary = [{"video_id": k, "title": next(o["title"] for o in outliers if o["video_id"] == k),
                "concept_motif": v["concept_motif"], "title_pattern": v["title_pattern"],
                "thumbnail_composition": v["thumbnail_composition"], "story_shape": v["story_shape"]}
               for k, v in dna.items()]
    fam_req = ctx.ai.build("s03/families@1", task="s03.families", meta=ctx.meta(STAGE), values={
        "families_max": ctx.cfg.dna.families_max, "dna": json.dumps(summary, ensure_ascii=False, indent=1)})
    fam = ask_all(ctx, [fam_req], STAGE)
    if fam.pending:
        return pending_result(fam, "DNA families")
    if fam.failed:
        return StageResult(status="failed", reasons=fam.failed)
    families = fam.ok[fam_req.request_id]["families"]
    assigned: dict[str, str] = {}
    for f in families:
        f["member_ids"] = [m for m in f["member_ids"] if m in dna and m not in assigned]
        for m in f["member_ids"]:
            assigned[m] = f["family_id"]
    families = [f for f in families if f["member_ids"]]
    unassigned = [k for k in dna if k not in assigned]
    if unassigned:
        families.append({"family_id": "other", "name": "Other", "recipe": "Did not fit a family.",
                         "member_ids": unassigned})
        for k in unassigned:
            assigned[k] = "other"
    for k, v in dna.items():
        v["family_id"] = assigned[k]
    reasons = list(asked.failed) + ([f"{len(known) - len(dna)} outlier(s) without a breakdown"]
                                    if len(dna) < len(known) else [])
    return StageResult(status="degraded" if reasons else "ok", reasons=reasons,
                       output={"dna": dna, "families": families, "data_class": "non_authorized"})
