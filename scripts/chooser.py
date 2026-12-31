"""European simple chooser. All yields are continuous, times in years, units per share."""
from dataclasses import dataclass
from math import erfc, exp, isfinite, log, sqrt


@dataclass(frozen=True)
class Contract:
    """All inputs refer to one valuation instant.

    spot and strike are USD/share. rate and dividend are annual continuous
    decimals, sigma is annual volatility. choice and maturity are time from
    valuation, not calendar years or time remaining after the decision.
    """
    spot: float
    strike: float
    rate: float
    dividend: float
    sigma: float
    choice: float
    maturity: float

    def __post_init__(self):
        if not all(isfinite(x) for x in vars(self).values()):
            raise ValueError("All inputs must be finite")
        if min(self.spot, self.strike) <= 0 or self.sigma < 0:
            raise ValueError("Require positive spot and strike, non-negative sigma")
        if not 0 <= self.choice <= self.maturity or self.maturity == 0:
            raise ValueError("Require 0 <= choice <= maturity and maturity > 0")

    @property
    def remaining(self):
        return self.maturity - self.choice

    @property
    def boundary(self):
        # Put-call parity at the decision date, not at inception.
        return self.strike * exp((self.dividend - self.rate) * self.remaining)


def normal_cdf(z):
    return 0.5 * erfc(-z / sqrt(2.0))


def european(spot, strike, years, rate, dividend, sigma):
    """Call and put on the same underlying. Handles expiry and deterministic prices."""
    if not all(isfinite(x) for x in (spot, strike, years, rate, dividend, sigma)):
        raise ValueError("Nonfinite BSM input")
    if min(spot, strike) <= 0 or min(years, sigma) < 0:
        raise ValueError("Invalid price, strike, time or volatility")
    asset = spot * exp(-dividend * years)
    cash = strike * exp(-rate * years)
    width = sigma * sqrt(years)
    if not width:
        return max(asset - cash, 0.0), max(cash - asset, 0.0)
    # d1 and d2 use the forward price via the carry (rate - dividend).
    d1 = (log(spot / strike) + (rate - dividend) * years) / width + width / 2
    d2 = d1 - width
    call = asset * normal_cdf(d1) - cash * normal_cdf(d2)
    put = cash * normal_cdf(-d2) - asset * normal_cdf(-d1)
    return call, put


def quote(c):
    """Replicate max(C_t,P_t) with a long call and a scaled short-dated put."""
    call, put = european(c.spot, c.strike, c.maturity, c.rate, c.dividend, c.sigma)
    # A parity switch is priced as a vanilla at the decision time, strike B.
    early_call, early_put = european(c.spot, c.boundary, c.choice, c.rate, c.dividend, c.sigma)
    scale = exp(-c.dividend * c.remaining)
    # By parity the equivalent put + scaled call representation avoids subtracting
    # two nearly equal large prices when the choice is almost predetermined.
    flexibility = scale * (early_put if call >= put else early_call)
    value = max(call, put) + flexibility
    return dict(call=call, put=put, boundary=c.boundary, scaled_put=scale * early_put,
                chooser=value, flexibility=flexibility)


def direction(c, choice_spot, rule="optimal"):
    """Use only information at choice time. Resolve exact ties in favor of CALL."""
    if not isfinite(choice_spot) or choice_spot <= 0:
        raise ValueError("Invalid choice spot")
    if rule not in ("paper", "optimal"):
        raise ValueError("Rule must be paper or optimal")
    level = c.strike if rule == "paper" else c.boundary
    return "CALL" if choice_spot >= level else "PUT"


def payoff(c, side, terminal_spot):
    """Undiscounted payoff given a direction already locked at the choice date."""
    if side not in ("CALL", "PUT") or not isfinite(terminal_spot) or terminal_spot <= 0:
        raise ValueError("Invalid side or terminal spot")
    sign = 1 if side == "CALL" else -1
    return max(sign * (terminal_spot - c.strike), 0.0)
