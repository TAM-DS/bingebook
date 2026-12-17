"""Exercise the full command, including report imports on every supported Python."""

from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from bingebook.cli import main
from bingebook.report import render
from bingebook.scoring import score, threshold_sweep
from bingebook.sim import simulate_season
from bingebook.storage import write_season
from bingebook.verify import checkpoint_path, verify_season


def test_one_event_no_surge_can_be_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BINGEBOOK_KAFKA", raising=False)
    db, html = tmp_path / "one.duckdb", tmp_path / "one.html"
    assert main(["--events", "1", "--seed", "42", "--db", str(db), "--html", str(html)]) == 0
    page = html.read_text(encoding="utf-8")
    assert "None" not in page and "No review was triggered" in page
    assert "higher forecast error" in page and "recall=n/a" in capsys.readouterr().out
    assert verify_season(db) == 1


def test_invalid_cli_input_rejected_before_writes(tmp_path):
    db = str(tmp_path / "out")
    with pytest.raises(SystemExit):
        main(["--events", "0", "--db", db])
    with pytest.raises(SystemExit):
        main(["--db", db, "--html", db])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", [
    "DELETE FROM ledger WHERE seq=(SELECT max(seq) FROM ledger)",
    "DELETE FROM ledger WHERE event_id='live-000'",
    "UPDATE ledger SET payload='{}' WHERE seq=1",
    "DELETE FROM events",
])
def test_persisted_ledger_damage_is_detected(tmp_path, change):
    db = tmp_path / "test.duckdb"
    write_season(simulate_season(2, 42), db)
    reference = tmp_path / "trusted.json"
    checkpoint_path(db).rename(reference)
    assert verify_season(db, reference) == 2
    with closing(duckdb.connect(str(db))) as con:
        con.execute(change)
    with pytest.raises(ValueError):
        verify_season(db, reference)


def test_a_damaged_rerun_does_not_replace_previous_season(tmp_path):
    db = tmp_path / "test.duckdb"
    results = simulate_season(2, 42)
    write_season(results, db)
    previous = db.read_bytes(), checkpoint_path(db).read_bytes()
    results[0].ledger.entries[0].payload["b"] = 0
    with pytest.raises(ValueError, match="verification"):
        write_season(results, db)
    assert previous == (db.read_bytes(), checkpoint_path(db).read_bytes())


def test_review_must_finish_strictly_before_crossing():
    # Alert at minute 1. Leads are -1, 0, 2 and 3. Only the final event qualifies.
    events = [SimpleNamespace(prices=[0.8, 0.8], outcome=True, crossing_minute=t)
              for t in (0, 1, 3, 4)]
    row, = threshold_sweep(events, thresholds=[0.8])
    assert row["timely"] == 1 and row["timely_recall"] == 0.25
    assert row["at_or_after"] == 2 and row["median_lead_minutes"] == 2
    assert row["timely_by_delay"] == {0: 2, 2: 1, 5: 0, 10: 0}
    with pytest.raises(ValueError):
        threshold_sweep(events, review_minutes=-1)


def test_published_season_matches_default_and_replayed_rules(tmp_path):
    events = simulate_season(300, 42)
    card = score(events)
    assert card.ledgers_verified == card.reconciled == 300
    sweep = threshold_sweep(events)
    current = render(events, card, sweep, tmp_path / "index.html")
    published = Path(__file__).resolve().parents[1] / "docs" / "index.html"
    assert current.read_text(encoding="utf-8") == published.read_text(encoding="utf-8")
    rows = {row["threshold"]: row for row in sweep}
    assert rows[0.8]["alerts"] == card.alerts == 36
    assert rows[0.8]["timely"] == 22 and rows[0.8]["at_or_after"] == 6
    assert rows[0.7]["timely"] == 63 and rows[0.7]["false_alarms"] == 4
    for event in events:
        minutes = [e.payload["minute"] for e in event.ledger.entries if "minute" in e.payload]
        assert minutes == sorted(minutes)


def test_review_scenarios_match_independent_replays():
    events = simulate_season(30, 9)
    baseline = threshold_sweep(events)
    for minutes in (0, 2, 5, 10):
        replay = threshold_sweep(events, review_minutes=minutes)
        assert [r["timely_by_delay"][minutes] for r in baseline] == [r["timely"] for r in replay]
        assert [r["alerts"] for r in baseline] == [r["alerts"] for r in replay]
