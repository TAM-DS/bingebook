import pytest

from bingebook.ledger import Ledger
from bingebook.market import Market, TradeRejected


def make():
    m = Market("t", "q?", 100.0, Ledger())
    m.register("alice", 100.0)
    m.register("bob", 100.0)
    return m


def test_settlement_reconciles_and_pays_winners():
    m = make()
    m.trade("alice", "YES", 30, 1)
    m.trade("bob", "NO", 10, 2)
    m.close(3)
    rec = m.settle(True)
    assert rec["reconciled"] is True
    assert rec["paid_out"] == pytest.approx(30)
    assert m.ledger.verify()[0]


def test_budget_and_lifecycle_are_enforced():
    m = make()
    with pytest.raises(TradeRejected):
        m.trade("alice", "YES", 10_000, 1)  # far beyond a 100-point budget
    with pytest.raises(TradeRejected):
        m.trade("mallory", "YES", 1, 1)
    with pytest.raises(TradeRejected):
        m.settle(True)  # still open
    m.close(2)
    with pytest.raises(TradeRejected):
        m.trade("alice", "YES", 1, 3)
