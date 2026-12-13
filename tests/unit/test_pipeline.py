"""End to end: brief -> research -> DNA -> ideas -> dedupe -> gates -> slate, with a fake
YouTube API and a fake worker answering every queued AI task (same path as a real worker:
claim, then submit through the queue's validation)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re

import pytest

from ve.ai.queue import TaskQueue
from ve.connectors.youtube import YouTube
from ve.pipeline.run import create_run, load_run, resume, stage_output
from ve.stages.s02_research import find_outliers
from ve.stages.s06_gates import logline_gate
from ve.stats.text import cosine_matrix

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
CHANNELS = {  # id -> (kind, title)
    "UCniche1": ("niche", "Company Stories"), "UCniche2": ("niche", "Business Casefiles"),
    "UCniche3": ("niche", "Startup Turnarounds"), "UCadj1": ("adjacent", "Money Explained"),
    "UCmaster1": ("master", "Story Masters"), "UCoff1": ("off", "Cat Videos Daily"),
    "UChindi1": ("niche", "Business Kahaniyan"),  # on topic, but spoken in Hindi: dropped before the filter
}
WORDS = ["airline", "bakery", "bank", "brewery", "camera", "candy", "chip", "coffee", "cola", "cruise", "denim", "drone", "energy", "furniture", "game", "glasses", "grocery", "guitar", "hotel", "insurance", "jeans", "ketchup", "laptop", "lego", "mattress", "motorbike", "newspaper", "noodle", "oil", "paint", "pen", "phone", "pizza", "printer", "radio", "razor", "rental", "robot", "satellite", "shoe", "soap", "soda", "software", "sneaker", "spice", "steel", "stream", "tea", "telecom", "tire", "toy", "train", "tractor", "umbrella", "vacuum", "vitamin", "watch", "water", "wine", "yogurt", "zipper"]


class FakeTransport:
    """Each channel: 30 long videos, every 6th one gets 6x the views (an outlier)."""

    def __init__(self):
        self.calls = []
        self.params = []

    def get(self, endpoint, params):
        self.calls.append(endpoint)
        self.params.append((endpoint, dict(params)))
        if endpoint == "search" and params["type"] == "video":
            return {"items": [{"id": {"videoId": f"s_{c}_{i}"}, "snippet": {"channelId": c}}
                              for i, c in enumerate(CHANNELS) if c != "UCmaster1"]}
        if endpoint == "search":
            return {"items": [{"id": {"channelId": "UCmaster1"}}]}
        if endpoint == "channels":
            return {"items": [{"id": c, "snippet": {"title": CHANNELS[c][1], "description": "d"},
                               "statistics": {"subscriberCount": "100000", "videoCount": "30"},
                               "contentDetails": {"relatedPlaylists": {"uploads": "UU" + c}}}
                              for c in params["id"].split(",") if c in CHANNELS]}
        if endpoint == "playlistItems":
            c = params["playlistId"][2:]
            return {"items": [{"contentDetails": {"videoId": f"{c}_v{i}"}} for i in range(30)]}
        if endpoint == "videos":
            items = []
            for vid in params["id"].split(","):
                c, _, n = vid.rpartition("_v")
                if not n.isdigit():
                    continue
                i = int(n)
                pub = (NOW - dt.timedelta(days=10 + i * 9)).strftime("%Y-%m-%dT%H:%M:%SZ")
                items.append({"id": vid, "snippet": {
                    "channelId": c, "channelTitle": CHANNELS[c][1], "publishedAt": pub,
                    "title": f"How the {WORDS[i % len(WORDS)]} company {['won', 'failed', 'came back'][i % 3]} ({c})",
                    "thumbnails": {"high": {"url": f"https://img/{vid}.jpg"}},
                    "defaultAudioLanguage": "hi" if c == "UChindi1" else "en-GB"},
                    "statistics": {"viewCount": str(60000 if i % 6 == 0 else 10000 + i * 10)},
                    "contentDetails": {"duration": "PT14M"},
                    # UCniche1's newest outlier is a declared paid promotion: never an outlier
                    "paidProductPlacementDetails": {"hasPaidProductPlacement": vid == "UCniche1_v0"}})
            return {"items": items}
        raise AssertionError(endpoint)


def _ids(pattern, text):
    return list(dict.fromkeys(re.findall(pattern, text)))


def _h(s):
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def answer(task):
    """What a worker would return, built from the task's input."""
    t, text = task["task"], task["input"]
    if t == "s02.plan":
        return {"niche_queries": ["company turnaround story", "business strategy breakdown"],
                "adjacent_queries": ["economics explained"],
                "master_channel_names": ["Story Masters"], "known_niche_channel_names": []}
    if t == "s02.filter":
        kinds = {"niche": "niche", "adjacent": "adjacent", "master": "master", "off": "off_topic"}
        return {"channels": [{"channel_id": c, "verdict": kinds[CHANNELS[c][0]], "reason": "fake"}
                             for c in _ids(r'"channel_id": "([^"]+)"', text)]}
    if t == "s03.dna":
        return {"videos": [{"video_id": v, "concept_motif": "underdog wins", "title_pattern": "How [X] won",
                            "thumbnail_composition": "logo vs giant", "story_shape": "rise",
                            "emotion": "awe", "curiosity_gap": "how?", "audience_breadth": "broad",
                            "why_beat_channel": "bigger stakes", "diff_vs_twins": "clear villain",
                            # the adjacent channel's videos need a presenter we don't have
                            "transferable": not v.startswith("UCadj1"), "transfer_note": "fake"}
                           for v in _ids(r'"video_id": "([^"]+)"', text)]}
    if t == "s03.families":
        ids = _ids(r'"video_id": "([^"]+)"', text)
        return {"families": [{"family_id": "underdog", "name": "Underdog", "recipe": "r", "member_ids": ids[::2]},
                             {"family_id": "comeback", "name": "Comeback", "recipe": "r", "member_ids": ids[1::2]}]}
    if t == "s04.ideas":
        outliers = _ids(r'"id": "([^"]+)"', text)
        n = int(re.search(r"Write (\d+) ideas", text).group(1))
        batch = int(re.search(r"Batch (\d+)", text).group(1))
        ideas = []
        for k in range(n):
            w = WORDS[(batch * 13 + k * 7) % len(WORDS)]
            w2 = WORDS[(batch * 5 + k * 11 + 3) % len(WORDS)]
            ideas.append({"logline": f"The {w} maker that beat the {w2} giant with one trick, batch {batch} idea {k}.",
                          "title": f"How a {w} company crushed {w2}", "thumbnail": f"{w} vs {w2}",
                          "generator": "adapt", "source_outlier_ids": [outliers[k % len(outliers)]],
                          "family_id": "underdog" if k % 2 else "comeback", "experiment": False,
                          "why": "fake"})
        ideas.append({**ideas[0]})  # an exact duplicate -> dedupe must merge it
        ideas.append({**ideas[1], "source_outlier_ids": ["not_a_real_id"], "logline": ideas[1]["logline"] + " x"})
        return {"ideas": ideas}
    if t == "s06.gates":
        out = []
        for iid in _ids(r'"idea_id": "([^"]+)"', text):
            killed = _h(iid) % 4 == 0
            gate = {"pass": True, "reason": "ok"}
            out.append({"idea_id": iid, "audience_overlap": 0.9, "gates": {
                "glance_one_second": {"pass": not killed, "reason": "too slow" if killed else "ok"},
                "thumbnailable": gate, "new_viewer_ok": gate, "promise_deliverable": gate,
                "feasible_with_resources": gate,
                "not_saturated": {"pass": _h(iid) % 3 != 0, "reason": "s"}, "not_known_trivia": gate}})
        return {"ideas": out}
    if t == "s07.pairwise":
        verdicts = []
        for pid in _ids(r'"pair_id": "([^"]+)"', text):
            a, _, b = pid.partition("__")
            verdicts.append({"pair_id": pid, "hypothesis": "h", "winner": "A" if _h(a) > _h(b) else "B"})
        return {"verdicts": verdicts}
    raise AssertionError(t)


