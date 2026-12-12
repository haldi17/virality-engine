"""Layered config: default -> profile -> channel -> run. Deep merge, validate, hash."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ve.core.config_model import Config

ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = ROOT / "config"


class ConfigError(ValueError):
    pass


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """Return base with `over` merged in. Dicts merge; everything else replaces."""
    out = copy.deepcopy(base)
    for key, val in over.items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    return data


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def config_hash(cfg: Config) -> str:
    return hashlib.sha256(canonical_json(cfg.model_dump(mode="json")).encode("utf-8")).hexdigest()


def resolve(
    profile: str | None = None,
    channel: dict[str, Any] | None = None,
    run: dict[str, Any] | None = None,
    config_dir: Path = CONFIG_DIR,
) -> Config:
    """Resolve the layered config. Raises ConfigError with a readable message."""
    data = _load_yaml(config_dir / "default.yaml")
    if profile:
        path = config_dir / "profiles" / f"{profile}.yaml"
        if not path.exists():
            raise ConfigError(f"profile not found: {path}")
        data = deep_merge(data, _load_yaml(path))
    for layer in (channel, run):
        if layer:
            data = deep_merge(data, layer)
    try:
        return Config.model_validate(data)
    except ValidationError as exc:
        lines = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"])
            lines.append(f"  {loc}: {err['msg']}")
        raise ConfigError("invalid config:\n" + "\n".join(lines)) from None


def parse_override(pairs: list[str]) -> dict[str, Any]:
    """Turn ["ranking.judges=5", "ai.backend=desk"] into a nested dict (values parsed as YAML)."""
    out: dict[str, Any] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ConfigError(f"override must be key=value: {pair}")
        key, raw = pair.split("=", 1)
        node = out
        parts = key.strip().split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = yaml.safe_load(raw)
    return out


def diff(a: Config, b: Config) -> dict[str, tuple[Any, Any]]:
    """Flat leaf-level diff between two configs."""
    def flat(d: Any, prefix: str = "") -> dict[str, Any]:
        if isinstance(d, dict):
            res: dict[str, Any] = {}
            for k, v in d.items():
                res.update(flat(v, f"{prefix}{k}."))
            return res
        return {prefix[:-1]: d}

    fa, fb = flat(a.model_dump(mode="json")), flat(b.model_dump(mode="json"))
    return {k: (fa.get(k), fb.get(k)) for k in sorted(set(fa) | set(fb)) if fa.get(k) != fb.get(k)}
