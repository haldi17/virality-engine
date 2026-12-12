from __future__ import annotations

import numpy as np
import pytest

from ve.stats.core import (
    Candidate,
    bootstrap_ci,
    bradley_terry,
    family_posterior,
    floor,
    is_hit,
    median,
    parse_floor_metric,
    pooled_rate,
    thompson_slate,
)


def test_median_floor_hit():
    views = [100, 200, 300, 400, 10_000]
    assert median(views) == 300
    assert floor(views, 10) == pytest.approx(140)
    assert parse_floor_metric("p10_views") == 10
    assert is_hit(900, 300, 3.0) and not is_hit(899, 300, 3.0)


def test_family_posterior_shrinks_then_follows_data():
    empty = family_posterior(0, 0, parent_rate=0.1, prior_strength=10)
    assert empty.mean == pytest.approx(0.1)
    lots = family_posterior(400, 1000, parent_rate=0.1, prior_strength=10)
    assert lots.mean == pytest.approx(401 / 1010)
    lo, hi = lots.interval(0.8)
    assert lo < lots.mean < hi and hi - lo < 0.05
    with pytest.raises(ValueError):
        family_posterior(5, 3, 0.1, 10)


def test_pooled_rate():
    assert pooled_rate(0, 0, fallback=0.07) == 0.07
    assert pooled_rate(1, 8) == pytest.approx(0.2)


def test_bradley_terry_orders_a_clear_tournament():
    # 0 beats everyone, 1 beats 2 and 3, 2 beats 3, each twice.
    wins = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)] * 2
    r = bradley_terry(4, wins)
    assert list(np.argsort(-r)) == [0, 1, 2, 3]
    assert abs(r.mean()) < 1e-9
    assert np.all(np.isfinite(r))  # unbeaten item stays finite


def test_bradley_terry_symmetric_is_flat():
    r = bradley_terry(3, [(0, 1), (1, 0), (1, 2), (2, 1), (0, 2), (2, 0)])
    assert np.allclose(r, 0, atol=1e-6)


def test_thompson_slate_quota_and_diversity():
    cands = [Candidate(f"p{i}", 30 - i, 10, family=f"f{i % 4}") for i in range(12)]
    cands += [Candidate("x1", 2, 20, family="exp1", experiment=True),
              Candidate("x2", 2, 20, family="exp2", experiment=True),
              Candidate("bad", 99, 1, family="f9", feasible=False)]
    slate = thompson_slate(cands, k=5, experiment_quota=0.2, seed=1)
    assert len(slate) == 5 and "bad" not in slate
    assert sum(s.startswith("x") for s in slate) == 1
    fams = [next(c.family for c in cands if c.id == s) for s in slate]
    assert len(set(fams)) == 5


def test_thompson_relaxes_when_few_families():
    cands = [Candidate(f"p{i}", 5, 5, family="only") for i in range(6)]
    assert len(thompson_slate(cands, k=3, experiment_quota=0.0)) == 3


def test_bootstrap_ci_brackets_estimate():
    est, lo, hi = bootstrap_ci([1, 0, 1, 1, 0, 1, 1, 0, 1, 1] * 10, samples=1000)
    assert est == pytest.approx(0.7) and lo < est < hi
    assert hi - lo < 0.25
