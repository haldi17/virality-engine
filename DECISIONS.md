# Decisions log

One line per decision the building agent makes on its own (conventional choices). Owner decisions live in docs/10-owner-decisions.md.

| Date | Decision | Why |
|---|---|---|
| 2026-12-12 | Config shape lives in pydantic (`core/config_model.py`); `schemas/config.schema.json` is generated from it and a test keeps them equal | `extra="forbid"` catches typos with exact paths; other records stay JSON-Schema-first |
| 2026-12-12 | AI work goes through a task queue that workers pull from (MCP + HTTP), not direct model calls | Owner: subscription now, API later, "a communication protocol"; one protocol for agents, people and API workers |
| 2026-12-12 | One SQLite file (`data/ve.sqlite`) for queue, cache, runs, records; short-lived connections, WAL | Engine, MCP server and web server run as separate processes |
| 2026-12-12 | Budget guard counts API list price on every backend | Keeps subscription use bounded and the numbers right for the API move |
| 2026-12-12 | `mcp` 2.x (`MCPServer`), FastAPI + uvicorn for the web page | Official MCP SDK; small, standard web stack |
| 2026-12-12 | Built M2 stages S0–S7 before the M1 lab | Owner asked to use the system for a real channel now; the lab still decides which strategies stay |
| 2026-12-12 | Dedupe runs lexical (TF-IDF cosine on logline + title, 0.55) until D4 | No embedding model chosen; the stage notes say it |
| 2026-12-12 | Slate shows a rank score (pairwise + family base rate), marked `calibrated: false` | A probability needs the lab and real results; never present it as one |
| 2026-12-12 | Thumbnails stored beside the database (`data/thumbs/<tenant>/`) with a 30-day expiry; `ve purge` deletes the files | YouTube rules on non-authorized data (docs/08) |
| 2026-12-12 | Repo line endings are LF (`.gitattributes`) | Mixed CRLF/LF from Windows tools made every diff unreadable |
