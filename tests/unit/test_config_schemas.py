from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from ve.core.config import ConfigError, config_hash, deep_merge, diff, parse_override, resolve
from ve.core.config_model import config_json_schema
from ve.core.schemas import KINDS, SCHEMA_DIR, errors, validate

ROOT = Path(__file__).resolve().parents[2]


def test_default_resolves_and_hash_is_stable(cfg):
    assert config_hash(cfg) == config_hash(resolve())
    assert len(config_hash(cfg)) == 64


def test_one_leaf_changes_hash(cfg):
    other = resolve(run={"ranking": {"judges": 5}})
    assert config_hash(other) != config_hash(cfg)
    assert diff(cfg, other) == {"ranking.judges": (3, 5)}


def test_unknown_key_fails_loudly():
    with pytest.raises(ConfigError, match="ranking.judgez"):
        resolve(run={"ranking": {"judgez": 5}})


def test_bad_value_fails():
    with pytest.raises(ConfigError, match="outlier_multiple"):
        resolve(run={"baseline": {"outlier_multiple": 0.5}})


def test_mix_must_sum_to_one():
    with pytest.raises(ConfigError, match="sum to 1.0"):
        resolve(run={"ideas": {"mix_by_channel_age": {"new": {"internal": 0.5, "external": 0.6, "experiment": 0}}}})


def test_layers_merge_deep():
    assert deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"c": 3}}) == {"a": {"b": 1, "c": 3}}
    assert parse_override(["ai.backend=claude_cli", "ranking.judges=4"]) == {
        "ai": {"backend": "claude_cli"}, "ranking": {"judges": 4}}


def test_missing_profile():
    with pytest.raises(ConfigError, match="profile not found"):
        resolve(profile="nope")


def test_default_backend_is_queue_and_pooling_off(cfg):
    assert cfg.ai.backend == "queue"
    assert cfg.learn.pool_across_tenants is False  # stays off until legal review (D1)


def test_config_schema_file_matches_model():
    on_disk = json.loads((SCHEMA_DIR / "config.schema.json").read_text(encoding="utf-8"))
    assert on_disk == json.loads(json.dumps(config_json_schema())), \
        "run `ve config schema --write` after changing config_model.py"


def test_every_schema_file_is_valid():
    for path in SCHEMA_DIR.glob("*.schema.json"):
        Draft202012Validator.check_schema(json.loads(path.read_text(encoding="utf-8")))


def test_every_kind_resolves():
    for kind in KINDS:
        errors(kind, {})  # must not raise on $ref resolution


META = {"tenant_id": "acc_test", "run_id": "run_1", "config_hash": "a" * 64,
        "created_at": "2026-12-12T00:00:00Z", "schema_version": 1}


def test_idea_record_validates():
    idea = {"meta": META, "idea_id": "i1", "logline": "One line.", "generator": "adapt",
            "label": "proven", "status": "generated", "source_outlier_ids": ["v1"],
            "estimate": {"p": 0.2, "low": 0.1, "high": 0.3, "basis": ["base_rate"]}}
    validate("idea", idea)
    bad = dict(idea, generator="magic")
    assert errors("idea", bad)


def test_bad_tenant_rejected():
    rec = {"meta": dict(META, tenant_id="tenant1"), "kind": "pick", "subject_id": "i1",
           "value": True, "by": "owner"}
    assert any("tenant_id" in e for e in errors("label", rec))
