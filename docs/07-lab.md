# 07 · Benchmark lab

The lab answers one question per stage: **which strategy + model + config is best here, at
what cost, with what certainty?** Nothing reaches a real channel without a lab result.

## Benchmarks

| id | Tests | Ground truth (from the real world) | Metric |
|---|---|---|---|
| **B1** same-channel pairs | idea / title / thumbnail / script judges | Outlier vs flop **from the same channel**, view counts hidden | Pairwise accuracy (chance 50%), AUC, Brier, bootstrap CI |
| **B2** Upworthy archive | packaging (headline) judge | 17,681 real headline A/B tests with clicks (public research archive) | Best-of-k accuracy vs published: GPT-4 prompted 38–40%, fine-tuned ~47–49%, random 33% |
| **B3** own Test & Compare | title + thumbnail judge | YouTube's watch-time winner | Accuracy (grows per test) |
| **B4** time-travel ideas | idea generation | Field snapshot up to date T; did generated ideas resemble outliers published after T? | Match rate (embedding ≥ threshold + human check), diversity, cost per match |
| **B5** blind human picks | ideas, scripts | Owner/expert pairwise preferences | Agreement rate |
| **B6** cut review | slow-spot detection | Real retention curves (Analytics `audienceWatchRatio`) | Recall of real drops, false alarms |
| **B7** early prediction | tracking model | Final 14-day label from 1h/24h data | Accuracy/AUC vs view-velocity baseline |
| **B8** diagnosis | S18 | Past posts with labeled causes | Correct-diagnosis rate |

## Building B1 (first, in M1)

1. Source channels: the existing research data (`~/.claude/skills/viral-research/data/`
   has `videos.jsonl` and `channels.json`) for **offline research use only**, plus a fresh
   sample through the **official YouTube Data API** for anything the product keeps.
2. Per channel (≥ 30 videos): median; outliers ≥ 3× median; flops ≤ 0.5× median; pair each
   outlier with a flop of **similar upload date (±90 days) and similar length band**.
3. **Leakage control:** only videos published after the judge model's training cutoff for the
   locked test set; plus a recognition probe ("do you know this video's view count?") —
   drop pairs the model claims to know; prefer channels < 500K subscribers.
4. Each item stores what the judge may see per variant: title only / title + thumbnail /
   transcript / all. Views, likes, comments are **never** shown.
5. Split: 60% open (tuning), 40% **locked** (final checks only). Freeze → `test_set_version`.
6. Respect data rules: store derived labels + ids; refresh/delete raw API metadata per TTL
   (`docs/08`). Dataset build scripts are re-runnable.

## Protocol (every comparison)

1. Same items, same order seeds, both presentation orders for pairwise.
2. Always include baselines: `random`, `single_prompt`, `similarity_only` (nearest-outlier
   embedding), current champion.
3. `seeds` repeats; report mean and **bootstrap 95% CI** (`bootstrap_samples`).
4. Report cost (USD) and wall time per 100 items next to accuracy.
5. Tune only on the open split. The locked split is touched once per candidate.
6. Lab runs use Message Batches (`lab.use_batches`).

## Promotion rule

A challenger replaces the champion for a stage only if:
- its accuracy gain's CI lower bound > `lab.promotion.min_ci_low` (i.e. excludes zero), and
- cost ratio ≤ `lab.promotion.max_cost_ratio`, and
- no regression > 2 points on any other benchmark the stage feeds.

Promotion writes a new profile version (`config/profiles/…@N`) and a line in
`reports/leaderboard.md`.

## Leaderboard format (`reports/leaderboard.md`)

| stage | benchmark | strategy@v | model(s) | config hash | acc | 95% CI | Brier | $/100 | date | status |

## What "good" looks like (decide after M1, don't assume)

If the best judge on B1 is not clearly above 50% (CI excluding ~55%), the pre-publish
ranking is weak in this domain: the product then leans on research + real-viewer tests +
tracking, and the report must say so plainly.
