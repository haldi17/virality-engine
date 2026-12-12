"""Secrets come from the environment or the project's git-ignored .env file. Never logged,
never stored in records, never shown on the web page."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def get(name: str, env_file: Path | None = None) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    path = env_file or ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key.strip() == name:
                return val.strip().strip('"').strip("'") or None
    return None
