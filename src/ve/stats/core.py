"""Statistics the engine relies on. Pure functions; no I/O, no AI.

- baseline: median and floor per platform-format, outlier multiple
- beta: hierarchical Beta base rates for DNA families (shrink toward the parent rate)
- bradley_terry: ratings from pairwise judgments
- thompson_slate: pick a slate by Thompson sampling under an experiment quota and a
  one-per-family diversity floor
- bootstrap_ci: percentile CI for any metric over items
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

# ---- baseline ---------------------------------------------------------------------------

def median(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("median of no values")
    return float(np.median(np.asarray(values, dtype=float)))


def floor(values: Sequence[float], pct: int = 10) -> float:
    """Paddy's 'floor': a low percentile of normal results (default p10)."""
    if not values:
        raise ValueError("floor of no values")
    return float(np.percentile(np.asarray(values, dtype=float), pct))


def parse_floor_metric(name: str) -> int:
    """'p10_views' -> 10"""
    return int(name.split("_")[0][1:])


def outlier_multiple(views: float, baseline_median: float) -> float:
    if baseline_median <= 0:
        raise ValueError("baseline median must be > 0")
    return views / baseline_median


def is_hit(views: float, baseline_median: float, multiple: float) -> bool:
    return outlier_multiple(views, baseline_median) >= multiple


# ---- hierarchical Beta ------------------------------------------------------------------

@dataclass(frozen=True)
class BetaPosterior:
    alpha: float
    beta: float

    @property
    def mean(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    def interval(self, mass: float = 0.8, draws: int = 20000, seed: int = 0) -> tuple[float, float]:
        rng = np.random.default_rng(seed)
        x = rng.beta(self.alpha, self.beta, size=draws)
        lo = (1 - mass) / 2
        return float(np.quantile(x, lo)), float(np.quantile(x, 1 - lo))


def family_posterior(hits: int, trials: int, parent_rate: float, prior_strength: float) -> BetaPosterior:
    """Beta(parent_rate*k + hits, (1-parent_rate)*k + misses). With no data it returns the
    parent rate; with lots of data it follows the family's own record."""
    if not 0 < parent_rate < 1:
        raise ValueError("parent_rate must be in (0, 1)")
    if hits < 0 or trials < hits:
        raise ValueError("need 0 <= hits <= trials")
    a0 = parent_rate * prior_strength
    b0 = (1 - parent_rate) * prior_strength
    return BetaPosterior(a0 + hits, b0 + (trials - hits))


def pooled_rate(hits: int, trials: int, fallback: float = 0.1) -> float:
    """Parent rate for a niche/platform from pooled counts (Laplace-smoothed)."""
    if trials <= 0:
        return fallback
    return (hits + 1) / (trials + 2)


# ---- Bradley-Terry ----------------------------------------------------------------------

def bradley_terry(n_items: int, wins: Sequence[tuple[int, int]], iters: int = 500,
                  tol: float = 1e-9, prior_games: float = 0.5) -> np.ndarray:
    """Ratings (log-strengths, mean 0) from (winner, loser) pairs. Uses the MM algorithm
    with a small symmetric prior (each item gets `prior_games` virtual win and loss against
    an average opponent) so unbeaten or winless items stay finite."""
    if n_items < 1:
        raise ValueError("need at least one item")
    w = np.zeros((n_items, n_items))
    for a, b in wins:
        if a == b:
            raise ValueError("an item cannot beat itself")
        w[a, b] += 1
    p = np.ones(n_items)
    total_wins = w.sum(axis=1) + prior_games
    games = w + w.T
    for _ in range(iters):
        denom = np.array([
            sum(games[i, j] / (p[i] + p[j]) for j in range(n_items) if j != i)
            + 2 * prior_games / (p[i] + 1.0)
            for i in range(n_items)
        ])
        new = total_wins / denom
        new /= np.exp(np.mean(np.log(new)))
        if np.max(np.abs(new - p)) < tol:
            p = new
            break
        p = new
    logp = np.log(p)
    return logp - logp.mean()


# ---- Thompson slate ---------------------------------------------------------------------

@dataclass(frozen=True)
class Candidate:
    id: str
    alpha: float
    beta: float
    family: str
    experiment: bool = False
    feasible: bool = True


def thompson_slate(cands: Sequence[Candidate], k: int, experiment_quota: float,
                   one_per_family: bool = True, seed: int = 0) -> list[str]:
    """Draw one sample per candidate from its Beta, then fill k slots greedily by sample,
    respecting: feasibility, at most one per family (while other families remain), and a
    number of experiment slots = round(k * quota) when enough experiments exist."""
    rng = np.random.default_rng(seed)
    pool = [c for c in cands if c.feasible]
    draws = {c.id: float(rng.beta(c.alpha, c.beta)) for c in pool}
    order = sorted(pool, key=lambda c: draws[c.id], reverse=True)
    n_exp = min(round(k * experiment_quota), sum(c.experiment for c in pool))
    picked: list[Candidate] = []

    def take(filter_fn: Callable[[Candidate], bool], limit: int) -> None:
        for c in order:
            if len(picked) >= k or limit <= 0:
                return
            if c in picked or not filter_fn(c):
                continue
            if one_per_family and any(p.family == c.family for p in picked):
                continue
            picked.append(c)
            limit -= 1

    take(lambda c: c.experiment, n_exp)
    take(lambda c: not c.experiment, k - len(picked))
    if len(picked) < k:  # not enough families: relax the diversity floor
        for c in order:
            if len(picked) >= k:
                break
            if c not in picked and (c.experiment is False or sum(p.experiment for p in picked) < n_exp):
                picked.append(c)
    return [c.id for c in picked]


# ---- bootstrap --------------------------------------------------------------------------

def bootstrap_ci(values: Sequence[float], stat: Callable[[np.ndarray], float] = np.mean,
                 samples: int = 2000, mass: float = 0.95, seed: int = 0) -> tuple[float, float, float]:
    """(estimate, low, high) by percentile bootstrap over items."""
    x = np.asarray(values, dtype=float)
    if x.size == 0:
        raise ValueError("no values")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, x.size, size=(samples, x.size))
    boots = np.array([stat(x[row]) for row in idx])
    lo = (1 - mass) / 2
    return float(stat(x)), float(np.quantile(boots, lo)), float(np.quantile(boots, 1 - lo))
