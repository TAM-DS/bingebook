"""Append-only, hash-chained audit ledger.

Every trade, alert, approval and settlement is recorded as an entry whose
hash covers its own content and the previous entry's hash. Editing or
deleting any past entry breaks every hash after it, so `verify()` catches it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

GENESIS = "0" * 64


def _digest(prev_hash: str, seq: int, kind: str, payload: dict) -> str:
    body = json.dumps(
        {"prev": prev_hash, "seq": seq, "kind": kind, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass
class Entry:
    seq: int
    kind: str
    payload: dict
    prev_hash: str
    hash: str


@dataclass
class Ledger:
    entries: list[Entry] = field(default_factory=list)

    @property
    def head(self) -> str:
        return self.entries[-1].hash if self.entries else GENESIS

    def append(self, kind: str, payload: dict) -> Entry:
        seq = len(self.entries)
        prev = self.head
        entry = Entry(seq, kind, dict(payload), prev, _digest(prev, seq, kind, payload))
        self.entries.append(entry)
        return entry

    def verify(self) -> tuple[bool, int | None]:
        """Return (ok, first_bad_seq)."""
        prev = GENESIS
        for i, e in enumerate(self.entries):
            if e.seq != i or e.prev_hash != prev:
                return False, i
            if _digest(e.prev_hash, e.seq, e.kind, e.payload) != e.hash:
                return False, i
            prev = e.hash
        return True, None
