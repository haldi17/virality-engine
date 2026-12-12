# 09 · Roadmap: milestones, tasks, acceptance tests

Order is fixed. Each milestone ends with `reports/M<n>.md` (real numbers, honest).

---

## M0 · Skeleton (no AI calls) — DONE 2026-12-12 (`reports/M0.md`)

**Tasks**
1. Repo layout from `docs/03`; `pyproject.toml` (uv), ruff, mypy, pytest.
2. `core/config`: layered load, schema validation (`schemas/config.schema.json` — write it
   from `config/default.yaml`), deep merge, canonical hash, `ve config show/diff`.
3. `core/schemas`: pydantic models for `schemas/*.json`; test that exported schemas match.
4. `core/store` (SQLite), `core/runlog` (RunRecord, cost meter with budget guard).
5. `stats/`: median/floor, hierarchical Beta update, Bradley–Terry, Thompson sampling with
   quota constraints, bootstrap CI. Pure functions, property tests.

**Acceptance**
- `ve config show --resolved` prints config + stable hash; changing one leaf changes the hash;
  an unknown key fails with a clear message.
- Stats unit tests pass, incl. known-answer tests (e.g. BT on a hand-made tournament).
- Budget guard test: a fake call past the cap is refused and the stage marked `degraded`.

## M1 · The lab (first proof)

AI work goes through the task queue (`docs/11`): on the subscription, agent workers
answer it. The API batch path is used only once a key exists (D2, D11).

**Tasks**
1. `ai/`: roles, Anthropic adapter per `docs/06` (structured outputs, effort, caching,
   batches, refusal handling, cost capture), prompt loader, response cache, registry.
2. Strategies: `single_prompt`, `ensemble_vote`, `pairwise_tournament`, `retrieval_grounded`;
   baselines `random`, `similarity_only`.
3. Datasets: **B1** (per `docs/07`, YouTube long + Shorts separately) and **B2** (Upworthy).
4. `lab/runner`, metrics (accuracy, AUC, Brier, bootstrap CI, cost), leaderboard, promotion.
5. Leakage probe and post-cutoff filter for the locked split.

**Acceptance**
- Offline e2e: lab runs on a 20-pair fixture with recorded responses, produces the leaderboard.
- Live run (opt-in, owner approves spend first): B1 ≥ 400 pairs locked + B2 ≥ 1,000 tests;
  leaderboard with CI and $/100 for every strategy × input variant (title / +thumbnail /
  transcript).
- `reports/M1.md` answers plainly: does any strategy beat 50% on B1 with CI excluding 55%?
  Which input matters most? Cost per 100 judgments?

## M2 · Know + Decide (S0–S8)

**Tasks:** connectors (YT Data/Analytics, IG Graph — sandbox/test accounts), S0–S8 per
`docs/04`, TTL purge job, B4 time-travel benchmark, B5 capture UI (CLI is fine).

**Acceptance**
- E2E on fixture channel: brief → 300 ideas → dedupe → gates → slate of 5 with p and range,
  killed list with reasons; every idea cites outlier ids; 80/20 mix matches config per age stage.
- B4 report: match rate vs a `single_prompt` generator baseline, diversity metric.
- No product record of non-authorized data older than 30 days (test with clock override).

## M3 · Make (S9–S15)

**Tasks:** image-gen adapter, packaging lab, scripts (port `viral-script` as a strategy),
blind judging (port `viral-score` rubric as a strategy), shoot plan, cut review (frames +
transcript), platform versions.

**Acceptance**
- E2E on fixture idea: 3 packages per platform, 3 scripts in different frameworks with blind
  score cards, shoot list, cut review on a fixture video.
- B5: owner's blind picks vs system ranking on ≥ 30 pairs, reported with CI.

## M4 · Ship + track (S16–S18)

**Tasks:** publish event + prediction log, flight snapshots via APIs, diagnosis table +
explanations, B7 and B8 benchmarks.

**Acceptance:** replay of a recorded post's 14-day metrics produces correct snapshots,
diagnosis matches the labeled cause on the B8 fixture set.

## M5 · API + minimal UI

FastAPI (tenant-scoped), a simple web view of slate/killed list/packages/scripts/flight.
Kadre-compatible: JSON Schemas shared, tenant ids `acc_<id>`.

## M6 · Pilot

15–20 accounts, 10 weeks, frozen baselines. Weekly report: hit-rate and median lift vs
frozen baseline, with CI; cost per account; what users picked vs what the system ranked.
**This is the number the business depends on.**

## M7 · Learn + real-viewer tests + trained ranker

S19 updates, demotion, judge calibration, LOLA-style pretest allocation, trained ranker as a
lab challenger (only if `pool_across_tenants` is legally allowed or enough per-account data).
