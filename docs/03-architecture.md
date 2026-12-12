# 03 · Architecture

## Five phases, one loop

```
DATA IN: own-channel APIs (YT Analytics, IG Insights) · competitor outliers (YT Data API,
         IG Business Discovery, licensed outlier tools) · transcripts · thumbnails · frames
   │
   ▼
KNOW ──► DECIDE ──► MAKE ──► SHIP ──► LEARN ─┐
S0–S3    S4–S8      S9–S15   S16      S17–S19│
   ▲        ▲          ▲                     │
   │        └── real viewers (Trial Reels,   │
   │            paid micro-tests, Test &     │
   │            Compare) overrule priors     │
   └──────── updates baselines, hit-rates, judge weights ◄┘

UNDERNEATH:  CONFIG REGISTRY (every number/strategy/model/prompt, layered, hashed)
             BENCHMARK LAB  (scores strategies, promotes winners into config)
```

## Components

| Component | Responsibility | Talks to |
|---|---|---|
| `core/config` | Load layered YAML, validate against schema, resolve, hash | everything |
| `core/schemas` | Pydantic models generated from / checked against `schemas/*.json` | everything |
| `core/store` | Persistence (SQLite in dev, Postgres later) + artifact files; TTL enforcement | stages, lab |
| `core/runlog` | RunRecord: config hash, strategy versions, model calls, tokens, cost, timings | stages, ai |
| `ai/` | Model-role resolution, prompt loader, the AI protocol (task queue, backends, workers), strategy registry | stages, lab |
| `mcp_server` | MCP endpoint for agent workers (Claude Code on the subscription) | queue |
| `web/` | Web page + REST API over the queue (watch, answer, share later) | queue |
| `connectors/` | Official API clients: YouTube Data, YouTube Analytics, Instagram Graph; outlier-tool adapters | KNOW, LEARN |
| `stages/s00…s19` | One module per stage; pure input → output contracts | pipeline |
| `pipeline/` | Runs stages in order for a tenant + brief; resumable; per-stage caching | CLI, API |
| `lab/` | Datasets, benchmark runners, metrics, leaderboard, promotion | ai, config |
| `stats/` | Medians, floors, hierarchical Beta, Bradley–Terry, Thompson sampling, bootstrap CI | stages, lab |
| `api/` (M5+) | FastAPI for UI/Kadre; tenant-scoped | pipeline, store |
| `research/` | One-off verification scripts (may read public pages). **Never imported by product code.** | — |

## Tech stack (defaults; change only with a line in DECISIONS.md)

- Python 3.12, `uv` for env, `pytest`, `ruff`, `mypy --strict` on `core/` and `stats/`.
- `pydantic` v2 models; JSON Schemas in `schemas/` are the source of truth (a test asserts
  the models' exported schemas match the files).
- Storage: SQLite + SQLAlchemy in dev; Postgres in prod. Artifacts (images, transcripts) on
  disk under `data/<tenant>/…` in dev, S3-compatible later.
- Embeddings: a provider adapter (`ai/embed`) — model chosen in config; vectors stored with
  the record; cosine in numpy (no vector DB until needed).
- LLM: official `anthropic` Python SDK (see `docs/06-ai-layer.md`). Other model families
  only via their official SDKs behind the same adapter interface.
- Image generation (covers/thumbnails): adapter interface; provider chosen in config
  (owner decision).
- CLI: `typer` (`ve run`, `ve lab run`, `ve lab report`, `ve config show`).
- Jobs: plain function calls + a resumable run directory in M1–M4; a queue only at M5.

## Repo layout

```
virality-engine/
  README.md  DECISIONS.md  pyproject.toml
  config/default.yaml  config/profiles/*.yaml
  schemas/*.schema.json
  prompts/<stage>/<name>@<version>.md
  src/ve/
    core/{config,schemas,store,runlog}.py
    stats/{baseline,beta,bt,thompson,bootstrap}.py
    ai/{roles,anthropic_adapter,embed,prompts,registry,cost}.py
    ai/strategies/{single,chain,critic_loop,ensemble_vote,pairwise_tournament,debate,retrieval,embedding_clf,stacker}.py
    connectors/{yt_data,yt_analytics,ig_graph,outlier_tools}.py
    stages/s00_brief.py … s19_learn.py
    pipeline/run.py
    lab/{datasets,benchmarks,runner,metrics,leaderboard,promote}.py
    cli.py
  research/          # verification-only scripts, not imported by src/
  tests/{unit,contract,e2e,live}/
  fixtures/          # recorded API + model responses for offline tests
  reports/           # M<n>.md milestone reports, lab leaderboards
  docs/
```

## Cross-cutting rules

- **Tenancy:** every record has `tenant_id` (`acc_<id>`); queries are tenant-scoped.
- **Determinism:** stages are pure given (inputs, resolved config, model responses). Model
  responses are cached by (role, model, prompt version, input hash) so reruns are cheap and
  tests replay them.
- **Failure:** a stage returns `status: ok | degraded | failed` with reasons; `degraded` means
  a fallback rule ran. The pipeline continues past `degraded`, stops on `failed` unless
  config says skip.
- **Cost guard:** the run meter refuses new calls past `budget.max_usd_per_run` and marks the
  stage `degraded`.
