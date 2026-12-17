"""Synthetic live-event simulator.

All data is synthetic. A live event's concurrent viewership ramps toward an
unknown peak. Four internal participants (three human roles and one forecast
agent) watch the same signal with different biases and noise, and trade on:

    "Will peak concurrent viewers reach 25 million?"

Trading closes before the peak, so the price is a genuine forecast.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import lmsr
from .ledger import Ledger
from .market import Market, TradeRejected
from .rules import REVIEW_MINUTES, SurgeRule
from .stream import InMemoryBus

THRESHOLD = 25_000_000
MINUTES = 180
CLOSE_MINUTE = 90
RAMP_CENTER = 75.0
RAMP_WIDTH = 9.0
PRIOR_LOG_PEAK = math.log(24_000_000)  # historical median peak for this kind of event
PRIOR_SD = 0.16


@dataclass(frozen=True)
class Persona:
    name: str
    bias: float          # systematic over/under-estimate of the peak
    noise: float         # forecast noise early in the event
    aggressiveness: float
    cadence: int         # trades every N minutes
    offset: int
    insight_sd: float    # how well this role reads the audience's arrival timing (minutes)


PERSONAS = (
    Persona("ad_sales_planner", bias=0.04, noise=0.10, aggressiveness=0.6, cadence=5, offset=0, insight_sd=6.0),
    Persona("ad_ops_lead", bias=0.00, noise=0.12, aggressiveness=0.5, cadence=6, offset=2, insight_sd=5.0),
    Persona("content_marketing", bias=-0.03, noise=0.14, aggressiveness=0.5, cadence=7, offset=4, insight_sd=5.0),
    Persona("forecast_agent", bias=0.00, noise=0.05, aggressiveness=0.5, cadence=3, offset=1, insight_sd=4.0),
)


def ramp(minute: float, center: float = RAMP_CENTER) -> float:
    return 1.0 / (1.0 + math.exp(-(minute - center) / RAMP_WIDTH))


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


@dataclass
class EventResult:
    event_id: str
    true_peak: float
    outcome: bool
    viewers: list[float]
    prices: list[float]
    beliefs_at_close: dict[str, float]
    close_price: float
    alert_minute: int | None
    crossing_minute: int | None
    settlement: dict
    trades: int
    rejected: int
    ledger: Ledger = field(repr=False)


def rolling_audience(viewers: list[float]) -> list[float]:
    """Trailing five minutes, using the available observations during warm-up."""
    return [sum(viewers[max(0, t - 4):t + 1]) / min(t + 1, 5) for t in range(len(viewers))]


def simulate_event(event_id: str, seed: int, bus: InMemoryBus | None = None, b: float = 150.0) -> EventResult:
    rng = random.Random(seed)
    bus = bus or InMemoryBus()
    ledger = Ledger()
    true_peak = rng.lognormvariate(PRIOR_LOG_PEAK, PRIOR_SD)

    # After trading closes, the event can still surprise (a blowout, a delay, a viral moment).
    late_factor = math.exp(rng.gauss(0, 0.06))
    # Each event's audience arrives on its own schedule; forecasters only know the typical curve.
    center = RAMP_CENTER + rng.gauss(0, 6.0)
    viewers = [
        max(0.0, true_peak * ramp(t, center) * (late_factor if t > CLOSE_MINUTE else 1.0) * (1 + rng.gauss(0, 0.025)))
        for t in range(MINUTES)
    ]
    # Resolve on the 5-minute average, the way a measurement team would, not on one noisy minute.
    smoothed = rolling_audience(viewers)
    outcome = max(smoothed) >= THRESHOLD
    crossing = next((t for t, v in enumerate(smoothed) if v >= THRESHOLD), None)

    market = Market(event_id, f"Peak 5-minute average concurrent viewers >= {THRESHOLD:,}?", b, ledger)
    for p in PERSONAS:
        market.register(p.name, 1_000.0)
    rule = SurgeRule(event_id, ledger)
    ledger.append("open", {"market": event_id, "question": market.question, "b": b})

    prices: list[float] = []
    beliefs: dict[str, float] = {}
    trades = rejected = 0
    persona_rngs = {p.name: random.Random(seed * 1000 + i) for i, p in enumerate(PERSONAS)}
    # Dispersed information: each role has its own read on when the audience will arrive
    # (promo pushes, social buzz, regional schedules). The market's job is to pool it.
    read_center = {p.name: center + persona_rngs[p.name].gauss(0, p.insight_sd) for p in PERSONAS}

    for t in range(CLOSE_MINUTE + 1):
        obs = viewers[t]
        bus.publish("viewership", {"event": event_id, "minute": t, "concurrent": round(obs)})
        for p in PERSONAS:
            prng = persona_rngs[p.name]
            r = ramp(t, read_center[p.name])
            # Blend the historical prior with what the live curve implies; trust the curve
            # more as the audience arrives (w rises with the typical ramp).
            w = r
            implied = math.log(max(obs, 1.0) / max(r, 1e-3))
            log_est = w * implied + (1 - w) * PRIOR_LOG_PEAK + math.log(1 + p.bias)
            log_est += prng.gauss(0, p.noise * (1 - w) + 0.02)
            sigma = PRIOR_SD * (1 - w) + 0.13  # arrival timing and post-close surprises never go away
            belief = _phi((log_est - math.log(THRESHOLD)) / sigma)
            belief = min(max(belief, 0.02), 0.98)
            beliefs[p.name] = belief
            if t < 10 or (t - p.offset) % p.cadence:
                continue
            side, shares = lmsr.shares_to_reach(market.q_yes, market.q_no, b, belief)
            shares = min(shares * p.aggressiveness, 80.0)
            if shares < 1.0:
                continue
            while shares >= 1.0 and lmsr.trade_cost(market.q_yes, market.q_no, b, side, shares) > market.budgets[p.name] * 0.25:
                shares /= 2
            if shares < 1.0:
                continue
            try:
                cost = market.trade(p.name, side, shares, t)
                trades += 1
                bus.publish("trades", {"event": event_id, "minute": t, "trader": p.name, "side": side,
                                       "shares": round(shares, 3), "cost": round(cost, 3), "p_yes": round(market.p_yes, 4)})
            except TradeRejected:
                rejected += 1
        prices.append(market.p_yes)
        bus.publish("prices", {"event": event_id, "minute": t, "p_yes": round(market.p_yes, 4)})
        alert = rule.observe(t, market.p_yes)
        if alert:
            bus.publish("alerts", alert)
        if rule.fired_at is not None and t == rule.fired_at + REVIEW_MINUTES:
            rule.approve(t, reviewer="yield_lead (simulated)")

    close_price = market.p_yes
    market.close(CLOSE_MINUTE)
    # A late signal may still be pending when trading closes.
    if rule.fired_at is not None and rule.fired_at + REVIEW_MINUTES > CLOSE_MINUTE:
        rule.approve(rule.fired_at + REVIEW_MINUTES, reviewer="yield_lead (simulated)")
    settlement = market.settle(outcome)
    bus.publish("settlements", settlement)
    return EventResult(event_id, true_peak, outcome, viewers, prices, dict(beliefs), close_price,
                       rule.fired_at, crossing, settlement, trades, rejected, ledger)


def simulate_season(n_events: int, seed: int, bus: InMemoryBus | None = None) -> list[EventResult]:
    if n_events <= 0:
        raise ValueError("events must be positive")
    bus = bus or InMemoryBus()
    return [simulate_event(f"live-{i:03d}", seed * 10_000 + i, bus) for i in range(n_events)]
