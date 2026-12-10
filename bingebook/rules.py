"""Decision rules that turn market prices into governed recommendations.

The market can propose. The system decides what is authorized: an alert is
only a recommendation until a named human reviewer approves it, and both
steps land in the audit ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ledger import Ledger


@dataclass
class SurgeRule:
    """Flag a CPM-floor review when P(YES) stays at or above `threshold`."""

    market_id: str
    ledger: Ledger
    threshold: float = 0.80
    sustain_minutes: int = 2
    _streak: int = 0
    fired_at: int | None = None
    alerts: list[dict] = field(default_factory=list)

    def observe(self, minute: int, p_yes: float) -> dict | None:
        if self.fired_at is not None:
            return None
        self._streak = self._streak + 1 if p_yes >= self.threshold else 0
        if self._streak < self.sustain_minutes:
            return None
        self.fired_at = minute
        alert = {
            "market": self.market_id,
            "minute": minute,
            "p_yes": round(p_yes, 4),
            "recommendation": "Review CPM floor for remaining live ad breaks",
            "status": "pending_approval",
        }
        self.ledger.append("alert", alert)
        self.alerts.append(alert)
        return alert

    def approve(self, minute: int, reviewer: str, decision: str = "approved") -> dict:
        if self.fired_at is None:
            raise ValueError("nothing to approve")
        record = {"market": self.market_id, "minute": minute, "reviewer": reviewer, "decision": decision}
        self.ledger.append("approval", record)
        self.alerts[-1]["status"] = decision
        return record