def work_queue(store, cfg):
    q = TaskQueue(store, cfg.ai.queue.lease_s)
    done = 0
    while tasks := q.claim("fake-worker", n=50):
        for task in tasks:
            res = q.submit(task["task_id"], answer(task), worker="fake-worker")
            assert res["accepted"], (task["task"], res["errors"][:3])
            done += 1
    return done


BRIEF = {"tenant_id": "acc_test", "topic": "business success stories", "goal": "grow",
         "audience": "curious adults", "language": "en", "platforms": ["yt_long"],
         "existing_posts": 0, "resources": {"on_camera": "no"}}


@pytest.fixture
def small_cfg(cfg):
    cfg.ideas.total_generated = 40
    cfg.ideas.per_task = 10
    cfg.research.search_queries = 3
    cfg.kill.survivors = 12
    cfg.ranking.judges = 2
    return cfg


def test_full_run_waits_on_the_queue_then_finishes(small_cfg, store):
    yt_transport = FakeTransport()
    services = {"youtube": YouTube(yt_transport, store, "acc_test"), "now": NOW,
                "fetch_image": lambda url: b"\xff\xd8fake"}
    run_id = create_run(store, small_cfg, BRIEF)
    run = resume(store, run_id, services=services)
    assert run["status"] == "waiting"  # the search plan is in the queue
    rounds = 0
    while run["status"] == "waiting":
        assert work_queue(store, small_cfg) > 0
        run = resume(store, run_id, services=services)
        rounds += 1
        assert rounds < 15
    assert run["status"] == "done", run["stages"]

    res = stage_output(store, run, "s02_research")["output"]
    assert res["stats"]["channels_kept"] == {"niche": 3, "adjacent": 1, "master": 1}
    assert all(o["channel_id"] != "UCoff1" for o in res["outliers"])  # off-topic never read
    assert res["stats"]["channels_other_language"] == 1
    # a long-video brief searches every length; only Shorts-only briefs filter to short videos
    assert all("videoDuration" not in p for e, p in yt_transport.params if e == "search")
    assert all(o["channel_id"] != "UChindi1" for o in res["outliers"])
    assert "UCniche1_v0" not in {o["video_id"] for o in res["outliers"]}  # paid promotion
    assert any(o["channel_id"] == "UCadj1" for o in res["outliers"])
    assert all(o["multiple"] >= 3 for o in res["outliers"])
    assert all(o["twins"] and all(t["views"] < o["channel_median"] for t in o["twins"]) for o in res["outliers"])

    dna = stage_output(store, run, "s03_dna")["output"]
    assert set(dna["dna"]) == {o["video_id"] for o in res["outliers"]}
    assert (store.path.parent / "thumbs" / "acc_test").exists()

    ideas = stage_output(store, run, "s04_ideas")["output"]
    assert ideas["ideas"] and not any(c.startswith("UCadj1") for i in ideas["ideas"]
                                      for c in i["source_outlier_ids"])  # not transferable
    assert ideas["dropped"] and all("cites no real outlier" in d["reason"] for d in ideas["dropped"])
    dd = stage_output(store, run, "s05_dedupe")["output"]
    assert dd["stats"]["merged"] >= 4  # one exact duplicate per batch

    gates = stage_output(store, run, "s06_gates")["output"]
    assert gates["killed"] and all(k["kill_reasons"] for k in gates["killed"])
    assert len(gates["survivors"]) <= 12

    rank = stage_output(store, run, "s07_rank")["output"]
    assert len(rank["slate"]) == 5
    slated = [i for i in rank["ranked"] if i["idea_id"] in rank["slate"]]
    assert all(i["calibrated"] is False for i in slated)
    assert len({i["family_id"] for i in slated}) == 2  # one per family until families run out
    assert [i["rank"] for i in rank["ranked"]] == list(range(1, len(rank["ranked"]) + 1))

    # resuming a finished run does nothing new: every stage comes from storage
    calls = len(yt_transport.calls)
    again = resume(store, run_id, services=services)
    assert again["status"] == "done" and all(s.get("cached") for s in again["stages"])
    assert len(yt_transport.calls) == calls


