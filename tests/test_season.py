from bingebook.scoring import brier, calibration, score, threshold_sweep
from bingebook.sim import simulate_event, simulate_season


def test_brier_known_values():
    assert brier(1.0, True) == 0
    assert brier(0.5, False) == 0.25


def test_simulation_is_deterministic():
    a, b = simulate_event("e", 7), simulate_event("e", 7)
    assert a.prices == b.prices and a.outcome == b.outcome and a.ledger.head == b.ledger.head


def test_season_reconciles_and_market_beats_average_participant():
    results = simulate_season(60, seed=3)
    card = score(results)
    assert card.reconciled == card.events == card.ledgers_verified == 60
    avg = sum(card.trader_brier.values()) / len(card.trader_brier)
    assert card.market_brier < avg
    assert sum(row["n"] for row in calibration([(r.close_price, r.outcome) for r in results])) == 60


def test_threshold_sweep_trades_recall_for_precision():
    rows = threshold_sweep(simulate_season(80, seed=11))
    alerts = [r["alerts"] for r in rows]
    assert alerts == sorted(alerts, reverse=True)  # higher bar, fewer alerts
