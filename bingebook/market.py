"""A play-money binary market with budgets, positions and reconciled settlement.

No real money: every trader holds a fixed points budget. Settlement pays
1 point per winning share and must reconcile exactly before it is final.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import lmsr
from .ledger import Ledger


class TradeRejected(Exception):
    """A trade the market refused (closed, over budget, or invalid)."""


@dataclass
class Position:
    yes: float = 0.0
    no: float = 0.0
    spent: float = 0.0


@dataclass
class Market:
    market_id: str
    question: str
    b: float
    ledger: Ledger
    q_yes: float = 0.0
    q_no: float = 0.0
    is_open: bool = True
    outcome: bool | None = None
    budgets: dict[str, float] = field(default_factory=dict)
    positions: dict[str, Position] = field(default_factory=dict)

    @property
    def p_yes(self) -> float:
        return lmsr.price_yes(self.q_yes, self.q_no, self.b)

    def register(self, trader: str, budget: float) -> None:
        self.budgets[trader] = budget
        self.positions.setdefault(trader, Position())

    def trade(self, trader: str, side: str, shares: float, minute: int) -> float:
        if not self.is_open:
            raise TradeRejected("market is closed")
        if trader not in self.budgets:
            raise TradeRejected(f"unknown trader {trader!r}")
        if shares <= 0:
            raise TradeRejected("shares must be positive")
        price = lmsr.trade_cost(self.q_yes, self.q_no, self.b, side, shares)
        if price > self.budgets[trader] + 1e-9:
            raise TradeRejected("insufficient budget")
        self.budgets[trader] -= price
        pos = self.positions[trader]
        if side == "YES":
            self.q_yes += shares
            pos.yes += shares
        else:
            self.q_no += shares
            pos.no += shares
        pos.spent += price
        self.ledger.append(
            "trade",
            {
                "market": self.market_id,
                "minute": minute,
                "trader": trader,
                "side": side,
                "shares": round(shares, 6),
                "cost": round(price, 6),
                "p_yes_after": round(self.p_yes, 6),
            },
        )
        return price

    def close(self, minute: int) -> None:
        self.is_open = False
        self.ledger.append("close", {"market": self.market_id, "minute": minute, "p_yes": round(self.p_yes, 6)})

    def settle(self, outcome: bool) -> dict:
        """Pay winners and reconcile. Raises if the books don't balance."""
        if self.is_open:
            raise TradeRejected("close the market before settling")
        self.outcome = outcome
        payouts = {t: (p.yes if outcome else p.no) for t, p in self.positions.items()}
        total_paid_out = sum(payouts.values())
        winning_shares = self.q_yes if outcome else self.q_no
        total_collected = sum(p.spent for p in self.positions.values())
        mm_pnl = total_collected - total_paid_out
        # Reconciliation: every winning share is paid exactly once, and the
        # market maker never loses more than its LMSR subsidy.
        reconciled = abs(total_paid_out - winning_shares) < 1e-6 and mm_pnl >= -lmsr.max_market_maker_loss(self.b) - 1e-6
        for t, amount in payouts.items():
            self.budgets[t] += amount
        record = {
            "market": self.market_id,
            "outcome": "YES" if outcome else "NO",
            "winning_shares": round(winning_shares, 6),
            "paid_out": round(total_paid_out, 6),
            "collected": round(total_collected, 6),
            "market_maker_pnl": round(mm_pnl, 6),
            "subsidy_cap": round(lmsr.max_market_maker_loss(self.b), 6),
            "reconciled": reconciled,
        }
        self.ledger.append("settle", record)
        if not reconciled:
            raise AssertionError(f"settlement failed to reconcile: {record}")
        return record
