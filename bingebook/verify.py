"""Verify persisted event ledgers against a trusted season checkpoint file."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from itertools import groupby
from pathlib import Path

import duckdb

from .ledger import Checkpoint, Entry, verify_entries


def checkpoint_path(db: Path) -> Path:
    return db.with_name(db.name + ".checkpoints.json")


def verify_season(db: Path, checkpoints: Path | None = None) -> int:
    """Check the complete event set, ordering, record contents and final heads."""
    expected = json.loads((checkpoints or checkpoint_path(db)).read_text(encoding="utf-8"))
    if not isinstance(expected, dict) or not expected:
        raise ValueError("missing season checkpoints")
    with closing(duckdb.connect(str(db), read_only=True)) as con:
        ids = sorted(expected)
        for table in ("events", "settlements"):
            actual = [row[0] for row in con.execute(f"SELECT event_id FROM {table} ORDER BY event_id").fetchall()]
            if actual != ids:
                raise ValueError(f"{table} event IDs differ from checkpoints")
        cursor = con.execute("SELECT event_id, seq, kind, payload, prev_hash, hash FROM ledger ORDER BY event_id, seq")
        rows = (row for batch in iter(lambda: cursor.fetchmany(2048), []) for row in batch)
        seen = set()
        for event, group in groupby(rows, key=lambda row: row[0]):
            if event not in expected:
                raise ValueError(f"unexpected ledger {event}")
            entries = (Entry(seq, kind, json.loads(body), prev, digest)
                       for _, seq, kind, body, prev, digest in group)
            ok, bad = verify_entries(entries, Checkpoint(**expected[event]))
            if not ok:
                raise ValueError(f"{event} failed ledger verification at entry {bad}")
            seen.add(event)
        if seen != set(expected):
            raise ValueError("missing event ledger")
    return len(seen)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("--checkpoints", type=Path, help="trusted checkpoint file saved when the season was created")
    args = parser.parse_args(argv)
    try:
        count = verify_season(args.db, args.checkpoints)
    except (ValueError, OSError, TypeError, duckdb.Error) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
    print(f"Verified {count} event ledgers against their checkpoints.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
