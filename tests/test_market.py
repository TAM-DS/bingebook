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


@pytest.mark.parametrize("outcome", [True, False])
def test_duplicate_settlement_is_a_read_and_conflicting_outcome_is_rejected(outcome):
    m = make()
    m.trade("alice", "YES", 30, 1)
    m.trade("bob", "NO", 10, 2)
    m.close(3)
    receipt = m.settle(outcome)
    original = receipt.copy()
    balances, checkpoint = m.budgets.copy(), m.ledger.checkpoint
    receipt["paid_out"] = -1
    m.close(4)
    assert m.settle(outcome) == original
    with pytest.raises(TradeRejected, match="conflicting"):
        m.settle(not outcome)
    assert m.budgets == balances
    assert m.ledger.checkpoint == checkpoint
    assert [e.kind for e in m.ledger.entries].count("settle") == 1


def test_failed_reconciliation_has_no_side_effects():
    m = make()
    m.trade("alice", "YES", 30, 1)
    m.close(2)
    m.positions["alice"].yes += 1
    balances, checkpoint = m.budgets.copy(), m.ledger.checkpoint
    with pytest.raises(AssertionError, match="failed to reconcile"):
        m.settle(True)
    assert m.budgets == balances and m.outcome is None
    assert m.ledger.checkpoint == checkpoint
    m.positions["alice"].yes -= 1
    assert m.settle(True)["paid_out"] == 30


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1])
def test_invalid_points_or_shares_never_enter_the_book(value):
    m = make()
    with pytest.raises(TradeRejected):
        m.register("jo", value)
    with pytest.raises(TradeRejected):
        m.trade("alice", "YES", value, 1)
    with pytest.raises(TradeRejected):
        m.register("alice", 1000)
    assert m.budgets == {"alice": 100.0, "bob": 100.0}
    assert not m.ledger.entries


def test_damaged_ledger_cannot_be_settled():
    m = make()
    m.trade("alice", "YES", 10, 1)
    m.close(2)
    m.ledger.entries.pop()
    with pytest.raises(TradeRejected, match="verification"):
        m.settle(True)
    assert m.outcome is None
