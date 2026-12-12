# 08 · Data model, sources and compliance

## Entities (JSON Schemas in `schemas/`; all carry `tenant_id`, `run_id`, `config_hash`, `created_at`)

| Entity | Key fields |
|---|---|
| `Account` | platform, handle, external_id, auth status, channel_age_stage, frozen_baseline_id |
| `Baseline` | platform_format, median, floor, window, metric_definition, frozen (bool) |
| `Outlier` | source_platform, video_id, channel_id, channel_median, multiple, metric_definition, possibly_paid, dna{}, twin_ids[], fetched_at, expires_at |
| `DnaFamily` | name, member_ids[], centroid, pooled_hits, pooled_trials |
| `Idea` | logline, generator, source_outlier_ids[], label (proven/experiment), gates{}, p_hit, p_low, p_high, status |
| `PackageVariant` | platform, title, image_ref, judge_results{}, test_results{} |
| `ScriptVersion` | idea_id, framework, text, beats[], score_card{}, judge_versions |
| `CutReview` | render_ref, checks{}, predicted_drops[] |
| `PublishEvent` | platform, post_id, prediction{p, low, high}, hypothesis, experiment{} |
| `FlightSnapshot` | post_id, at (1h…14d), metrics{}, metric_definition_version |
| `Postmortem` | post_id, label (hit/not), multiple_vs_frozen, diagnosis, actions, updates_applied |
| `Label` | kind (pick/rescue/reject/verdict), subject_id, value, reason, by |
| `RunRecord` | resolved_config, strategy_versions{}, model_calls[], tokens, usd, timings |
| `BenchmarkItem` / `BenchmarkResult` | benchmark id, item payload variants, truth, predictions, metrics |

## Sources

| Source | Use | Access |
|---|---|---|
| YouTube Analytics API | own channel: views, engaged views, watch time, retention (`audienceWatchRatio`) | OAuth (authorized data) |
| YouTube Data API | public metadata/statistics for research and outliers | API key; non-authorized data |
| Instagram Graph API (Insights) | own Reels: views, reach, likes, comments, shares, saved, avg watch time, skip rate, reposts | Business/Creator account + Meta app review |
| Instagram Business Discovery | other pro accounts' Reel views/likes/comments | same app; view_count includes paid views |
| Outlier tools (1of10, ViewStats, OutlierKit, Apify) | optional research feed | only with a licence that allows our use; check each one's terms |
| Upworthy Research Archive | lab B2 | public research data, check licence |

## Compliance rules (from the official YouTube API Developer Policies — verified)

1. **Non-authorized data** (other channels' metadata **and statistics**): store ≤ 30 days,
   then refresh or delete. Implement `expires_at` on every such record + a daily purge job.
2. **Authorized data** (a connected customer's own analytics): may be kept longer, but
   re-check authorization every 30 days; delete within 30 days of revocation via Google
   (7 days via our own revoke).
3. **No aggregation of API data across channels** except channels under the same content
   owner. ⇒ `learn.pool_across_tenants` stays **false** for YouTube-derived data until a
   lawyer approves a design. Options to assess: per-account priors only; pooling only labels
   customers create themselves (picks, verdicts, outcomes they enter); separate rules for
   Instagram after reviewing Meta's Platform Terms.
4. **Derived metrics** shown to users need disclosure of how they are calculated.
5. **No scraping** in product code (YouTube ToS). Research verification scripts live in
   `research/` only.
6. Instagram: Meta Platform Terms and app review apply; review before storing competitor data
   (not yet reviewed — owner decision).
7. Instagram fixes never re-upload near-duplicate videos (unoriginal-content risk).

## Metric definitions are versioned

Platforms change what a "view" means (YouTube Shorts: starts/replays vs engaged views;
co-views in public counts from Nov 2026; Instagram views replaced plays/impressions in
2025). Every metric stored carries `metric_definition` (e.g. `yt.engaged_views.v1`) and
baselines never mix definitions.
