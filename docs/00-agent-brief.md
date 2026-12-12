# Agent brief: how to work on this project

You are building the Virality Engine from this design. Read every doc in `README.md` order
before writing code. These rules override your defaults.

## The one idea you must not break

AI outputs are **estimates (priors)**, never verdicts. Real-viewer tests and published
results overrule them. The benchmark lab decides which AI setup each stage uses. Any code
path that lets an AI score block, approve or rank something *without* recording it as an
estimate with a range is a bug.

## Rules

1. **Build in milestone order** (`docs/09-roadmap.md`). A milestone is done only when its
   acceptance tests pass. Do not start the next one early.
2. **Every number is config.** No magic numbers in code: thresholds, counts, weights, model
   names, prompt versions, budgets all come from the resolved config (`docs/05-config.md`).
   A new setting gets a schema entry, a default, a one-line meaning and a test.
3. **Every stage writes schema-valid JSON** (`schemas/`). Validate on write. Every record
   carries `tenant_id`, `run_id`, `config_hash` and the strategy ids/versions that made it.
4. **Never invent data.** No fabricated view counts, benchmarks, results or sources. If data
   is missing, the stage reports "missing" and the run continues or stops by config. Never
   fill gaps with plausible numbers. Never present a model's guess as a measurement.
5. **Never claim more accuracy than the lab measured.** Reports state the benchmark, the
   test set version, the range (bootstrap CI) and the cost.
6. **Evidence discipline.** Only rely on facts marked *Verified* in `docs/02-evidence.md`.
   Anything *Self-reported* or *Hypothesis* is a config setting the lab tests, never
   hard-coded truth. If you need a new external fact, verify it from the primary source
   (official docs, the paper itself, the real channel data) and add it to the ledger.
7. **Data rules are law.** Follow `docs/08-data-and-compliance.md`. In the product, use only
   official APIs (YouTube Data/Analytics API, Instagram Graph API). **No scraping**
   (yt-dlp or similar) in product code. Research scripts that read public pages must stay
   in `research/` and never feed the product's database. Respect TTLs (30-day rules).
8. **AI is an accelerator, never a blocker.** A failed, refused or timed-out model call
   degrades to the stage's rule-based fallback and is logged. A run never crashes because
   one model call failed.
9. **Claude API usage** follows `docs/06-ai-layer.md` exactly (official `anthropic` SDK,
   current model ids, adaptive thinking, explicit effort, structured outputs, batches for
   lab runs, prompt caching). Never guess SDK calls: check the SDK docs.
10. **Prompts are versioned files** (`prompts/<stage>/<name>@<version>.md`). Change the
    words, bump the version, re-run the stage's snapshot test.
11. **Cost is a first-class output.** Log input/output/cached tokens and dollars per call,
    per stage and per run. Enforce `budget.max_usd_per_run`.
12. **Tests:** unit tests for every pure function; contract tests (schema round-trip) for
    every stage; one end-to-end test per milestone on fixture data with **no network and no
    model calls** (use recorded responses). Live-model tests are opt-in (`-m live`).
13. **Ask the owner** only for decisions listed in `docs/10-owner-decisions.md` or new
    decisions of the same kind (money, legal, product direction). Everything else: pick the
    conventional option, note it in `DECISIONS.md` with one line of why.
14. **Report honestly.** At the end of each milestone write `reports/M<n>.md`: what was
    built, test output, benchmark numbers with ranges, cost, what is not done, and what
    surprised you. If a result is bad, say so first.
15. **Keep it mergeable into Kadre later:** tenant ids everywhere, JSON Schemas as the
    source of truth, model roles resolved in one place, no global state.

## Definition of done (every milestone)

- Acceptance tests in `docs/09-roadmap.md` pass.
- `pytest` green (offline), `ruff` clean, schemas validate, config loads.
- `reports/M<n>.md` written with real numbers.
- `docs/` updated if behaviour differs from the design (say why).
