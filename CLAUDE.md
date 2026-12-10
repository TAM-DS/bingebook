# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is
BingeBook is a play-money internal prediction market for live-event ad yield. All data is synthetic.
There is no real money, no payouts, and no real platform data. Keep it that way.

## Commands
- Install: `pip install -e ".[dev]"`
- Test: `pytest -q`
- Full season and dashboard: `python -m bingebook.cli --events 300 --seed 42`

## Rules for changes
- Settlement must reconcile: `Market.settle` raises if paid-out points differ from winning shares,
  or if the market maker loses more than its LMSR subsidy (`b * ln 2`). Never weaken that check.
- Every trade, alert, approval and settlement is appended to the hash-chained ledger. Never edit
  entries in place; add new ones.
- Rules only recommend. An alert stays `pending_approval` until a named reviewer approves it.
- Keep results deterministic for a given seed, and keep the README numbers in sync with
  `python -m bingebook.cli --events 300 --seed 42`.
- Do not add brand names, logos or real viewership figures from any streaming service.
