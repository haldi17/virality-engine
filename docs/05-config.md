# 05 · Configuration

## Layers (later wins)

1. `config/default.yaml` — system defaults (Paddy-based starting values).
2. `config/profiles/<name>.yaml` — e.g. `paddy-default`, `fast-cheap`, `lab-challenger-x`.
3. Channel overrides (stored per tenant/account).
4. Run overrides (CLI flags or API body).

Resolution = deep merge in that order → validate against `schemas/config.schema.json` →
canonical JSON (sorted keys, no whitespace) → SHA-256 = `config_hash`. Every output record
stores `config_hash`; `RunRecord` stores the full resolved config.

## Rules

- Every leaf setting has: type, allowed range/enum, default, one-line meaning, the stage that
  reads it (`x-stage` in the schema). Unknown keys fail validation (no silent typos).
- Strategies are referenced by registry id with version: `ensemble_pairwise@1`.
- Prompts by id + version: `s07/pairwise_judge@3`.
- Models by **role** (`judge`, `ideas`, `vision`, …) resolved in one place (`ai/roles.py`).
- An **experiment** = base config + a diff. The lab runs both on the same locked benchmark
  and only promotes by rule (`docs/07-lab.md`). A promotion writes a new profile version.
- `ve config show --resolved` prints the resolved config and hash; `ve config diff A B`.

## Settings reference

The authoritative list is `config/default.yaml` (commented). Groups:

| Group | Key settings | Read by |
|---|---|---|
| `baseline` | `outlier_multiple`, `median_window_posts`, `freeze_baseline_on_join`, `yt_short_views_metric`, `floor_metric` | S1, S19 |
| `research` | `lookback_years`, `channels{niche,adjacent,masters}`, `outliers_per_channel`, `failed_twins_per_outlier`, `sources`, `flag_paid_views` | S2, S3 |
| `ideas` | `total_generated`, `pools`, `personas`, `models`, `generators{}`, `must_cite_outlier`, `mix_by_channel_age{}` | S4 |
| `dedupe` | `similarity_max`, `saturation_check` | S5 |
| `kill` | `audience_overlap_min`, `gates{name: hard|soft|off}`, `survivors` | S6 |
| `ranking` | `strategy`, `judges`, `swap_order`, `hypothesis_first`, `stacker_weights{}`, `slate{ideas, show_killed, diversity_floor}`, `sampler` | S7 |
| `packaging` | `titles`, `covers_generated`, `show`, `judge`, `image_provider` | S9 |
| `pretest` | `enabled`, `methods`, `budget_per_idea_usd`, `allocation` | S10 |
| `scripts` | `frameworks`, `show`, `judge`, `ship_bar`, `idea_min`, `max_rewrites`, `critic_panel` | S11, S12 |
| `cut_review` | `enabled`, `checks`, `frames_per_second` | S14 |
| `flight` | `snapshots`, `act_only_vs_prediction` | S17, S18 |
| `learn` | `prior`, `prior_strength`, `demote_after_flops`, `ranker_min_labels`, `pool_across_tenants` | S7, S19 |
| `models` | role → `{model, effort, max_tokens}` | ai |
| `budget` | `max_usd_per_run`, `max_usd_per_stage{}` | ai/cost |
| `lab` | `test_set_version`, `bootstrap_samples`, `seeds`, `promotion{min_ci_low, max_cost_ratio}` | lab |

## Defaults rationale

Defaults come from practitioners (self-reported, `docs/02` §B) or are neutral engineering
choices. None are proven optimal. The lab exists to move them.
