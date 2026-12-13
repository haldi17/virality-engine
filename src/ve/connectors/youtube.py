"""YouTube Data API v3 (official; API key; public data only).

Rules (docs/08): this is non-authorized data, so every cached response and every record
built from it expires after 30 days. No scraping. Quota: search.list costs 100 units,
channels/videos/playlistItems cost 1 unit per call (default daily quota 10,000).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from ve.core.store import Store

API = "https://www.googleapis.com/youtube/v3"
RETENTION_S = 30 * 24 * 3600
COST = {"search": 100, "channels": 1, "videos": 1, "playlistItems": 1}
_DUR = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


class YouTubeError(RuntimeError):
    pass


def parse_duration(iso: str) -> int:
    m = _DUR.fullmatch(iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


@dataclass
class Video:
    video_id: str
    channel_id: str
    channel_title: str
    title: str
    description: str
    published_at: str
    duration_s: int
    views: int
    likes: int | None
    comments: int | None
    thumbnail_url: str | None
    audio_language: str | None = None   # snippet.defaultAudioLanguage, e.g. "en", "en-GB", "hi"
    paid_promotion: bool = False        # creator-declared paid product placement

    @property
    def is_short(self) -> bool:
        # Shorts can be up to 3 minutes (since Oct 2024). Length is the only public signal.
        return self.duration_s <= 180


@dataclass
class Channel:
    channel_id: str
    title: str
    description: str
    subscribers: int | None
    video_count: int
    uploads_playlist: str | None


class Transport(Protocol):
    def get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]: ...


class HttpTransport:
    """429 (rate limit, a short-term speed limit, not the daily quota) and 5xx are retried
    with back-off; everything else fails at once."""

    def __init__(self, api_key: str, timeout: float = 30, retries: int = 4,
                 backoff_s: float = 2.0, sleep=time.sleep, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=timeout)
        self.retries, self.backoff_s, self.sleep = retries, backoff_s, sleep

    def get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(self.retries + 1):
            r = self.client.get(f"{API}/{endpoint}", params={**params, "key": self.api_key})
            if (r.status_code == 429 or r.status_code >= 500) and attempt < self.retries:
                try:
                    wait = float(r.headers.get("Retry-After", ""))
                except ValueError:
                    wait = self.backoff_s * 2 ** attempt
                self.sleep(min(wait, 60))
                continue
            break
        if r.status_code != 200:
            try:
                reason = r.json()["error"]["errors"][0]["reason"]
            except Exception:  # noqa: BLE001 - any unreadable error body
                reason = r.text[:200]
            raise YouTubeError(f"YouTube API {endpoint} {r.status_code}: {reason}")
        return r.json()


class YouTube:
    def __init__(self, transport: Transport, store: Store, tenant_id: str):
        self.t = transport
        self.store = store
        self.tenant_id = tenant_id
        self.units_used = 0

    def _get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        key = hashlib.sha256(json.dumps([endpoint, params], sort_keys=True).encode()).hexdigest()
        hit = self.store.get(self.tenant_id, "yt_api_cache", key)
        if hit is not None:
            return hit
        data = self.t.get(endpoint, params)
        self.units_used += COST.get(endpoint, 1)
        self.store.put(self.tenant_id, "yt_api_cache", key, data, expires_at=time.time() + RETENTION_S)
        return data

    def search_videos(self, query: str, published_after: str, max_results: int = 25,
                      order: str = "viewCount", language: str = "en",
                      duration: str | None = None) -> list[tuple[str, str]]:
        """(video_id, channel_id) pairs. duration: YouTube's videoDuration filter
        ("short" = under 4 minutes, which covers every Short), or None for any length."""
        params: dict[str, Any] = {"part": "snippet", "q": query, "type": "video", "order": order,
                                  "publishedAfter": published_after,
                                  "relevanceLanguage": language, "maxResults": max_results}
        if duration:
            params["videoDuration"] = duration
        data = self._get("search", params)
        return [(i["id"]["videoId"], i["snippet"]["channelId"]) for i in data.get("items", [])
                if i.get("id", {}).get("videoId")]

    def search_channels(self, query: str, max_results: int = 5) -> list[str]:
        data = self._get("search", {"part": "snippet", "q": query, "type": "channel",
                                    "maxResults": max_results})
        return [i["id"]["channelId"] for i in data.get("items", []) if i.get("id", {}).get("channelId")]

    def channels(self, ids: Iterable[str]) -> list[Channel]:
        ids = list(dict.fromkeys(ids))
        out: list[Channel] = []
        for i in range(0, len(ids), 50):
            data = self._get("channels", {"part": "snippet,statistics,contentDetails",
                                          "id": ",".join(ids[i:i + 50]), "maxResults": 50})
            for c in data.get("items", []):
                st = c.get("statistics", {})
                out.append(Channel(
                    channel_id=c["id"], title=c["snippet"]["title"],
                    description=c["snippet"].get("description", ""),
                    subscribers=None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
                    video_count=int(st.get("videoCount", 0)),
                    uploads_playlist=c.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads"),
                ))
        return out

    def upload_ids(self, playlist_id: str, limit: int) -> list[str]:
        ids: list[str] = []
        token = None
        while len(ids) < limit:
            params: dict[str, Any] = {"part": "contentDetails", "playlistId": playlist_id,
                                      "maxResults": 50}
            if token:
                params["pageToken"] = token
            data = self._get("playlistItems", params)
            ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
            token = data.get("nextPageToken")
            if not token:
                break
        return ids[:limit]

    def videos(self, ids: Iterable[str]) -> list[Video]:
        ids = list(dict.fromkeys(ids))
        out: list[Video] = []
        for i in range(0, len(ids), 50):
            data = self._get("videos", {"part": "snippet,statistics,contentDetails,paidProductPlacementDetails",
                                        "id": ",".join(ids[i:i + 50]), "maxResults": 50})
            for v in data.get("items", []):
                sn, st = v["snippet"], v.get("statistics", {})
                thumbs = sn.get("thumbnails", {})
                thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
                out.append(Video(
                    video_id=v["id"], channel_id=sn["channelId"], channel_title=sn.get("channelTitle", ""),
                    title=sn["title"], description=sn.get("description", "")[:500],
                    published_at=sn["publishedAt"],
                    duration_s=parse_duration(v.get("contentDetails", {}).get("duration", "")),
                    views=int(st.get("viewCount", 0)),
                    likes=int(st["likeCount"]) if "likeCount" in st else None,
                    comments=int(st["commentCount"]) if "commentCount" in st else None,
                    thumbnail_url=thumb,
                    audio_language=sn.get("defaultAudioLanguage"),
                    paid_promotion=bool(v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement")),
                ))
        return out
