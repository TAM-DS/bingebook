from bingebook.ledger import Ledger
from bingebook.rules import SurgeRule


def test_alert_needs_sustained_probability_then_human_approval():
    led = Ledger()
    rule = SurgeRule("m", led, threshold=0.8, sustain_minutes=2)
    assert rule.observe(1, 0.85) is None       # one minute is not enough
    assert rule.observe(2, 0.70) is None       # streak broken
    assert rule.observe(3, 0.81) is None
    alert = rule.observe(4, 0.83)
    assert alert and alert["status"] == "pending_approval"
    assert rule.observe(5, 0.95) is None       # fires once
    rule.approve(6, reviewer="yield_lead")
    assert rule.alerts[-1]["status"] == "approved"
    assert [e.kind for e in led.entries] == ["alert", "approval"]


def test_never_fires_below_threshold():
    rule = SurgeRule("m", Ledger())
    assert all(rule.observe(t, 0.79) is None for t in range(50))
    assert rule.fired_at is None


def test_replayed_or_missing_minutes_and_invalid_approvals():
    import pytest

    rule = SurgeRule("m", Ledger())
    assert rule.observe(2, 0.8) is None
    assert rule.observe(2, 0.8) is None
    assert rule.observe(4, 0.8) is None
    message = rule.observe(5, 0.8)
    for minute, name in [(4, "reviewer"), (5, "  ")]:
        with pytest.raises(ValueError):
            rule.approve(minute, name)
    rule.approve(7, "reviewer")
    with pytest.raises(ValueError):
        rule.approve(8, "reviewer")
    assert message["status"] == "pending_approval"
    assert len(rule.ledger.entries) == 2
