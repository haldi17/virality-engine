"""S7 · Rank: pairwise tournament (both orders, several judges) -> Bradley-Terry ratings;
family base rates from the research data; a Thompson-sampled slate with one idea per
family. The score is a RANK SCORE, not a probability: it isn't calibrated until the lab
and real results exist, and the output says so."""

from __future__ import annotations

import hashlib
import json
import random

import numpy as np

from ve.pipeline.base import Ctx, StageResult, ask_all, chunks, pending_result
from ve.stats.core import Candidate, bradley_terry, family_posterior, thompson_slate

STAGE = "s07_rank"


def make_pairs(ids: list[str], per_idea: int, seed: str) -> list[tuple[str, str]]:
    """Each idea meets about `per_idea` different opponents (deterministic per run)."""
    rng = random.Random(seed)
    pairs: set[tuple[str, str]] = set()
    for _ in range(per_idea):
        order = ids[:]
        rng.shuffle(order)
        for a, b in zip(order[::2], order[1::2]):
            pairs.add((min(a, b), max(a, b)))
    return sorted(pairs)


def run(ctx: Ctx) -> StageResult:
    rc = ctx.cfg.ranking
    brief = ctx.outputs["s00_brief"]["brief"]
    survivors = [dict(i) for i in ctx.outputs["s06_gates"]["survivors"]]
    research = ctx.outputs["s02_research"]
    dna = ctx.outputs["s03_dna"]
    by_id = {i["idea_id"]: i for i in survivors}
    ids = list(by_id)
    pairs = make_pairs(ids, rc.pairs_per_idea, ctx.run_id) if len(ids) > 1 else []
    oriented: list[tuple[str, str]] = []
    for a, b in pairs:
        oriented.append((a, b))
        if rc.swap_order:
            oriented.append((b, a))

    brief_text = json.dumps({k: brief.get(k) for k in ("topic", "audience", "resources")},
                            ensure_ascii=False, indent=1)
    reqs, task_pairs = [], []
    for judge in range(rc.judges):
        for batch in chunks(oriented, rc.pairs_per_task):
            rows = []
            for a, b in batch:
                pid = f"{a}__{b}"
                rows.append({"pair_id": pid,
                             "A": {"title": by_id[a]["title"], "thumbnail": by_id[a]["thumbnail"], "logline": by_id[a]["logline"]},
                             "B": {"title": by_id[b]["title"], "thumbnail": by_id[b]["thumbnail"], "logline": by_id[b]["logline"]}})
            req = ctx.ai.build("s07/pairwise@1", task="s07.pairwise", meta=ctx.meta(STAGE), values={
                "brief": brief_text, "judge_note": f"You are judge {judge + 1} of {rc.judges}.",
                "pairs": json.dumps(rows, ensure_ascii=False, indent=1)})
            reqs.append(req)
            task_pairs.append(batch)
    asked = ask_all(ctx, reqs, STAGE) if reqs else None
    if asked and asked.pending:
        return pending_result(asked, "pairwise judging")

    index = {iid: k for k, iid in enumerate(ids)}
    wins: list[tuple[int, int]] = []
    record = {iid: {"wins": 0, "losses": 0, "hypotheses": []} for iid in ids}
    for req in reqs:
        out = asked.ok.get(req.request_id) if asked else None
        if not out:
            continue
        for v in out["verdicts"]:
            a, _, b = v["pair_id"].partition("__")
            if a not in index or b not in index:
                continue
            w, l = (a, b) if v["winner"] == "A" else (b, a)
            wins.append((index[w], index[l]))
            record[w]["wins"] += 1
            record[l]["losses"] += 1
            record[w]["hypotheses"].append(v["hypothesis"])
    ratings = bradley_terry(len(ids), wins) if wins else np.zeros(len(ids))
    pct = {iid: float((ratings < ratings[index[iid]]).mean()) if len(ids) > 1 else 0.5 for iid in ids}

    # Family base rate: outliers vs their failed twins in that family, shrunk to the global rate.
    global_rate = research["stats"].get("base_rate_global") or 0.05
    global_rate = min(max(global_rate, 0.01), 0.99)
    fam_counts: dict[str, list[int]] = {}
    outliers = {o["video_id"]: o for o in research["outliers"]}
    for vid, d in dna["dna"].items():
        hits, trials = fam_counts.setdefault(d["family_id"], [0, 0])
        fam_counts[d["family_id"]] = [hits + 1, trials + 1 + len(outliers.get(vid, {}).get("twins", []))]
    fam_rate = {f: family_posterior(h, t, global_rate, ctx.cfg.learn.prior_strength).mean
                for f, (h, t) in fam_counts.items()}
    max_rate = max(fam_rate.values()) if fam_rate else 1.0

    w = rc.stacker_weights
    w_pair, w_base = w.pairwise, w.base_rate  # dna_similarity needs embeddings (D4): not used yet
    total_w = (w_pair + w_base) or 1.0
    k = ctx.cfg.learn.prior_strength
    cands, ranked = [], []
    for iid in ids:
        i = by_id[iid]
        base = fam_rate.get(i.get("family_id"), global_rate) / max_rate
        score = (w_pair * pct[iid] + w_base * base) / total_w
        score = max(0.0, score - i.get("penalty", 0.0))
        alpha, beta = 1 + score * k, 1 + (1 - score) * k
        lo, hi = float(np.quantile(np.random.default_rng(0).beta(alpha, beta, 4000), [0.1, 0.9])[0]), \
            float(np.quantile(np.random.default_rng(0).beta(alpha, beta, 4000), [0.1, 0.9])[1])
        i.update({"status": "ranked", "rating": round(float(ratings[index[iid]]), 3),
                  "rating_percentile": round(pct[iid], 3), "family_base_rate": round(fam_rate.get(i.get("family_id"), global_rate), 4),
                  "score": round(score, 3), "score_range": [round(lo, 3), round(hi, 3)],
                  "calibrated": False, **record[iid]})
        i["hypotheses"] = i["hypotheses"][:3]
        cands.append(Candidate(iid, alpha, beta, family=i.get("family_id") or "none",
                               experiment=bool(i.get("experiment"))))
        ranked.append(i)
    ranked.sort(key=lambda i: i["score"], reverse=True)
    for n, i in enumerate(ranked, 1):
        i["rank"] = n
    exp_quota = brief["idea_mix"]["experiment"]
    if rc.sampler == "thompson":
        slate = thompson_slate(cands, rc.slate.ideas, exp_quota,
                               one_per_family=rc.slate.diversity_floor == "1_per_family",
                               seed=int(hashlib.sha256(ctx.run_id.encode()).hexdigest()[:8], 16))
    else:
        slate = [i["idea_id"] for i in ranked[: rc.slate.ideas]]
    for i in ranked:
        if i["idea_id"] in slate:
            i["status"] = "slated"
    reasons = list(asked.failed) if asked else []
    expected = len(oriented) * rc.judges
    if len(wins) < expected:
        reasons.append(f"{expected - len(wins)} of {expected} pairwise verdicts missing")
    return StageResult(status="degraded" if reasons else "ok", reasons=reasons, output={
        "ranked": ranked, "slate": slate,
        "killed": ctx.outputs["s06_gates"]["killed"],
        "note": "score = rank score from pairwise judges + family base rate; NOT a probability "
                "until the lab and real results calibrate it",
        "stats": {"ideas": len(ids), "pairs": len(pairs), "verdicts": len(wins), "judges": rc.judges},
    })
