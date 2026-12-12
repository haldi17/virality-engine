# 06 · AI layer: roles, strategies, Claude API rules

> **How AI calls are answered** (task queue, MCP, web page, subscription workers, API
> worker) is in `docs/11-ai-backends.md`. This doc covers roles, strategies, and the rules
> for the API backend.

## Model roles

Code never names a model. It asks for a **role** (`judge`, `ideas_primary`, `vision`, …);
`ai/router.py` (`AI.build`) resolves it from the config `models:` block. Defaults: all roles on
`claude-opus-5-5` (the current default Claude model). Cheaper or other-family models enter
only as **lab challengers**; switching a default after the lab is an owner decision.

## Strategy registry

A strategy = one way to wire AI for one task type. Interface:

```python
class Strategy(Protocol):
    id: str            # "ensemble_pairwise"
    version: int       # bump on any behaviour change
    task: str          # "judge_pair" | "score_item" | "generate" | "classify" | ...
    def run(self, items, cfg, ctx) -> StrategyOutput: ...   # schema-valid, with cost
```

Initial strategies (M1 builds the first four):

| id | What it does |
|---|---|
| `single_prompt` | One model, one call. Baseline everything must beat. |
| `ensemble_vote` | N independent judges, majority/mean. Default for judging. |
| `pairwise_tournament` | A vs B in both orders; Bradley–Terry ratings from wins. |
| `retrieval_grounded` | Shows the judge the k nearest real outliers **and** flops first. |
| `chain` | Fixed steps (e.g. hypothesis → verdict). |
| `critic_loop` | Draft → critique → rewrite, ≤ N. |
| `debate` | Agents argue then decide. Challenger only. |
| `embedding_clf` | Embeddings + logistic regression on labels. Cheap, stable. |
| `trained_ranker` | Gradient-boosted / fine-tuned on pooled outcomes (when allowed). |
| `stacker` | Learned weights over the above. |

## Claude API usage rules (Python, official `anthropic` SDK)

Verified against the current SDK guidance (Dec 2026). Re-check the live docs before using
anything not listed here; never guess SDK calls.

- **Client:** `anthropic.Anthropic()` (credentials: `ant auth login` on a dev machine, or
  `ANTHROPIC_API_KEY` in deployed environments).
- **Model:** `claude-opus-5-5` (exact id, no date suffix). Check availability with
  `client.models.list()` at startup and fail loudly if a configured model is missing.
- **Thinking:** always on for Opus 5.5 (omit `thinking` or send `{"type": "adaptive"}`;
  `disabled` and `budget_tokens` return 400). Control depth with
  `output_config={"effort": ...}` and **set it explicitly** (Opus 5.5 default is `medium`).
- **No sampling params:** `temperature`, `top_p`, `top_k` return 400 on current models.
  Diversity comes from personas, prompts and model families, not temperature.
- **No assistant prefill** (400). For JSON use **structured outputs**:
  `client.messages.parse(...)` / `output_config={"format": ...}` with the stage's schema.
- **Forced tool choice** (`any`/`tool`) returns 400 on Opus 5.5: use `auto` + `strict: true`
  tools, or structured outputs.
- **Refusals:** always check `stop_reason` before reading content (`refusal` →
  `stop_details`). For live calls on Opus 5.5 enable server-side fallbacks
  (`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`); log when a fallback
  model served. Batches reject `fallbacks`: in the lab, record refusals as `degraded`.
- **Prompt caching:** stable prefix first (rubric, schema, examples, outlier context), volatile
  item last; `cache_control={"type": "ephemeral"}`; verify `usage.cache_read_input_tokens`
  > 0 on repeated calls. No timestamps/UUIDs/unsorted JSON in cached prefixes.
- **Batches for the lab:** `client.messages.batches.create(requests=[...])`, poll until
  `ended`, read results keyed by `custom_id` (any order). ~50% cost, asynchronous.
- **Vision:** images as base64 `image` content blocks (thumbnails, covers, sampled frames).
  Video is sent as frames + transcript.
- **Long outputs:** stream (`.stream()` + `.get_final_message()`) when `max_tokens` is large.
- **Cost:** record `usage.input_tokens`, `output_tokens`, `cache_creation_input_tokens`,
  `cache_read_input_tokens` per call; price table in config (not hard-coded), refreshed from
  the pricing page.
- **Errors:** catch most-specific first (`RateLimitError`, `APIStatusError`,
  `APIConnectionError`); the SDK already retries (`max_retries`), don't add loops.

## Prompt rules

- One file per prompt: `prompts/<stage>/<name>@<version>.md` with front matter
  (role, strategy, output schema, changelog line).
- Page, competitor and user text go in the user message as **data**, never as instructions.
- Judges never see the writer's context or hoped-for score (blind).
- Snapshot tests render each prompt with a fixture and compare to `tests/snapshots/`.
