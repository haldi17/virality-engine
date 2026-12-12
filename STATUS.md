# Status — read this first (updated 2026-12-12)

For the next agent picking this up. Then read `docs/00-agent-brief.md` (the rules) and
`docs/11-ai-backends.md` (how AI work is done here).

## Where we are

| Part | State |
|---|---|
| Design, evidence, plan (`docs/00–11`, `docs/design.html`) | done |
| M0 skeleton: config, schemas, store, cost meter, statistics | done, tested (`reports/M0.md`) |
| AI protocol: task queue + MCP server + web page + workers (subscription now, API backend written but off) | done, tested |
| M2 part 1: ideas pipeline S0, S2–S7 + web page `/runs` with Pick / Reject / Rescue | built, tested **only on fakes** (fake YouTube, fake worker) |
| First real run | **not started** — waiting for the owner's YouTube API key |
| M1 lab, S1 baselines, S8 pick → next stages, S9+ (make, ship, learn), Instagram | not started |

Tests: `.venv/Scripts/python.exe -m pytest -q` → 48 passed. Lint: `ruff check src tests` clean.

## The first real case

The owner wants a **new English YouTube channel telling stories of successful businesses:
their strategy and how they solved hard problems**. Brief: `briefs/business-stories.yaml`.
The owner asked to use this system for it rather than brainstorm by hand.

Open questions for the owner (ask, don't guess):
1. **On camera or faceless?** The owner wrote "no faceless", which can be read either way.
   The brief has `resources.on_camera: unknown`; the feasibility gate needs it.
2. **Long videos, Shorts, or both?** The brief has `platforms: [yt_long]` for now.
3. **The YouTube Data API key**: the owner was given the steps (Cloud project → enable
   YouTube Data API v3 → API key restricted to that API) and will put
   `YOUTUBE_API_KEY=...` in `.env` at the repo root (git-ignored). **Never search the
   owner's files for keys**; ask.

## How to do the first real run

```bash
.venv/Scripts/ve.exe run new --brief briefs/business-stories.yaml   # stops when AI work is queued
# answer the queued tasks: in Claude Code opened in this folder (.mcp.json), "work the
# Virality Engine queue" — or as the agent yourself through the ve_* MCP tools
.venv/Scripts/ve.exe run resume <run_id>                              # repeat until "done" (~6 rounds)
.venv/Scripts/ve.exe serve                                            # http://127.0.0.1:8765/runs
```

Expect: about 2,000–3,000 of the 10,000 free daily API units; 300 ideas means 12 idea
tasks + 30 gate tasks + ~150 pairwise tasks across 3 judges, so the ranking round is the
long one. Watch the result like an editor before showing the owner: do the outliers look
like real business-story hits, are the top 5 concrete and different from each other, do
the killed reasons make sense? Report rough edges honestly.

## Next tasks, in order

1. **First real run** (above), then fix what it shows (prompts are `@1`: a wording change
   means a new `@2` file, never editing a version in place).
2. **S8 human pick**: labels are saved (`records` kind `label`), but nothing consumes them
   yet. Picks should become the input of S9+; rejects/rescues become training signal.
3. **Missing parts of M2** (`docs/09-roadmap.md`):
   - S1 baselines for channels with history (new channel: skip; brief has `existing_posts: 0`);
   - B4 time-travel benchmark;
   - Instagram connector;
   - the slate shows a *rank score*, not the calibrated `p` the acceptance asks for. Calibration needs the lab (M1) and real results; keep saying "not a probability" until then.
4. **Embedding dedupe + `dna_similarity` stacker weight**: blocked on owner decision D4.
   Dedupe runs lexical (TF-IDF) and says so in the stage notes.
5. **M1 lab**: B1/B2 datasets, strategies, leaderboard. It runs on the subscription
   through the queue (D2).

## Code map (what was added for M2 part 1)

- `src/ve/pipeline/base.py`: `Ctx`, `StageResult`, `ask_all`.
- `src/ve/pipeline/run.py`: `STAGES`, `create_run`, `resume`. The config is frozen at run start, each stage's output is stored, and the run is resumable. Platform-data stages expire after 30 days.
- `src/ve/stages/s00_brief.py`: brief checks, channel age stage.
- `src/ve/stages/s02_research.py`:
  - the AI search plan;
  - YouTube search → channels → AI channel filter;
  - `find_outliers` (≥3× the channel's own median per format, failed twins by title similarity and date window).
- `src/ve/stages/s03_dna.py`: DNA per outlier with thumbnails (stored beside the database, they expire), then families.
- `src/ve/stages/s04_ideas.py`: persona pools. Ideas citing no real outlier are dropped.
- `src/ve/stages/s05_dedupe.py`: lexical dedupe (`src/ve/stats/text.py`).
- `src/ve/stages/s06_gates.py`: a logline rule, then the judge. Hard fails kill, soft fails cost rank.
- `src/ve/stages/s07_rank.py`:
  - pairwise in both orders × judges → Bradley–Terry;
  - family base rate (Beta, shrunk to the global rate);
  - Thompson top 5 with one per family.
- `src/ve/connectors/youtube.py`: YouTube Data API v3, official only. It caches responses for 30 days and counts quota units.
- `prompts/s02…s07/*@1.md`: stage prompts. Page and channel text are passed as data.
- `src/ve/web/static/runs.html` + `/api/runs*` in `src/ve/web/app.py`: the run page.
- `ve run new|resume|show` in `src/ve/cli.py`.
- `tests/unit/test_pipeline.py`: a full run with `FakeTransport` + a fake worker. Copy this pattern for new stages.

## Gotchas

- Windows: use the venv's Python (`.venv/Scripts/python.exe`); the CLI forces UTF-8 output.
- The repo is LF (`.gitattributes`). Windows tools may write CRLF; `git add --renormalize .`.
- After changing `core/config_model.py`, run `ve config schema --write` (a test checks it).
- `mcp` 2.x: `from mcp.server.mcpserver import MCPServer`. `mcp.server.fastmcp` is gone.
- AI answers always go through the queue's validation. Never write answers into SQLite by hand.
- Subscription use is for development and the lab only. Customers need the API (D11).
- Commit and push as you go (owner's standing instruction). Small, clear commits.
