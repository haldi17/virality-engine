"""S2 · Field research: find niche, adjacent and master channels; list each channel's
outliers (>= outlier_multiple x its own format median) and their failed twins.

AI only says where to look and sorts channels; every number comes from the YouTube API.
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
from collections import Counter
from typing import Any

from ve.connectors.youtube import Video, YouTube, YouTubeError
from ve.core import secrets
from ve.pipeline.base import Ctx, StageResult, ask_all, chunks, pending_result
from ve.stats.text import cosine_matrix

STAGE = "s02_research"


def _youtube(ctx: Ctx) -> YouTube | None:
    yt = ctx.services.get("youtube")
    if yt is not None:
        return yt
    key = secrets.get("YOUTUBE_API_KEY")
    if not key:
        return None
    from ve.connectors.youtube import HttpTransport
    return YouTube(HttpTransport(key), ctx.store, ctx.tenant_id)


def _brief_text(brief: dict[str, Any]) -> str:
    keep = ("topic", "goal", "audience", "language", "platforms", "resources", "notes")
    return json.dumps({k: brief[k] for k in keep if k in brief}, ensure_ascii=False, indent=2)


def _now(ctx: Ctx) -> dt.datetime:
    return ctx.services.get("now") or dt.datetime.now(dt.UTC)


def _age_days(v: Video, now: dt.datetime) -> float:
    pub = dt.datetime.fromisoformat(v.published_at)
    return (now - pub).total_seconds() / 86400


def language_matches(audio: str | None, lang: str) -> bool:
    """'en-GB' matches 'en'. Unknown audio language counts as a match (many videos don't say)."""
    if not audio:
        return True
    return audio.lower().split("-")[0] == lang.lower().split("-")[0]


def find_outliers(videos: list[Video], formats: set[str], cfg, now: dt.datetime,
                  language: str | None = None) -> list[dict[str, Any]]:
    """Per channel and format: median of settled videos, outliers, failed twins.
    Videos in another spoken language are left out entirely (they belong to another audience);
    paid promotions still count toward the median but can't be outliers or twins."""
    r, b = cfg.research, cfg.baseline
    lookback_days = r.lookback_years * 365
    out: list[dict[str, Any]] = []
    by_key: dict[tuple[str, str], list[Video]] = {}
    for v in videos:
        fmt = "yt_short" if v.duration_s <= r.short_max_s else "yt_long"
        if fmt not in formats or v.duration_s == 0:
            continue
        age = _age_days(v, now)
        if age < r.min_video_age_days or age > lookback_days:
            continue
        if language and r.match_language and not language_matches(v.audio_language, language):
            continue
        by_key.setdefault((v.channel_id, fmt), []).append(v)
    for (_, fmt), vids in by_key.items():
        if len(vids) < r.min_channel_videos // 2:
            continue
        med = statistics.median(v.views for v in vids)
        if med <= 0:
            continue
        eligible = [v for v in vids if not (r.skip_paid_promotion and v.paid_promotion)]
        hits = sorted((v for v in eligible if v.views >= b.outlier_multiple * med),
                      key=lambda v: v.views, reverse=True)[: r.outliers_per_channel]
        flops = [v for v in eligible if v.views < med]
        sims = cosine_matrix([v.title for v in hits + flops]) if hits and flops else None
        for i, h in enumerate(hits):
            twins = []
            if sims is not None:
                cands = []
                for j, f in enumerate(flops):
                    gap = abs(_age_days(h, now) - _age_days(f, now))
                    if gap <= r.twin_window_days:
                        cands.append((sims[i, len(hits) + j], f))
                cands.sort(key=lambda x: x[0], reverse=True)
                twins = [f for _, f in cands[: r.failed_twins_per_outlier]]
            out.append({
                "video_id": h.video_id, "channel_id": h.channel_id, "channel_title": h.channel_title,
                "format": fmt, "title": h.title, "description": h.description[:300],
                "published_at": h.published_at, "duration_s": h.duration_s, "views": h.views,
                "channel_median": med, "multiple": round(h.views / med, 2),
                "thumbnail_url": h.thumbnail_url,
                "twins": [{"video_id": t.video_id, "title": t.title, "views": t.views,
                           "multiple": round(t.views / med, 2), "published_at": t.published_at,
                           "thumbnail_url": t.thumbnail_url} for t in twins],
            })
    return out


def run(ctx: Ctx) -> StageResult:
    brief = ctx.outputs["s00_brief"]["brief"]
    r = ctx.cfg.research
    n_masters = r.channels.masters
    n_niche_q = max(1, round(r.search_queries * 0.7))
    formats = set(brief["platforms"]) & {"yt_long", "yt_short"}
    shorts_only = formats == {"yt_short"}
    plan_req = ctx.ai.build("s02/search_plan@2", task="s02.plan", meta=ctx.meta(STAGE), values={
        "brief": _brief_text(brief),
        "format": ("YouTube Shorts only" if shorts_only else
                   "long YouTube videos" if formats == {"yt_long"} else "long videos and Shorts"),
        "n_niche": n_niche_q, "n_adjacent": r.search_queries - n_niche_q,
        "n_masters": n_masters, "n_known": r.channels.niche,
    })
    asked = ask_all(ctx, [plan_req], STAGE)
    if asked.pending:
        return pending_result(asked, "search-plan")
    if asked.failed:
        return StageResult(status="failed", reasons=asked.failed)
    plan = asked.ok[plan_req.request_id]

    yt = _youtube(ctx)
    if yt is None:
        return StageResult(status="failed", output={"plan": plan}, reasons=[
            "YOUTUBE_API_KEY is not set: add it to the project's .env file (see README) and resume"])

    now = _now(ctx)
    # Day precision: the date is part of the YouTube cache key, so a clock to the second
    # made every run miss the cache (spending quota) and break replays of earlier runs.
    after = (now - dt.timedelta(days=r.lookback_years * 365)).strftime("%Y-%m-%dT00:00:00Z")
    lang = brief.get("language", "en")
    hits: Counter[str] = Counter()
    sample_titles: dict[str, list[str]] = {}
    origin: dict[str, str] = {}
    try:
        queries = [("niche", q) for q in plan["niche_queries"]] + [("adjacent", q) for q in plan["adjacent_queries"]]
        for kind, q in queries[: r.search_queries]:
            for vid, ch in yt.search_videos(q, after, r.results_per_query, language=lang,
                                            duration="short" if shorts_only else None):
                hits[ch] += 1
                origin.setdefault(ch, kind)
        for name in plan["master_channel_names"][:n_masters]:
            for ch in yt.search_channels(name, 1):
                origin[ch] = "master_candidate"
                hits[ch] += 1000  # always considered
        for name in plan["known_niche_channel_names"][: r.channels.niche]:
            for ch in yt.search_channels(name, 1):
                origin.setdefault(ch, "named_niche")
                hits[ch] += 100
        cand_ids = [c for c, _ in hits.most_common(r.candidate_channels_max)]
        channels = [c for c in yt.channels(cand_ids) if c.video_count >= r.min_channel_videos]
        # sample titles for the relevance filter: 5 newest uploads per channel; their spoken
        # language also drops channels made for another-language audience before any AI work
        other_language: list[str] = []
        for c in channels:
            if c.uploads_playlist:
                ids = yt.upload_ids(c.uploads_playlist, 5)
                sample = yt.videos(ids)
                sample_titles[c.channel_id] = [v.title for v in sample]
                known = [v.audio_language for v in sample if v.audio_language]
                if (r.match_language and known
                        and sum(not language_matches(a, lang) for a in known) > len(known) / 2):
                    other_language.append(c.channel_id)
        channels = [c for c in channels if c.channel_id not in other_language]
    except YouTubeError as exc:
        return StageResult(status="failed", output={"plan": plan}, reasons=[str(exc)])

    rows = [{"channel_id": c.channel_id, "title": c.title, "description": c.description[:300],
             "subscribers": c.subscribers, "videos": c.video_count,
             "master_candidate": origin.get(c.channel_id) == "master_candidate",
             "recent_titles": sample_titles.get(c.channel_id, [])} for c in channels]
    reqs = [ctx.ai.build("s02/channel_filter@1", task="s02.filter", meta=ctx.meta(STAGE), values={
        "brief": _brief_text(brief), "channels": json.dumps(batch, ensure_ascii=False, indent=1)})
        for batch in chunks(rows, r.channels_per_filter_task)]
    asked = ask_all(ctx, reqs, STAGE)
    if asked.pending:
        return pending_result(asked, "channel-filter")
    verdicts: dict[str, dict[str, str]] = {}
    for out in asked.ok.values():
        for v in out["channels"]:
            verdicts[v["channel_id"]] = v
    keep: dict[str, list[str]] = {"niche": [], "adjacent": [], "master": []}
    for c in channels:  # channels are already in hit order
        v = verdicts.get(c.channel_id, {}).get("verdict", "off_topic")
        if v in keep and len(keep[v]) < getattr(r.channels, v + ("s" if v == "master" else "")):
            keep[v].append(c.channel_id)

    outliers: list[dict[str, Any]] = []
    videos_read = 0
    by_id = {c.channel_id: c for c in channels}
    try:
        for kind, ids in keep.items():
            for cid in ids:
                c = by_id[cid]
                if not c.uploads_playlist:
                    continue
                vids = yt.videos(yt.upload_ids(c.uploads_playlist, r.videos_per_channel))
                videos_read += len(vids)
                for o in find_outliers(vids, formats, ctx.cfg, now, language=lang):
                    o["channel_class"] = kind
                    o["channel_subscribers"] = c.subscribers
                    outliers.append(o)
    except YouTubeError as exc:
        return StageResult(status="failed", reasons=[str(exc)])

    outliers.sort(key=lambda o: o["multiple"], reverse=True)
    outliers_found = len(outliers)
    outliers = outliers[: r.max_outliers]
    reasons = list(asked.failed)
    if not outliers:
        return StageResult(status="failed", reasons=reasons + ["no outliers found: widen the brief or the search"])
    channel_rows = [{**row, "class": verdicts.get(row["channel_id"], {}).get("verdict", "off_topic"),
                     "reason": verdicts.get(row["channel_id"], {}).get("reason", ""),
                     "kept": any(row["channel_id"] in ids for ids in keep.values())} for row in rows]
    return StageResult(status="degraded" if reasons else "ok", reasons=reasons, output={
        "plan": plan, "channels": channel_rows, "outliers": outliers,
        "stats": {"channels_found": len(hits), "channels_checked": len(channels),
                  "channels_kept": {k: len(v) for k, v in keep.items()}, "videos_read": videos_read,
                  "channels_other_language": len(other_language),
                  "outliers_found": outliers_found, "outliers_kept": len(outliers),
                  "quota_units": yt.units_used,
                  "base_rate_global": round(outliers_found / videos_read, 4) if videos_read else None},
        "data_class": "non_authorized", "fetched_at": now.isoformat(),
    })
