"""European Heston reference and QE-M simulation. Times in years, USD/share.

The two legs of this simple chooser have the same strike and maturity.
At choice time, parity gives the sign of C-P even when variance is stochastic.
"""

from contextlib import contextmanager
from dataclasses import astuple, dataclass
from math import exp, isfinite, sqrt

import numpy as np
import QuantLib as ql
from scipy.optimize import least_squares
from scipy.special import ndtr

from scripts.chooser import european


@dataclass(frozen=True)
class Parameters:
    v0: float
    kappa: float
    theta: float
    xi: float
    rho: float

    def __post_init__(self):
        if (
            not all(map(isfinite, astuple(self)))
            or min(astuple(self)[:4]) <= 0
            or abs(self.rho) >= 1
        ):
            raise ValueError("Invalid Heston parameters")


def qdate(day):
    return ql.DateParser.parseISO(str(day)[:10])


@contextmanager
def clock(day):
    old = ql.Settings.instance().evaluationDate
    try:
        ql.Settings.instance().evaluationDate = day
        yield
    finally:
        ql.Settings.instance().evaluationDate = old


def curves(day, spot, r, q):
    def flat(x):
        return ql.YieldTermStructureHandle(ql.FlatForward(day, x, ql.Actual365Fixed()))

    return flat(r), flat(q), ql.QuoteHandle(ql.SimpleQuote(spot))


def model(market, p):
    return ql.HestonModel(ql.HestonProcess(*market, *astuple(p)))


def option(market_day, end, k, side, american=False):
    payoff = ql.PlainVanillaPayoff({"call": ql.Option.Call, "put": ql.Option.Put}[side], float(k))
    ex = ql.AmericanExercise(market_day, end) if american else ql.EuropeanExercise(end)
    return ql.VanillaOption(payoff, ex)


def analytic(m, s, k, years, r, q, side):
    if years == 0:
        return max((s - k) if side == "call" else (k - s), 0.0)
    engine = ql.AnalyticHestonEngine(m, 144)
    # Lewis inversion for log(S_T/F). Real-valued choice dates require no day rounding.
    from scipy.integrate import quad

    log_fk = np.log(s / k) + (r - q) * years

    def integrand(u):
        phi = engine.chF(complex(u, -0.5), years)
        return (np.exp(1j * u * log_fk) * phi).real / (u * u + 0.25)

    integral, error = quad(integrand, 0, np.inf, epsabs=1.0e-11, epsrel=1.0e-11, limit=300)
    if error > 1.0e-7:
        raise ArithmeticError("Unstable transform")
    prepaid, bond = s * exp(-q * years), k * exp(-r * years)
    return (prepaid if side == "call" else bond) - sqrt(prepaid * bond) * integral / np.pi


def evaluate(frame, mkt, p, day):
    engine = ql.AnalyticHestonEngine(model(mkt, p), 144)
    out = []
    for row in frame.itertuples():
        contract = option(day, qdate(row.expiration), row.strike, row.option_type)
        contract.setPricingEngine(engine)
        out.append(contract.NPV())
    return np.array(out)


def fit(train, day, s, r, q):
    """Fit the same dollar errors on the same contracts. Never pass holdout mids."""
    mk = curves(day, s, r, q)
    mid = train.mid.to_numpy()
    legs = [
        (row.strike, row.dte / 365, int(row.option_type == "put")) for row in train.itertuples()
    ]

    def bsm(a):
        return np.array([european(s, k, t, r, q, a[0])[i] for k, t, i in legs]) - mid

    def heston(a):
        return evaluate(train, mk, Parameters(*a), day) - mid

    vol = least_squares(bsm, [0.23], bounds=([0.03], [1.5]))
    if not vol.success:
        raise RuntimeError(vol.message)
    attempts = []
    starts = [
        [0.04, 1.5, 0.06, 0.4, -0.55],
        [0.08, 4, 0.04, 0.8, -0.25],
        [0.03, 0.5, 0.09, 0.2, -0.8],
    ]
    for i, start in enumerate(starts, 1):
        x = least_squares(
            heston,
            start,
            bounds=([0.0025, 0.05, 0.0025, 0.01, -0.98], [0.5, 15.0, 0.5, 2.5, 0.95]),
            x_scale="jac",
            max_nfev=200,
        )
        attempts.append(
            dict(
                start=i,
                initial=" ".join(map(str, start)),
                success=x.success,
                evaluations=x.nfev,
                rmse=np.sqrt(np.mean(x.fun**2)),
                **vars(Parameters(*x.x)),
            )
        )
    best = min((a for a in attempts if a["success"]), key=lambda a: a["rmse"])
    return vol.x[0], Parameters(**{k: best[k] for k in Parameters.__annotations__}), attempts


