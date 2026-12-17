"""Measure the forecasters: accuracy, calibration, alert quality, reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean, median

from .rules import REVIEW_MINUTES, SUSTAIN_MINUTES
from .sim import PERSONAS, EventResult


def brier(p: float, outcome: bool) -> float:
    return (p - (1.0 if outcome else 0.0)) ** 2


def calibration(pairs: list[tuple[float, bool]], bins: int = 10) -> list[dict]:
    rows = []
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        bucket = [(p, o) for p, o in pairs if lo <= p < hi or (i == bins - 1 and p == 1.0)]
        if bucket:
            rows.append({"bin_low": lo, "bin_high": hi, "n": len(bucket),
                         "mean_forecast": mean(p for p, _ in bucket),
                         "observed_rate": mean(1.0 if o else 0.0 for _, o in bucket)})
    return rows


@dataclass
class Scorecard:
    events: int
    yes_rate: float
    market_brier: float
    trader_brier: dict[str, float]
    calibration: list[dict]
    alerts: int
    alert_precision: float | None
    alert_recall: float | None
    median_lead_minutes: float | None
    reconciled: int
    ledgers_verified: int
    trades: int
    rejected: int


def score(results: list[EventResult]) -> Scorecard:
    n = len(results)
    market_pairs = [(r.close_price, r.outcome) for r in results]
    trader_brier = {p.name: mean(brier(r.beliefs_at_close[p.name], r.outcome) for r in results) for p in PERSONAS}
    alerted = [r for r in results if r.alert_minute is not None]
    yes = [r for r in results if r.outcome]
    leads = [r.crossing_minute - r.alert_minute for r in alerted
             if r.outcome and r.crossing_minute is not None and r.crossing_minute >= r.alert_minute]
    return Scorecard(
        events=n,
        yes_rate=len(yes) / n,
        market_brier=mean(brier(p, o) for p, o in market_pairs),
        trader_brier=trader_brier,
        calibration=calibration(market_pairs),
        alerts=len(alerted),
        alert_precision=(sum(r.outcome for r in alerted) / len(alerted)) if alerted else None,
        alert_recall=(sum(r.alert_minute is not None for r in yes) / len(yes)) if yes else None,
        median_lead_minutes=median(leads) if leads else None,
        reconciled=sum(bool(r.settlement["reconciled"]) for r in results),
        ledgers_verified=sum(r.ledger.verify()[0] for r in results),
        trades=sum(r.trades for r in results),
        rejected=sum(r.rejected for r in results),
    )


def first_alert(prices: list[float], threshold: float, sustain: int = SUSTAIN_MINUTES) -> int | None:
    streak = 0
    for minute, p in enumerate(prices):
        streak = streak + 1 if p >= threshold else 0
        if streak >= sustain:
            return minute
    return None


def threshold_sweep(results: list[EventResult], thresholds=(0.6, 0.7, 0.8, 0.9),
                    sustain: int = SUSTAIN_MINUTES, review_minutes: int = REVIEW_MINUTES) -> list[dict]:
    """Replay every price path under different alert thresholds.

    This is how you choose the rule: trade false alarms against missed sellouts
    and warning time, on measured outcomes rather than intuition.
    """
    if not isinstance(review_minutes, int) or review_minutes < 0:
        raise ValueError("review_minutes must be a nonnegative integer")
    if sustain < 1:
        raise ValueError("sustain must be positive")
    rows = []
    yes = [r for r in results if r.outcome]
    for th in thresholds:
        fired = [(r, first_alert(r.prices, th, sustain)) for r in results]
        alerted = [(r, m) for r, m in fired if m is not None]
        true_alerts = [(r, m) for r, m in alerted if r.outcome]
        signed = [r.crossing_minute - m for r, m in true_alerts if r.crossing_minute is not None]
        # Preserve the published nonnegative median. Count all late or same-minute
        # alerts separately so a correct forecast cannot imply timely action.
        leads = [lead for lead in signed if lead >= 0]
        timely = sum(lead > review_minutes for lead in signed)
        rows.append({
            "threshold": th,
            "positive_events": len(yes),
            "review_minutes": review_minutes,
            "timely": timely,
            "timely_by_delay": {
                delay: sum(lead > delay for lead in signed)
                for delay in sorted({0, REVIEW_MINUTES, 5, 10, review_minutes})
            },
            "timely_recall": timely / len(yes) if yes else None,
            "at_or_after": sum(lead <= 0 for lead in signed),
            "alerts": len(alerted),
            "false_alarms": len(alerted) - len(true_alerts),
            "precision": len(true_alerts) / len(alerted) if alerted else None,
            "recall": len(true_alerts) / len(yes) if yes else None,
            "median_lead_minutes": median(leads) if leads else None,
        })
    return rows
