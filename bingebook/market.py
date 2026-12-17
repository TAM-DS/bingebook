"""A play-money binary market with budgets, positions and reconciled settlement.

No real money: every trader holds a fixed points budget. Settlement pays
1 point per winning share and must reconcile exactly before it is final.
"""

from __future__ import annotations

import math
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
    _receipt: dict | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not math.isfinite(self.b) or self.b <= 0:
            raise ValueError("liquidity must be finite and positive")

    @property
    def p_yes(self) -> float:
        return lmsr.price_yes(self.q_yes, self.q_no, self.b)

    def register(self, trader: str, budget: float) -> None:
        if not self.is_open or trader in self.budgets or not trader.strip():
            raise TradeRejected("registration requires an open market and a new, named trader")
        if not math.isfinite(budget) or budget < 0:
            raise TradeRejected("budget must be finite and non-negative")
        self.budgets[trader] = budget
        self.positions.setdefault(trader, Position())

    def trade(self, trader: str, side: str, shares: float, minute: int) -> float:
        if not self.is_open:
            raise TradeRejected("market is closed")
        if trader not in self.budgets:
            raise TradeRejected(f"unknown trader {trader!r}")
        if side not in ("YES", "NO"):
            raise TradeRejected("side must be YES or NO")
        if not math.isfinite(shares) or shares <= 0:
            raise TradeRejected("shares must be positive")
        price = lmsr.trade_cost(self.q_yes, self.q_no, self.b, side, shares)
        if not math.isfinite(price) or price > self.budgets[trader] + 1e-9:
            raise TradeRejected("insufficient budget")
        next_yes = self.q_yes + (shares if side == "YES" else 0)
        next_no = self.q_no + (shares if side == "NO" else 0)
        self.ledger.append(
            "trade",
            {
                "market": self.market_id,
                "minute": minute,
                "trader": trader,
                "side": side,
                "shares": round(shares, 6),
                "cost": round(price, 6),
                "p_yes_after": round(lmsr.price_yes(next_yes, next_no, self.b), 6),
            },
        )
        self.budgets[trader] -= price
        pos = self.positions[trader]
        self.q_yes, self.q_no = next_yes, next_no
        if side == "YES":
            pos.yes += shares
        else:
            pos.no += shares
        pos.spent += price
        return price

    def close(self, minute: int) -> None:
        if not self.is_open:
            return
        self.ledger.append("close", {"market": self.market_id, "minute": minute, "p_yes": round(self.p_yes, 6)})
        self.is_open = False

    def settle(self, outcome: bool) -> dict:
        """Pay winners and reconcile. Raises if the books don't balance."""
        if self.is_open:
            raise TradeRejected("close the market before settling")
        if not isinstance(outcome, bool):
            raise TradeRejected("outcome must be boolean")
        if not self.ledger.verify()[0]:
            raise TradeRejected("ledger verification failed")
        if self._receipt is not None:
            if outcome != self.outcome:
                raise TradeRejected("conflicting settlement outcome")
            return self._receipt.copy()
        payouts = {t: (p.yes if outcome else p.no) for t, p in self.positions.items()}
        total_paid_out = sum(payouts.values())
        winning_shares = self.q_yes if outcome else self.q_no
        total_collected = sum(p.spent for p in self.positions.values())
        mm_pnl = total_collected - total_paid_out
        # Reconciliation: every winning share is paid exactly once, and the
        # market maker never loses more than its LMSR subsidy.
        reconciled = abs(total_paid_out - winning_shares) < 1e-6 and mm_pnl >= -lmsr.max_market_maker_loss(self.b) - 1e-6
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
        if not reconciled:
            raise AssertionError(f"settlement failed to reconcile: {record}")
        # No balances or final records change until every check has passed.
        self.ledger.append("settle", record)
        for t, amount in payouts.items():
            self.budgets[t] += amount
        self.outcome = outcome
        self._receipt = record.copy()
        return record