def fd(frame, day, s, r, cash, dates, sigma, p, grid=100):
    """Out-of-fit sensitivity: American exercise + hypothesized discrete cash dates."""
    mk = curves(day, s, r, 0.0)
    constant = ql.BlackVolTermStructureHandle(
        ql.BlackConstantVol(day, ql.NullCalendar(), sigma, ql.Actual365Fixed())
    )
    proc = ql.BlackScholesMertonProcess(mk[2], mk[1], mk[0], constant)
    stochastic = model(mk, p)
    out = []
    for row in frame.itertuples():
        end = qdate(row.expiration)
        payments = ql.DividendSchedule(
            [ql.FixedDividend(cash, qdate(d)) for d in dates if day < qdate(d) < end]
        )
        opt = option(day, end, row.strike, row.option_type, True)
        opt.setPricingEngine(ql.FdBlackScholesVanillaEngine(proc, payments, grid, 2 * grid, 2))
        bs = opt.NPV()
        opt.setPricingEngine(
            ql.FdHestonVanillaEngine(stochastic, payments, grid, 2 * grid, grid // 2, 2)
        )
        out.append((bs, opt.NPV()))
    return np.array(out).T


def reference(c, m):
    """C(0,K,T) + exp(-q(T-t))*P(0,B,t), using the same stochastic variance law."""
    c0 = analytic(m, c.spot, c.strike, c.maturity, c.rate, c.dividend, "call")
    p0 = analytic(m, c.spot, c.boundary, c.choice, c.rate, c.dividend, "put")
    return c0 + exp(-c.dividend * c.remaining) * p0


def qe_paths(s, r, q, p, steps, paths, seed):
    """Andersen QE-M: match two CIR moments, then normalize the stock's conditional mean.

    Store only the quarterly decision dates and terminal level. No look-ahead.
    """
    if steps <= 0 or steps % 4 or paths < 2:
        raise ValueError("Use multiples of four steps/year and at least two paths")
    g = np.random.default_rng(seed)
    dt = 1.0 / steps
    v0, k, th, xi, rho = astuple(p)
    e = exp(-k * dt)
    a1 = 0.5 * dt * (k * rho / xi - 0.5) - rho / xi
    a2 = 0.5 * dt * (k * rho / xi - 0.5) + rho / xi
    a3 = 0.5 * (1 - rho * rho) * dt
    A = a2 + a3 / 2
    x = np.zeros(paths)
    v = np.full(paths, float(v0))
    points = [np.full(paths, s)]
    for j in range(1, steps + 1):
        mean = th + (v - th) * e
        var = xi * xi * (v * e * (1 - e) + th * (1 - e) ** 2 / 2) / k
        psi = var / mean**2
        z = g.standard_normal(paths)
        new = np.empty_like(v)
        logmgf = np.empty_like(v)
        low = psi <= 1.5
        if low.any():
            y = 2 / psi[low]
            b2 = y - 1 + np.sqrt(y * (y - 1))
            a = mean[low] / (1 + b2)
            den = 1 - 2 * A * a
            if np.any(den <= 0):
                raise ArithmeticError("QE moment does not exist, refine steps")
            new[low] = a * (np.sqrt(b2) + z[low]) ** 2
            logmgf[low] = A * a * b2 / den - 0.5 * np.log(den)
        if not low.all():
            hi = ~low
            mass = (psi[hi] - 1) / (psi[hi] + 1)
            beta = (1 - mass) / mean[hi]
            if np.any(beta <= A):
                raise ArithmeticError("QE exponential moment does not exist")
            tail = np.maximum(ndtr(-z[hi]), np.finfo(float).tiny)
            new[hi] = np.maximum(np.log((1 - mass) / tail), 0.0) / beta
            logmgf[hi] = np.log(mass + (1 - mass) * beta / (beta - A))
        correction = -(a1 + a3 / 2) * v - logmgf
        x += (
            (r - q) * dt
            + correction
            + a1 * v
            + a2 * new
            + np.sqrt(a3 * (v + new)) * g.standard_normal(paths)
        )
        v = new
        if j % (steps // 4) == 0:
            points.append(s * np.exp(x))
    return np.array(points)


def payoff_samples(levels, c):
    if c.maturity != 1 or 4 * c.choice not in range(5):
        raise ValueError("Quarterly decision, one year maturity required")
    selected = levels[round(4 * c.choice)] >= c.boundary
    payoff = np.where(selected, 1.0, -1.0) * (levels[-1] - c.strike)
    return exp(-c.rate) * np.maximum(payoff, 0), selected.mean()
