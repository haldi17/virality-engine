# Virality Engine

A system that raises the share of a channel's posts that become **outliers** (≥3× that
platform-format's median) on YouTube and Instagram. It does not predict single videos.

**AI proposes, real viewers decide, the lab picks the AI.**

## Status

| Part | State |
|---|---|
| Design, evidence, plan | done (`docs/`) |
| **M0 skeleton** | config (layered, typed, hashed), schemas, SQLite store, cost meter + budget guard, statistics (median/floor, hierarchical Beta, Bradley–Terry, Thompson slate, bootstrap): built + tested |
| **AI protocol** | task queue + MCP server + web page + workers. The subscription works today; the API backend is written (off until a key exists). Built + tested |
| M1 lab | next |

## Run it (Windows, Python 3.12)

```bash
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"     # add ,api for the Anthropic SDK later
.venv/Scripts/ve config show --no-resolved           # resolved config hash
.venv/Scripts/ve serve                               # web page: http://127.0.0.1:8765
.venv/Scripts/ve ai ping                             # queues one test task
# then in Claude Code, opened in this folder (it reads .mcp.json):
#   "work the Virality Engine queue"
.venv/Scripts/ve ai ping                             # now: status ok, correct True
.venv/Scripts/python -m pytest -q                    # offline tests
```

The AI protocol in one picture is at the top of `docs/11-ai-backends.md`.

## Read in this order

| # | File | What it gives you |
|---|------|-------------------|
| 0 | `docs/00-agent-brief.md` | **Start here.** Rules for the agent building this. Non-negotiable. |
| 1 | `docs/01-product.md` | Goal, promise, users, scope, non-goals |
| 2 | `docs/02-evidence.md` | What is verified, what is a hypothesis, what was wrong |
| 3 | `docs/03-architecture.md` | Components, data flow, repo layout, tech stack |
| 4 | `docs/04-stages.md` | The 20 pipeline stages: inputs, outputs, defaults, failure rules |
| 5 | `docs/05-config.md` | Layered config, every setting, hashing, experiments |
| 6 | `docs/06-ai-layer.md` | Strategy registry, model roles, Claude API rules |
| 7 | `docs/07-lab.md` | Benchmarks B1–B8, protocol, promotion rule |
| 8 | `docs/08-data-and-compliance.md` | Data model, sources, platform rules, legal limits |
| 9 | `docs/09-roadmap.md` | Milestones M0–M7 with tasks and acceptance tests |
| 10 | `docs/10-owner-decisions.md` | Decisions only the owner can make (ask, don't guess) |
| 11 | `docs/11-ai-backends.md` | **The AI protocol**: queue, MCP, web page, workers, subscription vs API |
| — | `config/default.yaml` | The default config (Paddy-based starting values) |
| — | `schemas/*.schema.json` | Source-of-truth JSON Schemas (config schema generated from `config_model.py`) |
| — | `docs/design.html` | The visual design page (diagram + evidence ledger) |
| — | `reports/M0.md` | What M0 built, test results, what's not done |

Live design page with the full evidence ledger: https://claude.ai/artifact/86kxRujWkjvnypaf1tCqKN
