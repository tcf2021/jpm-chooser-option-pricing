"""Independent numerical checks for the two fixed-date exercise rules."""
from functools import lru_cache
from math import exp, log, pi, sqrt
import numpy as np


@lru_cache(maxsize=8)
def _nodes(order):
    return np.polynomial.legendre.leggauss(order)


def _normal_grid(lo, hi, order):
    """Gauss-Legendre points and normal weights on a finite, possibly batched interval."""
    x, w = _nodes(order)
    lo, hi = np.asarray(lo)[..., None], np.asarray(hi)[..., None]
    z = (hi + lo + (hi - lo) * x) / 2
    return z, w * (hi - lo) / 2 * np.exp(-0.5 * z ** 2) / sqrt(2 * pi)


def integrate(c, order=96):
    """Integrate two independent shocks. No analytic European or chooser price is used.

    Split the second integral at the strike and integrate both continuation payoffs
    separately. The outer integral splits at both possible decision boundaries.
    The finite domain is for the Week 3 parameter ranges (up to 136.7% vol).
    """
    if not 0 < c.choice < c.maturity or c.sigma <= 0:
        raise ValueError("Quadrature requires two positive intervals and positive sigma")
    a, b = c.choice, c.remaining
    drift = c.rate - c.dividend - c.sigma ** 2 / 2
    s1, s2 = c.sigma * sqrt(a), c.sigma * sqrt(b)
    cap = 12.0
    cuts = {-cap, cap}
    for level in (c.strike, c.boundary):
        z = (log(level / c.spot) - drift * a) / s1
        if -cap < z < cap:
            cuts.add(z)
    cuts = sorted(cuts)
    values = np.zeros(2)
    for lo, hi in zip(cuts, cuts[1:]):
        z1, w1 = _normal_grid(lo, hi, order)
        spot1 = c.spot * np.exp(drift * a + s1 * z1)
        mid = np.clip((np.log(c.strike / spot1) - drift * b) / s2, -cap, cap)
        cp = []
        for left, right, sign in [(mid, cap, 1), (-cap, mid, -1)]:
            z2, w2 = _normal_grid(left, right, order)
            terminal = spot1[:, None] * np.exp(drift * b + s2 * z2)
            cp.append(np.sum(w2 * np.maximum(sign * (terminal - c.strike), 0), axis=1))
        call, put = cp
        # Choose using conditional expectations before averaging over the first shock.
        optimal = np.maximum(call, put)
        paper = np.where(spot1 >= c.strike, call, put)
        values += [w1 @ optimal, w1 @ paper]
    optimal, paper = values * exp(-c.rate * c.maturity)
    return {"optimal": float(optimal), "paper": float(paper)}


def simulate(c, seed, pair_counts):
    """Two exact GBM transitions under Q; paired antithetic observations for SEs.

    Both rules see the same paths. This is a BSM replication check, not a market
    calibration. Only the first-period stock price determines the direction.
    """
    if not pair_counts or min(pair_counts) < 2 or sorted(set(pair_counts)) != pair_counts:
        raise ValueError("Use increasing pair counts >= 2")
    rng = np.random.default_rng(seed)
    a, b = c.choice, c.remaining
    drift = c.rate - c.dividend - c.sigma ** 2 / 2
    discount = exp(-c.rate * c.maturity)
    sums = np.zeros((2, max(pair_counts)))
    z1, z2 = rng.standard_normal((max(pair_counts), 2)).T
    different = np.zeros(len(z1), dtype=np.int8)
    for sign in (1, -1):
        at_choice = c.spot * np.exp(drift * a + sign * c.sigma * sqrt(a) * z1)
        optimal = at_choice >= c.boundary
        paper = at_choice >= c.strike
        different += optimal != paper
        terminal = at_choice * np.exp(drift * b + sign * c.sigma * sqrt(b) * z2)
        for j, call in enumerate((optimal, paper)):
            signed = np.where(call, terminal - c.strike, c.strike - terminal)
            sums[j] += 0.5 * discount * np.maximum(signed, 0)
    rows = []
    for count in pair_counts:
        diff = int(different[:count].sum())
        for name, series in zip(("optimal", "paper", "paired_gap"),
                                (sums[0], sums[1], sums[0] - sums[1])):
            sample = series[:count]
            estimate = float(sample.mean())
            se = float(sample.std(ddof=1)) / sqrt(count)
            rows.append(dict(paths=2 * count, pairs=count, rule=name, estimate=estimate,
                             se=se, low=estimate - 1.96 * se, high=estimate + 1.96 * se,
                             decisions_differ=diff))
    return rows
