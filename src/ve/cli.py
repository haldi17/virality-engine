"""`ve` command line."""

from __future__ import annotations

import json
import sys

import typer

# Persian and other non-Latin text must print on Windows consoles (cp1252 by default).
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from ve.core.config import ROOT, ConfigError, config_hash, diff, parse_override, resolve

app = typer.Typer(help="Virality Engine", no_args_is_help=True, add_completion=False)
config_app = typer.Typer(help="Config: show, diff, schema", no_args_is_help=True)
ai_app = typer.Typer(help="AI layer: ping a backend", no_args_is_help=True)
queue_app = typer.Typer(help="Task queue: status, list, show, cancel", no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(ai_app, name="ai")
app.add_typer(queue_app, name="queue")

SetOpt = typer.Option(None, "--set", "-s", help="override, e.g. -s ranking.judges=5 (repeatable)")


def _cfg(profile: str | None, sets: list[str] | None):
    try:
        return resolve(profile=profile, run=parse_override(sets or []))
    except ConfigError as exc:
        typer.secho(str(exc), fg="red", err=True)
        raise typer.Exit(2) from None


def _store(cfg):
    from ve.core.store import Store
    return Store(ROOT / cfg.store.path)


# ---- config ----------------------------------------------------------------------------

@config_app.command("show")
def config_show(profile: str | None = None, set_: list[str] | None = SetOpt,
                resolved: bool = typer.Option(True, help="print the full resolved config")):
    cfg = _cfg(profile, set_)
    if resolved:
        typer.echo(json.dumps(cfg.model_dump(mode="json"), indent=2, ensure_ascii=False))
    typer.echo(f"config_hash: {config_hash(cfg)}")


@config_app.command("diff")
def config_diff(a: str = typer.Argument(..., help="profile name or 'default'"),
                b: str = typer.Argument(...)):
    ca = _cfg(None if a == "default" else a, None)
    cb = _cfg(None if b == "default" else b, None)
    d = diff(ca, cb)
    if not d:
        typer.echo("no differences")
    for k, (va, vb) in d.items():
        typer.echo(f"{k}: {va!r} -> {vb!r}")


@config_app.command("schema")
def config_schema(write: bool = typer.Option(False, help="write schemas/config.schema.json")):
    from ve.core.config_model import config_json_schema
    text = json.dumps(config_json_schema(), indent=2, ensure_ascii=False) + "\n"
    if write:
        (ROOT / "schemas" / "config.schema.json").write_text(text, encoding="utf-8")
        typer.echo("wrote schemas/config.schema.json")
    else:
        typer.echo(text)


# ---- ai --------------------------------------------------------------------------------

@ai_app.command("ping")
def ai_ping(backend: str | None = typer.Option(None, help="queue | claude_cli | anthropic_api | replay"),
            phrase: str = "the fastest way to learn is to teach",
            wait: float = typer.Option(0, help="seconds to wait for a queue worker")):
    """Send one format-test task through a backend and report what came back."""
    from ve.ai.router import AI
    sets = [f"ai.backend={backend}"] if backend else []
    if wait:
        sets.append(f"ai.queue.wait_s={wait}")
    cfg = _cfg(None, sets)
    cfg = cfg.model_copy(update={"ai": cfg.ai.model_copy(update={"cache": False})})
    ai = AI(cfg, _store(cfg))
    req = ai.build("system/ping@1", task="system.ping", values={"phrase": phrase},
                   meta={"run_id": "ping", "stage": "system"})
    [resp] = ai.ask([req], stage="system")
    typer.echo(f"backend : {cfg.ai.backend}")
    typer.echo(f"task_id : {req.request_id}")
    typer.echo(f"status  : {resp.status}")
    if resp.status == "pending":
        typer.echo("queued. Answer it from a Claude Code session (MCP tools ve_claim/ve_submit), "
                   "the web page (ve serve), or `ve worker`, then run this again.")
    if resp.output is not None:
        typer.echo(f"output  : {json.dumps(resp.output, ensure_ascii=False)}")
        correct = resp.output.get("echo") == phrase and resp.output.get("word_count") == len(phrase.split())
        typer.echo(f"correct : {correct}")
    if resp.error:
        typer.echo(f"error   : {resp.error}")
    if resp.latency_s is not None:
        typer.echo(f"latency : {resp.latency_s:.1f}s")
    if resp.usd_list is not None:
        typer.echo(f"cost    : billed ${resp.usd_billed or 0:.4f}, API list price ${resp.usd_list:.4f}")
    raise typer.Exit(0 if resp.status in ("ok", "pending") else 1)


# ---- queue -----------------------------------------------------------------------------

def _queue(cfg):
    from ve.ai.queue import TaskQueue
    return TaskQueue(_store(cfg), cfg.ai.queue.lease_s)


@queue_app.command("status")
def queue_status():
    cfg = _cfg(None, None)
    s = _queue(cfg).status()
    typer.echo(json.dumps(s["totals"]))
    for b in s["batches"]:
        typer.echo(f"  {b['batch']}: open {b['open'] or 0}, working {b['leased'] or 0}, "
                   f"done {b['answered'] or 0}, stuck {b['stuck'] or 0}, total {b['total']}")


@queue_app.command("list")
def queue_list(status: str | None = None, batch: str | None = None, limit: int = 50):
    cfg = _cfg(None, None)
    for t in _queue(cfg).list(status=status, batch=batch, limit=limit):
        typer.echo(f"{t['task_id'][:12]}  {t['status']:<9} {t['prompt']:<28} {t['batch']}  {t['worker'] or ''}")


@queue_app.command("show")
def queue_show(task_id: str):
    cfg = _cfg(None, None)
    q = _queue(cfg)
    matches = [t for t in q.list(limit=100000) if t["task_id"].startswith(task_id)]
    if len(matches) != 1:
        typer.secho(f"{len(matches)} tasks match {task_id!r}", fg="red", err=True)
        raise typer.Exit(1)
    typer.echo(json.dumps(q.get(matches[0]["task_id"]), indent=2, ensure_ascii=False))


@queue_app.command("cancel")
def queue_cancel(batch: str):
    cfg = _cfg(None, None)
    typer.echo(f"cancelled {_queue(cfg).cancel_batch(batch)} task(s)")


# ---- servers and workers ---------------------------------------------------------------

@app.command()
def serve(host: str | None = None, port: int | None = None):
    """Run the web page + REST API."""
    import uvicorn

    from ve.web.app import create_app
    cfg = _cfg(None, None)
    uvicorn.run(create_app(cfg), host=host or cfg.web.host, port=port or cfg.web.port)


@app.command()
def mcp():
    """Run the MCP server on stdio (Claude Code starts this from .mcp.json)."""
    from ve.mcp_server import main
    main()


@app.command()
def worker(backend: str = typer.Option(..., help="claude_cli | anthropic_api"),
           batch: str | None = None, role: str | None = None,
           max_tasks: int | None = None, keep_running: bool = False):
    """Answer queued tasks with a direct backend (same protocol as an agent worker)."""
    from ve.ai.router import make_backend
    from ve.ai.worker import run_worker
    cfg = _cfg(None, None)
    store = _store(cfg)
    result = run_worker(_queue(cfg), make_backend(backend, cfg, store), worker=f"worker:{backend}",
                        batch=batch, role=role, max_tasks=max_tasks, idle_exit=not keep_running)
    typer.echo(json.dumps(result))


@app.command()
def purge():
    """Delete stored platform data past its retention date (docs/08)."""
    cfg = _cfg(None, None)
    typer.echo(f"purged {_store(cfg).purge_expired()} record(s)")


if __name__ == "__main__":
    app()
