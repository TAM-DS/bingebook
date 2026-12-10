import math

import pytest

from bingebook import lmsr


def test_prices_start_at_even_odds_and_sum_to_one():
    assert lmsr.price_yes(0, 0, 100) == pytest.approx(0.5)
    p = lmsr.price_yes(40, 10, 100)
    assert 0.5 < p < 1
    assert p + lmsr.price_yes(10, 40, 100) == pytest.approx(1.0)


def test_buying_costs_more_as_price_rises():
    first = lmsr.trade_cost(0, 0, 100, "YES", 20)
    second = lmsr.trade_cost(20, 0, 100, "YES", 20)
    assert 0 < first < second < 20


def test_shares_to_reach_hits_target_price():
    side, shares = lmsr.shares_to_reach(5, 30, 150, 0.8)
    assert side == "YES"
    assert lmsr.price_yes(5 + shares, 30, 150) == pytest.approx(0.8, abs=1e-9)


def test_market_maker_loss_is_bounded_by_subsidy():
    b = 120
    collected = lmsr.trade_cost(0, 0, b, "YES", 5000)
    worst_case_loss = 5000 - collected  # YES wins, every share pays 1
    assert worst_case_loss <= lmsr.max_market_maker_loss(b) + 1e-9
    assert lmsr.max_market_maker_loss(b) == pytest.approx(b * math.log(2))


def test_rejects_bad_inputs():
    with pytest.raises(ValueError):
        lmsr.cost(0, 0, 0)
    with pytest.raises(ValueError):
        lmsr.trade_cost(0, 0, 10, "MAYBE", 1)
