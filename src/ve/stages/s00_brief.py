"""S0 · Brief: check the brief has what later stages need; set the channel age stage."""

from __future__ import annotations

from ve.pipeline.base import Ctx, StageResult


def channel_age(posts: int, cfg_thresholds) -> str:
    if posts < cfg_thresholds.new_below:
        return "new"
    if posts > cfg_thresholds.established_above:
        return "established"
    return "early"


def run(ctx: Ctx) -> StageResult:
    b = dict(ctx.brief)
    missing = [f for f in ctx.cfg.brief.required_fields if not b.get(f)]
    if missing:
        return StageResult(status="failed", reasons=[f"brief is missing: {', '.join(missing)}"])
    bad = [p for p in b["platforms"] if p not in ctx.cfg.platforms]
    if bad:
        return StageResult(status="failed", reasons=[f"unknown platforms: {bad}"])
    b["channel_age_stage"] = channel_age(int(b.get("existing_posts", 0)), ctx.cfg.brief.channel_age_thresholds)
    mix = getattr(ctx.cfg.ideas.mix_by_channel_age, b["channel_age_stage"])
    b["idea_mix"] = mix.model_dump()
    reasons = []
    on_camera = (b.get("resources") or {}).get("on_camera")
    if on_camera in (None, "", "unknown"):
        reasons.append("resources.on_camera not set: feasibility gate will judge without it")
    return StageResult(status="ok", output={"brief": b}, reasons=reasons)