def test_missing_youtube_key_fails_with_a_clear_reason(small_cfg, store, monkeypatch):
    monkeypatch.setattr("ve.core.secrets.get", lambda name, env_file=None: None)
    run_id = create_run(store, small_cfg, BRIEF)
    resume(store, run_id)
    work_queue(store, small_cfg)
    run = resume(store, run_id)
    assert run["status"] == "failed"
    assert "YOUTUBE_API_KEY" in " ".join(run["stages"][-1]["reasons"])
    assert load_run(store, run_id)["stages"][0]["status"] == "ok"


def test_brief_missing_fields_fails(small_cfg, store):
    run = resume(store, create_run(store, small_cfg, {"tenant_id": "t", "topic": "x"}))
    assert run["status"] == "failed" and "missing" in run["stages"][0]["reasons"][0]


def test_find_outliers_uses_own_channel_median(cfg):
    from ve.connectors.youtube import Video

    def v(i, views):
        pub = (NOW - dt.timedelta(days=20 + i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return Video(video_id=f"v{i}", channel_id="c", channel_title="C", title=f"t {i}",
                     description="", published_at=pub, duration_s=600, views=views,
                     likes=None, comments=None, thumbnail_url=None)
    vids = [v(i, 1000) for i in range(20)] + [v(99, 3000), v(98, 2999)]
    out = find_outliers(vids, {"yt_long"}, cfg, NOW)
    assert [o["video_id"] for o in out] == ["v99"]
    assert out[0]["multiple"] == 3.0
    assert find_outliers(vids, {"yt_short"}, cfg, NOW) == []  # 10-minute videos are not Shorts


def test_language_and_paid_promotion_filters(cfg):
    from ve.connectors.youtube import Video
    from ve.stages.s02_research import language_matches

    assert language_matches("en-GB", "en") and language_matches(None, "en")
    assert not language_matches("hi", "en")

    def v(i, views, lang="en", paid=False):
        pub = (NOW - dt.timedelta(days=20 + i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return Video(video_id=f"v{i}", channel_id="c", channel_title="C", title=f"t {i}",
                     description="", published_at=pub, duration_s=600, views=views, likes=None,
                     comments=None, thumbnail_url=None, audio_language=lang, paid_promotion=paid)
    base = [v(i, 1000) for i in range(20)]
    assert find_outliers(base + [v(99, 9000, paid=True)], {"yt_long"}, cfg, NOW, "en") == []
    assert find_outliers(base + [v(99, 9000, lang="hi")], {"yt_long"}, cfg, NOW, "en") == []
    assert [o["video_id"] for o in find_outliers(base + [v(99, 9000, lang="en-US")],
                                                 {"yt_long"}, cfg, NOW, "en")] == ["v99"]


def test_search_can_filter_to_short_videos(store):
    t = FakeTransport()
    yt = YouTube(t, store, "acc_test")
    yt.search_videos("genius marketing move", "2024-12-13T00:00:00Z", 5, duration="short")
    yt.search_videos("genius marketing move", "2024-12-13T00:00:00Z", 5)
    searches = [p for e, p in t.params if e == "search"]
    assert searches[0]["videoDuration"] == "short" and "videoDuration" not in searches[1]


def test_http_transport_backs_off_on_rate_limit():
    import httpx

    from ve.connectors.youtube import HttpTransport, YouTubeError
    replies = iter([429, 503, 200])

    def handler(request):
        code = next(replies)
        return httpx.Response(code, json={"items": []} if code == 200 else
                              {"error": {"errors": [{"reason": "rateLimitExceeded"}]}})
    slept = []
    t = HttpTransport("k", client=httpx.Client(transport=httpx.MockTransport(handler)),
                      sleep=slept.append)
    assert t.get("search", {}) == {"items": []}
    assert slept == [2.0, 4.0]

    t = HttpTransport("k", retries=1, sleep=slept.append, client=httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}}))))
    with pytest.raises(YouTubeError, match="quotaExceeded"):
        t.get("search", {})  # the daily quota is not retried


def test_logline_gate():
    assert logline_gate("One clear sentence about a company.", 30)[0]
    assert not logline_gate("First. Second sentence here.", 30)[0]
    assert not logline_gate(" ".join(["word"] * 31), 30)[0]


def test_lexical_similarity():
    s = cosine_matrix(["How Lego came back from bankruptcy", "How LEGO came back from bankruptcy!",
                       "Why airlines lose money"])
    assert s[0, 1] > 0.99 and s[0, 2] < 0.2
    assert json.dumps(s.tolist())  # plain floats
