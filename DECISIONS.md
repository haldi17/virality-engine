# Decisions log

One line per decision the building agent makes on its own (conventional choices). Owner decisions live in docs/10-owner-decisions.md.

| Date | Decision | Why |
|---|---|---|
| 2026-12-12 | Config shape lives in pydantic (`core/config_model.py`); `schemas/config.schema.json` is generated from it and a test keeps them equal | `extra="forbid"` catches typos with exact paths; other records stay JSON-Schema-first |
| 2026-12-12 | AI work goes through a task queue that workers pull from (MCP + HTTP), not direct model calls | Owner: subscription now, API later, "a communication protocol"; one protocol for agents, people and API workers |
| 2026-12-12 | One SQLite file (`data/ve.sqlite`) for queue, cache, runs, records; short-lived connections, WAL | Engine, MCP server and web server run as separate processes |
| 2026-12-12 | Budget guard counts API list price on every backend | Keeps subscription use bounded and the numbers right for the API move |
| 2026-12-12 | `mcp` 2.x (`MCPServer`), FastAPI + uvicorn for the web page | Official MCP SDK; small, standard web stack |
