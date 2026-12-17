"""Run a season: simulate, score, persist, and render the dashboard.

    python -m bingebook.cli --events 300 --seed 42
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .report import render
from .scoring import score, threshold_sweep
from .sim import simulate_season
from .storage import write_season
from .stream import make_bus
from .verify import checkpoint_path


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="BingeBook: simulate and score a season of live-event markets")
    ap.add_argument("--events", type=int, default=300)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--db", type=Path, default=Path("out/bingebook.duckdb"))
    ap.add_argument("--html", type=Path, default=Path("docs/index.html"))
    args = ap.parse_args(argv)
    if args.events < 1:
        ap.error("--events must be positive")
    outputs = (args.db, checkpoint_path(args.db), args.html)
    if len({p.resolve() for p in outputs}) != len(outputs):
        ap.error("database, checkpoints and HTML paths must be distinct")

    bus = make_bus()
    results = simulate_season(args.events, args.seed, bus)
    bus.flush()
    card = score(results)
    sweep = threshold_sweep(results)
    write_season(results, args.db)
    render(results, card, sweep, args.html)

    indiv = sum(card.trader_brier.values()) / len(card.trader_brier)
    print(f"events={card.events} reconciled={card.reconciled} ledgers_verified={card.ledgers_verified}")
    print(f"market_brier={card.market_brier:.3f} avg_participant_brier={indiv:.3f}")
    for row in sweep:
        median = row["median_lead_minutes"]
        lead = "n/a" if median is None else f"{median:g} min"
        timely = f"{row['timely']}/{row['positive_events']}" if row["positive_events"] else "n/a"
        print(f"threshold={row['threshold']:.0%} alerts={row['alerts']} false_alarms={row['false_alarms']} "
              f"precision={_percent(row['precision'])} recall={_percent(row['recall'])} "
              f"median_lead={lead} timely={timely}")
    print(f"messages published: trades={bus.count('trades')} prices={bus.count('prices')} viewership={bus.count('viewership')}")
    print(f"wrote {args.db}, {checkpoint_path(args.db)} and {args.html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
