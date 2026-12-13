"""Versioned prompt files: prompts/<stage>/<name>@<version>.md

File format:
    ---
    role: judge
    output_schema: schemas/prompt_outputs/pairwise.json   (path from repo root) or inline JSON
    changelog: one line
    ---
    # system
    ...stable instructions (cached prefix)...
    # user
    ...template with {{var}} slots (data goes here)...
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
PROMPT_DIR = ROOT / "prompts"
_SLOT = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_ID = re.compile(r"^([a-z0-9_]+)/([a-z0-9_]+)@(\d+)$")


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    id: str
    role: str
    system: str
    user_template: str
    output_schema: dict[str, Any]
    changelog: str

    def render_user(self, **values: Any) -> str:
        missing = [m for m in _SLOT.findall(self.user_template) if m not in values]
        if missing:
            raise PromptError(f"{self.id}: missing values {missing}")

        def sub(m: re.Match[str]) -> str:
            v = values[m.group(1)]
            return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2)

        return _SLOT.sub(sub, self.user_template)


def load(prompt_id: str, prompt_dir: Path = PROMPT_DIR) -> Prompt:
    m = _ID.match(prompt_id)
    if not m:
        raise PromptError(f"bad prompt id {prompt_id!r}; expected stage/name@version")
    stage, name, version = m.groups()
    path = prompt_dir / stage / f"{name}@{version}.md"
    if not path.exists():
        raise PromptError(f"prompt file not found: {path}")
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise PromptError(f"{path}: missing front matter")
    _, front, body = text.split("---", 2)
    meta = yaml.safe_load(front) or {}
    parts = re.split(r"^# (system|user)\s*$", body, flags=re.MULTILINE)
    sections = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    if "system" not in sections or "user" not in sections:
        raise PromptError(f"{path}: needs '# system' and '# user' sections")
    if _SLOT.search(sections["system"]):
        raise PromptError(f"{path}: {{{{var}}}} slots only work in '# user'; system text is sent as-is")
    schema = meta.get("output_schema")
    if isinstance(schema, str):
        schema = json.loads((ROOT / schema).read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise PromptError(f"{path}: output_schema must be a path or an object")
    return Prompt(
        id=prompt_id,
        role=str(meta.get("role", "")),
        system=sections["system"],
        user_template=sections["user"],
        output_schema=schema,
        changelog=str(meta.get("changelog", "")),
    )
