"""Event stream abstraction.

`InMemoryBus` runs anywhere with no services. `KafkaBus` publishes the same
messages to Kafka or Redpanda when `BINGEBOOK_KAFKA` is set (see
docker-compose.yml). The simulator only talks to the bus interface.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict


class InMemoryBus:
    def __init__(self) -> None:
        self.topics: dict[str, list[dict]] = defaultdict(list)

    def publish(self, topic: str, message: dict) -> None:
        self.topics[topic].append(message)

    def count(self, topic: str) -> int:
        return len(self.topics[topic])

    def flush(self) -> None:  # parity with KafkaBus
        return None


class KafkaBus(InMemoryBus):
    """Mirrors every message to Kafka; keeps the in-memory copy for reporting."""

    def __init__(self, bootstrap: str) -> None:
        super().__init__()
        from confluent_kafka import Producer  # optional dependency

        self._producer = Producer({"bootstrap.servers": bootstrap})

    def publish(self, topic: str, message: dict) -> None:
        super().publish(topic, message)
        self._producer.produce(topic, json.dumps(message).encode("utf-8"))

    def flush(self) -> None:
        self._producer.flush()


def make_bus() -> InMemoryBus:
    bootstrap = os.environ.get("BINGEBOOK_KAFKA")
    return KafkaBus(bootstrap) if bootstrap else InMemoryBus()
