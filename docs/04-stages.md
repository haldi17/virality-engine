# 04 · Stages S0–S19

Each stage: `run(inputs, cfg, ctx) -> StageResult{status, output, reasons, cost}`.
`output` validates against the named schema. `ctx` carries tenant, run id, model router,
store, cost meter. Defaults below are config (`docs/05-config.md`); strategies come from
the registry (`docs/06-ai-layer.md`).

---

## KNOW

### S0 · Brief + channel
- **In:** user brief (topic or "propose topics", goal, audience, language, platforms,
  resources: who/where can film, budget), connected accounts.
- **Does:** fills gaps from channel history; asks only for missing `brief.required_fields`.
  Determines **channel age stage** (`new` <5 posts, `early` 5–10, `established` >10 per platform).
- **Out:** `Brief` (schema `brief`). **Fallback:** if no history, stage = `new`.

### S1 · Baselines
- **In:** the account's posts per platform/format from official APIs.
- **Does:** median and floor (`baseline.floor_metric`, default p10) per platform×format over
  `baseline.median_window_posts`; **freezes** the pre-join baseline on first run
  (`freeze_baseline_on_join`); stores the metric definition used (e.g. YouTube Shorts:
  `engaged_views` from Analytics, not public views).
- **Out:** `Baseline` records. **No AI.**

### S2 · Field research
- **In:** brief, seed channels, config `research.*`.
- **Does:** finds niche, adjacent and "master storyteller" channels; computes each channel's
  median; lists outliers (≥ `outlier_multiple` × that channel's median, within
  `lookback_years`) and `failed_twins_per_outlier` near-duplicates that flopped (same
  channel, similar topic by embedding, < median). Instagram via Business Discovery; flag
  `possibly_paid` when the account runs ads or view spikes look boosted (view_count includes
  paid).
  YouTube: for a Shorts-only brief, the search plan (`search_plan@2`) writes Shorts-style
  queries and names channels that post Shorts, and searches use `videoDuration=short`.
  With `match_language`, channels whose recent videos are mostly spoken in another
  language are dropped before the relevance filter, and other-language videos are left out
  of medians; with `skip_paid_promotion`, creator-declared paid promotions can't be
  outliers or twins (they still count toward the median).
- **Out:** `Outlier` records (+ twins). AI only proposes candidate channels; numbers come
  from APIs. **Respect TTLs** (`docs/08`).

### S3 · DNA breakdown
- **In:** outliers + twins (transcripts, thumbnails, first frames).
- **Does:** extracts per video: concept motif, title pattern, cover/thumbnail composition,
  first line, story shape, length band, ending, emotion, send reason, why it beat *that*
  channel, and **what differs from its failed twins**; plus `transferable`: could this
  channel, with the brief's resources, make its own version (no presenter, no TV clips,
  on topic)? S4 only cites transferable outliers and families that have one. Groups into **DNA families** by
  embedding (+ LLM naming).
- **Strategy default:** `retrieval_grounded` + vision for images; JSON via structured output.
- **Out:** `Outlier.dna`, `DnaFamily`.

## DECIDE

### S4 · Idea generation
- **Generators** (weights in config): `remake` (own winners with a twist), `adapt` ("our
  version of this outlier"), `recombine` (concept from A + title pattern from B + thumbnail
  from C), `raise_ceiling` (reframe narrow → broad, same niche), `crossover` (two formats or
  niches; experiment slot).
- **Diversity:** `ideas.pools` parallel pools, each with a different persona + step-by-step
  reasoning, across ≥2 model families when configured. No temperature tricks (unsupported).
- **Mix:** proven vs experiment by channel age (`ideas.mix_by_channel_age`).
- **Rule:** every non-experiment idea cites ≥1 source outlier id (`must_cite_outlier`).
- **Out:** ~`ideas.total_generated` `Idea` records (status `generated`).

### S5 · Dedupe + diversity
- Embedding cosine > `dedupe.similarity_max` → merge (keep best-sourced). Flags saturation
  (many existing videos on the same angle). **Out:** `Idea.status = unique | merged`.

### S6 · Kill gates
- Gates (each `hard` kills, `soft` adds a rank penalty): `logline_one_line`,
  `glance_one_second`, `thumbnailable`, `new_viewer_ok`, `promise_deliverable`,
  `feasible_with_resources`, `not_saturated`, `not_known_trivia`; plus
  `audience_overlap_min` (ideas below it go to the experiment slot or die).
- Rules first where possible (word counts, resource list); judge ensemble otherwise.
- **Out:** `Idea.gates{}` with pass/fail + reason; survivors ≈ `kill.survivors`.

