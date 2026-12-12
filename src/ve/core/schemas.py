"""Validate records against the JSON Schemas in schemas/ (the source of truth)."""

from __future__ import annotations

import json
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

SCHEMA_DIR = Path(__file__).resolve().parents[3] / "schemas"

# kind -> (file, $defs name or None for the whole file)
KINDS: dict[str, tuple[str, str | None]] = {
    "brief": ("brief.schema.json", None),
    "outlier": ("outlier.schema.json", None),
    "idea": ("idea.schema.json", None),
    "package_variant": ("make.schema.json", "PackageVariant"),
    "test_result": ("make.schema.json", "TestResult"),
    "script_version": ("make.schema.json", "ScriptVersion"),
    "cut_review": ("make.schema.json", "CutReview"),
    "baseline": ("learn.schema.json", "Baseline"),
    "publish_event": ("learn.schema.json", "PublishEvent"),
    "flight_snapshot": ("learn.schema.json", "FlightSnapshot"),
    "postmortem": ("learn.schema.json", "Postmortem"),
    "label": ("learn.schema.json", "Label"),
    "run_record": ("learn.schema.json", "RunRecord"),
    "benchmark_item": ("learn.schema.json", "BenchmarkItem"),
    "ai_request": ("ai.schema.json", "AIRequest"),
    "ai_response": ("ai.schema.json", "AIResponse"),
    "answer": ("ai.schema.json", "Answer"),
}


class SchemaError(ValueError):
    pass


@lru_cache(maxsize=1)
def _registry() -> Registry:
    resources = []
    for path in SCHEMA_DIR.glob("*.schema.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        res = Resource.from_contents(doc)
        # Reachable both by $id ("ve/x.schema.json") and by the bare file name used in $ref.
        resources.append((doc["$id"], res))
        resources.append((path.name, res))
    return Registry().with_resources(resources)


@cache
def validator(kind: str) -> Draft202012Validator:
    if kind not in KINDS:
        raise SchemaError(f"unknown record kind: {kind}")
    file, name = KINDS[kind]
    ref = f"ve/{file}" + (f"#/$defs/{name}" if name else "")
    return Draft202012Validator({"$ref": ref}, registry=_registry())


def errors(kind: str, obj: Any) -> list[str]:
    return [
        f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
        for e in validator(kind).iter_errors(obj)
    ]


def validate(kind: str, obj: Any) -> None:
    errs = errors(kind, obj)
    if errs:
        raise SchemaError(f"{kind} invalid:\n  " + "\n  ".join(errs[:20]))


def schema_errors(schema: dict[str, Any], obj: Any) -> list[str]:
    """Validate against an ad-hoc schema (e.g. an AIRequest's output_schema)."""
    return [
        f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
        for e in Draft202012Validator(schema).iter_errors(obj)
    ]
