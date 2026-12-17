"""Persist a season to DuckDB so every number in the report can be queried.

Rows are staged as CSV and bulk-loaded, which keeps the only runtime
dependency DuckDB itself.
"""

from __future__ import annotations

import csv
import json
import tempfile
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

import duckdb

from .scoring import brier
from .sim import EventResult
from .verify import checkpoint_path, verify_season

SCHEMAS = {
    "events": "event_id VARCHAR, true_peak DOUBLE, outcome BOOLEAN, close_price DOUBLE, alert_minute INTEGER, "
              "crossing_minute INTEGER, market_brier DOUBLE, trades INTEGER",
    "prices": "event_id VARCHAR, minute INTEGER, p_yes DOUBLE",
    "viewership": "event_id VARCHAR, minute INTEGER, concurrent DOUBLE",
    "settlements": "event_id VARCHAR, outcome VARCHAR, winning_shares DOUBLE, paid_out DOUBLE, collected DOUBLE, "
                   "market_maker_pnl DOUBLE, subsidy_cap DOUBLE, reconciled BOOLEAN",
    "ledger": "event_id VARCHAR, seq INTEGER, kind VARCHAR, payload VARCHAR, prev_hash VARCHAR, hash VARCHAR",
}


def _rows(results: list[EventResult]) -> dict[str, list[list]]:
    out: dict[str, list[list]] = {k: [] for k in SCHEMAS}
    for r in results:
        out["events"].append([r.event_id, r.true_peak, r.outcome, r.close_price,
                              "" if r.alert_minute is None else r.alert_minute,
                              "" if r.crossing_minute is None else r.crossing_minute,
                              brier(r.close_price, r.outcome), r.trades])
        out["prices"].extend([r.event_id, m, p] for m, p in enumerate(r.prices))
        out["viewership"].extend([r.event_id, m, v] for m, v in enumerate(r.viewers))
        s = r.settlement
        out["settlements"].append([r.event_id, s["outcome"], s["winning_shares"], s["paid_out"], s["collected"],
                                   s["market_maker_pnl"], s["subsidy_cap"], s["reconciled"]])
        out["ledger"].extend([r.event_id, e.seq, e.kind, json.dumps(e.payload, sort_keys=True), e.prev_hash, e.hash]
                             for e in r.ledger.entries)
    return out


def write_season(results: list[EventResult], path: Path) -> None:
    """Stage and verify the database before replacing any previous results."""
    checks = {r.event_id: asdict(r.ledger.checkpoint) for r in results}
    if not results or len(checks) != len(results):
        raise ValueError("a season needs unique, nonempty event IDs")
    for r in results:
        if not (r.event_id and r.ledger.entries and r.ledger.entries[-1].kind == "settle"
                and r.ledger.entries[-1].payload == r.settlement and r.settlement["reconciled"]):
            raise ValueError(f"{r.event_id} has no matching final settlement")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        db = Path(tmp) / "season.duckdb"
        checkpoint_path(db).write_text(json.dumps(checks, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        with closing(duckdb.connect(str(db))) as con:
            for table, rows in _rows(results).items():
                f = Path(tmp) / f"{table}.csv"
                with f.open("w", newline="", encoding="utf-8") as fh:
                    csv.writer(fh).writerows(rows)
                cols = ", ".join(f"'{c.split()[0]}': '{c.split()[1]}'" for c in SCHEMAS[table].split(", "))
                con.execute(f"CREATE TABLE {table} ({SCHEMAS[table]})")
                con.execute(f"INSERT INTO {table} SELECT * FROM read_csv(?, header=false, columns={{{cols}}})",
                            [str(f)])
        verify_season(db)
        db.replace(path)
        checkpoint_path(db).replace(checkpoint_path(path))