### S7 · Rank
- Probability of outlier with a range, built in three layers:
  1. **Base rate:** hierarchical Beta for the idea's DNA family × niche × platform
     (pooling across accounts only where `docs/08` allows; otherwise per account + public
     outlier priors).
  2. **AI evidence:** stacker over: pairwise ensemble rating (Bradley–Terry, both orders,
     `ranking.judges`), similarity to outliers vs twins, novelty/saturation, trained ranker
     (when promoted). Weights from config until the lab fits them.
  3. **Test evidence:** any real-viewer results (S10) update the posterior.
- **Slate:** Thompson sampling with constraints: experiment quota, `diversity_floor`,
  feasibility. **Out:** ranked `Idea`s with `p_hit`, `p_low`, `p_high`; top `slate.ideas`.

### S8 · Human pick
- Show slate + killed list. Record pick, rescues, rejections (with reasons) as `Label`s.
- **No AI.** The owner/creator decides.

## MAKE

### S9 · Packaging lab
- Per platform: `packaging.titles` titles, `packaging.covers_generated` cover/thumbnail
  images (image-gen adapter), glance test by vision judges; YouTube and Instagram packages
  separate. **Out:** `PackageVariant`s, top `packaging.show`.

### S10 · Real-viewer pretest (optional, `pretest.enabled`)
- Instagram Trial Reels for hooks; paid micro-tests for covers/titles within
  `pretest.budget_per_idea_usd`; allocation `llm_prior_bandit` (LOLA pattern). YouTube Test &
  Compare happens after publish (not for Shorts).
- **Out:** `TestResult`s; S7 posterior updated.

### S11 · Scripts
- Same idea in `scripts.frameworks`: `outlier_mirror` (closest outlier's beat rhythm and
  word count), `man_in_hole` (but/therefore), `hook_ending_first` (hypothesis), 
  `challenge_stakes`; long-form: promise → causal middle → re-engagement → payoff.
- Can wrap the existing `viral-script` skill logic as a strategy.
- **Out:** `ScriptVersion`s.

### S12 · Script judging
- Blind rubric score (fresh judge, no writer context; `viral-score` rubric as a strategy),
  pairwise between scripts, critic panel (`core, casual, new, sound_off`) as **fault-finders**,
  fact-check list. Rewrite up to `max_rewrites`; if idea score < `idea_min` → back to S4.
- **Out:** scored `ScriptVersion`s; top `scripts.show`.

### S13 · Shoot plan
- Shot list, extra hook takes, only feasible shots. **Out:** `ShootPlan`.

### S14 · Cut review
- On the edited file: sample frames (Claude takes images, not video) + transcript; checks
  `first_3s_sound_off`, `captions_readable`, `safe_zones` (per platform), `slow_spots`,
  `promise_paid`. Predicted drop points saved for lab B6. **Out:** `CutReview`.

### S15 · Platform versions
- Length, hook framing, captions, metadata, CTA (send/save/answerable comment on IG; no
  spoken "follow"), cover per platform. **Out:** `Render` specs.

## SHIP

### S16 · Publish + predict
- Logs `p_hit` with range, hypothesis text, experiment design (which variant, which test),
  config hash. **Out:** `PublishEvent`. (Publishing itself may be manual in M1–M5.)

## LEARN

### S17 · Track
- Snapshots at `flight.snapshots` via official APIs; normalised metrics with metric-definition
  version. **Out:** `FlightSnapshot`s.

### S18 · Diagnose + fix
- Rule table first (below), LLM writes the explanation. Acts only relative to the logged
  prediction (`act_only_vs_prediction`).

| Pattern | Diagnosis | YouTube action | Instagram action |
|---|---|---|---|
| Few impressions, low CTR | idea or package | Test & Compare new title/thumb (not Shorts) | new cover + caption |
| High CTR, early drop | promise mismatch | match package to video | next video opens differently |
| Good watch, low CTR | weak package | repackage now; remake later | new cover; remake later |
| High skip rate (first 3 s) | weak hook | — | next hook from another family; Trial Reel |
| Good watch, few sends | no send reason | add send reason to format | same |
| Outlier | proven DNA | series fast | same |
| `demote_after_flops` flops in a family | format dead here | demote | demote |

Instagram: never re-upload near-duplicates (unoriginal-content risk).

### S19 · Learn
- Final label at 14 d (hit / not, multiple of frozen median). Updates: family Beta counts,
  demotions/promotions, judge calibration (Brier per judge → stacker weights), transfer
  matrix (YT→IG and back), labels for B5 and the ranker. **Out:** `Postmortem`.
