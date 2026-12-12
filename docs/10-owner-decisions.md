# 10 · Decisions only the owner makes

The agent asks; it never assumes these.

| # | Decision | Needed by | Default until decided |
|---|---|---|---|
| D1 | **Legal review of YouTube API data rules** (aggregation across content owners, 30-day storage) and Meta Platform Terms, before pooled learning or a competitor store | M2 (store), M7 (pooling) | `pool_across_tenants: false`; 30-day TTL on all non-authorized data |
| D2 | Budget for live lab runs (M1: B1 + B2) — agent reports an estimate first | M1 live run | No live calls |
| D3 | Image-generation provider for covers/thumbnails | M3 | `image_provider: null` (stage degrades to text briefs) |
| D4 | Embedding model/provider | M1 (similarity baseline, dedupe) | none; agent proposes 2 options with cost |
| D5 | Second model family for idea diversity (and for judge challengers) | M2 | Claude only |
| D6 | Switching any role from `claude-opus-5-5` to a cheaper model after lab results | after M1 | stay on Opus 5.5 |
| D7 | Meta app review + YouTube API quota/audit applications (owner's company account) | M2 | sandbox/test accounts only |
| D8 | Outlier-tool licences (1of10 / ViewStats / OutlierKit / Apify) | M2 | official APIs only |
| D9 | Pilot accounts and their consent/terms | M6 | — |
| D10 | Where the product lives (own brand vs inside Kadre) and pricing (credits by usage, as in Kadre) | M5 | separate service, Kadre-compatible |
