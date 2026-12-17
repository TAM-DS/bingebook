"""Hash-linked records with a separate expected count and final hash.

A valid prefix is itself a valid chain. Check it against a checkpoint captured
at append time, never against a head recomputed from the records under review.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field

GENESIS = "0" * 64


def _digest(prev_hash: str, seq: int, kind: str, payload: dict) -> str:
    body = json.dumps(
        {"prev": prev_hash, "seq": seq, "kind": kind, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass
class Entry:
    seq: int
    kind: str
    payload: dict
    prev_hash: str
    hash: str


@dataclass(frozen=True)
class Checkpoint:
    count: int
    head: str


def verify_entries(entries: Iterable[Entry], expected: Checkpoint) -> tuple[bool, int | None]:
    """Return the first bad index, including the index of a missing tail."""
    prev, count = GENESIS, 0
    for i, e in enumerate(entries):
        if i >= expected.count or e.seq != i or e.prev_hash != prev:
            return False, i
        try:
            digest = _digest(prev, i, e.kind, e.payload)
        except (TypeError, ValueError):
            return False, i
        if digest != e.hash:
            return False, i
        prev, count = digest, i + 1
    if count != expected.count:
        return False, count
    if prev != expected.head:
        return False, max(count - 1, 0)
    return True, None


@dataclass
class Ledger:
    entries: list[Entry] = field(default_factory=list, init=False)
    _checkpoint: Checkpoint = field(default=Checkpoint(0, GENESIS), init=False)

    @property
    def head(self) -> str:
        return self.entries[-1].hash if self.entries else GENESIS

    @property
    def checkpoint(self) -> Checkpoint:
        return self._checkpoint

    def append(self, kind: str, payload: dict) -> Entry:
        seq, prev = len(self.entries), self.head
        if self._checkpoint != Checkpoint(seq, prev):
            raise ValueError("ledger length or head changed before append")
        snapshot = copy.deepcopy(payload)
        entry = Entry(seq, kind, snapshot, prev, _digest(prev, seq, kind, snapshot))
        self.entries.append(entry)
        self._checkpoint = Checkpoint(seq + 1, entry.hash)
        return entry

    def verify(self) -> tuple[bool, int | None]:
        return verify_entries(self.entries, self.checkpoint)
