"""Logarithmic Market Scoring Rule (LMSR) for a binary YES/NO market.

The market maker quotes prices from a cost function:

    C(q_yes, q_no) = b * ln(exp(q_yes / b) + exp(q_no / b))

Buying `x` shares of an outcome costs C(q + x) - C(q). Each winning share
settles at 1 point. The market maker's worst-case loss is b * ln(2), which
is the subsidy that pays traders for information.
"""

from __future__ import annotations

import math


def _logsumexp(a: float, b: float) -> float:
    m = max(a, b)
    return m + math.log(math.exp(a - m) + math.exp(b - m))


def cost(q_yes: float, q_no: float, b: float) -> float:
    """LMSR cost function C(q)."""
    if b <= 0:
        raise ValueError("liquidity parameter b must be positive")
    return b * _logsumexp(q_yes / b, q_no / b)


def price_yes(q_yes: float, q_no: float, b: float) -> float:
    """Instantaneous price (implied probability) of YES."""
    gap = (q_no - q_yes) / b
    if gap > 0:
        exp_neg = math.exp(-gap)
        return exp_neg / (1.0 + exp_neg)
    return 1.0 / (1.0 + math.exp(gap))


def trade_cost(q_yes: float, q_no: float, b: float, side: str, shares: float) -> float:
    """Points a trader pays to buy `shares` of `side` ("YES" or "NO")."""
    if shares < 0:
        raise ValueError("shares must be non-negative")
    if side == "YES":
        return cost(q_yes + shares, q_no, b) - cost(q_yes, q_no, b)
    if side == "NO":
        return cost(q_yes, q_no + shares, b) - cost(q_yes, q_no, b)
    raise ValueError(f"unknown side {side!r}")


def shares_to_reach(q_yes: float, q_no: float, b: float, target_p_yes: float) -> tuple[str, float]:
    """Side and share count that moves the YES price to `target_p_yes`.

    From p = 1 / (1 + exp((q_no - q_yes) / b)):  q_yes - q_no = b * logit(p).
    """
    target = min(max(target_p_yes, 1e-6), 1 - 1e-6)
    desired_gap = b * math.log(target / (1 - target))
    current_gap = q_yes - q_no
    delta = desired_gap - current_gap
    if delta >= 0:
        return "YES", delta
    return "NO", -delta


def max_market_maker_loss(b: float) -> float:
    """Worst-case subsidy for a binary LMSR market."""
    return b * math.log(2)
