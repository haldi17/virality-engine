# Virality Engine

A system that raises the share of a channel's posts that become **outliers** (≥3× that
platform-format's median) on YouTube and Instagram. It does not predict single videos.

**AI proposes, real viewers decide, the lab picks the AI.**

This folder is a complete handoff: design, evidence, contracts, config and a milestone plan.
No code exists yet. An AI coding agent builds it milestone by milestone.

## Read in this order

| # | File | What it gives you |
|---|------|-------------------|
| 0 | `docs/00-agent-brief.md` | **Start here.** Rules for the agent building this. Non-negotiable. |
| 1 | `docs/01-product.md` | Goal, promise, users, scope, non-goals |
| 2 | `docs/02-evidence.md` | What is verified, what is a hypothesis, what was wrong |
| 3 | `docs/03-architecture.md` | Components, data flow, repo layout, tech stack |
| 4 | `docs/04-stages.md` | The 20 pipeline stages: inputs, outputs, defaults, failure rules |
| 5 | `docs/05-config.md` | Layered config, every setting, hashing, experiments |
| 6 | `docs/06-ai-layer.md` | Strategy registry, model roles, Claude API usage rules |
| 7 | `docs/07-lab.md` | Benchmarks B1–B8, protocol, promotion rule |
| 8 | `docs/08-data-and-compliance.md` | Data model, sources, platform rules, legal limits |
| 9 | `docs/09-roadmap.md` | Milestones M0–M7 with tasks and acceptance tests |
| 10 | `docs/10-owner-decisions.md` | Decisions only the owner can make (ask, don't guess) |
| — | `config/default.yaml` | The default config (Paddy-based starting values) |
| — | `schemas/*.schema.json` | Source-of-truth JSON Schemas for core records |
| — | `docs/design.html` | The visual design page (same content, with diagram and evidence ledger) |

Live design page with the full evidence ledger: https://claude.ai/artifact/86kxRujWkjvnypaf1tCqKN

## Status

- Design: done (2026-12-12), evidence checked claim by claim.
- Code: not started. First milestone: **M0 + M1** (skeleton, config, then the lab).
- Open blocker for later milestones: legal review of YouTube API data rules (see `docs/10-owner-decisions.md`).
