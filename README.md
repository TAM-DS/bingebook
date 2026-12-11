# BingeBook

**Live TV is back.**  Boxing, football, live talent shows with real-time voting. Every live event raises the same question on the ad side: if tonight's audience is bigger than forecast, are you selling the last ad breaks too cheap?

BingeBook is a play-money internal prediction market built to answer it.

**An internal prediction market for live-event ad yield, where every forecast gets settled and scored.**

Streaming culture meets Wall Street order books. Sales planners, ad ops, content marketing and a forecast agent trade
**play-money** contracts on one question during a live event:

> Will the peak 5-minute average of concurrent viewers reach 25 million?

When the market's implied probability holds above a threshold, BingeBook raises a **CPM-floor review** before the
remaining ad breaks sell too cheaply. The recommendation stays pending until a named reviewer approves it.
After the event, every market resolves against what actually happened, settlement reconciles to the share, and every
forecaster is scored.

**Live dashboard: [tam-ds.github.io/bingebook](https://tam-ds.github.io/bingebook/)**

![BingeBook overview: 300 events, 300/300 settlements reconciled, 300/300 ledgers verified, 13% lower forecast error](docs/img/overview.png)

> All viewership, participants and outcomes are synthetic. No real money, no payouts, no real platform data, and no
> affiliation with any streaming service. This is a reference implementation, not a production system.

## Results (300 synthetic events, seed 42)

| What was measured | Result |
| --- | --- |
| Settlements reconciled to the share | **300 / 300** |
| Audit ledgers verified (hash chain intact) | **300 / 300** |
| Market forecast error (Brier, lower is better) | **0.136** |
| Average individual participant | 0.156 (the market is **13% better**) |
| Best single participant (the forecast agent) | 0.133 |

The pooled market beat the average participant by 13% and three of the four participants. The forecast agent alone
scored slightly better. That is a finding, not a failure: the market's job is to combine the agent with three human
reads, and the scoreboard tells you exactly how much each one adds.

![One event minute by minute: implied probability crosses the 80% rule at minute 76; the audience crosses 25 million at minute 82](docs/img/live-event.png)

![Calibration across 300 events and the forecaster scoreboard](docs/img/forecasters.png)

### Tuning the alert rule on outcomes

Every price path replayed under four thresholds (two consecutive minutes above the line):

| Threshold | Alerts | False alarms | Precision | Recall | Median warning |
| --- | --- | --- | --- | --- | --- |
| 60% | 169 | 61 | 64% | 74% | 33 min |
| **70%** | **71** | **4** | **94%** | **46%** | **12 min** |
| 80% | 36 | 0 | 100% | 25% | 5 min |
| 90% | 12 | 0 | 100% | 8% | 0 min |

The first design used 80%. It never cried wolf, but it caught only a quarter of sellouts with about five minutes to
spare. At 70%, precision stays at 94% while recall nearly doubles and the warning grows to 12 minutes. The data, not the
first guess, sets the threshold.

![Threshold sweep: 70% keeps 94% precision with a 12-minute median warning](docs/img/threshold-sweep.png)

![Settlement record that reconciles, with a tamper test that rejects an edited trade](docs/img/settlement.png)

Open the [live dashboard](https://tam-ds.github.io/bingebook/) (or `docs/index.html`) for one event minute by minute, calibration across the season, the scoreboard,
the threshold sweep, and a settlement record with a live tamper test.

## How it works

```
synthetic viewership ──▶ participants form beliefs ──▶ LMSR market maker ──▶ implied probability
        │                     (dispersed information)        │                        │
        │                                                     ▼                        ▼
        │                                         hash-chained audit ledger ◀── surge rule (recommend only)
        │                                                     │                        │
        └──────────── outcome (5-min average) ───────▶ settlement + reconciliation    human approval
                                                              │
                                                              ▼
                                         scoring: Brier, calibration, alert precision/recall/lead time
```

- **Pricing: LMSR.** The logarithmic market scoring rule always quotes a price, so a thin internal market still
  works. The market maker's worst-case loss is capped at `b × ln 2`, which is checked at every settlement.
- **Dispersed information.** Each role has its own read on when the audience will arrive (promo pushes, social buzz,
  regional schedules). The market pools those reads into one number.
- **Governance.** The market can propose; the system decides what is authorized. Alerts are recommendations with
  status `pending_approval` until a reviewer signs off, and both steps land in the ledger.
- **Settlement that reconciles.** Every winning share pays exactly one point, paid-out points must equal winning shares,
  and the market maker must stay within its subsidy. If the books don't balance, settlement raises instead of finishing.
- **Tamper evidence.** Each ledger entry hashes its content plus the previous hash. Editing or deleting any past entry
  is caught at that entry.
- **Measurement first.** Markets are scored with Brier score and calibration. Rules are scored with precision, recall
  and lead time, and tuned by replaying every price path.

## Run it

```bash
pip install -e ".[dev]"
pytest -q
python -m bingebook.cli --events 300 --seed 42
```

This writes `out/bingebook.duckdb` (events, prices, viewership, settlements and the full ledger) and
`docs/index.html`. Every number in this README is a query away:

```sql
SELECT count(*) FILTER (WHERE reconciled) AS reconciled, avg(market_brier) AS brier
FROM settlements JOIN events USING (event_id);
```

### Optional: stream through Kafka (Redpanda)

```bash
docker compose up -d
pip install -e ".[kafka]"
BINGEBOOK_KAFKA=localhost:9092 python -m bingebook.cli
```

Trades, prices, viewership, alerts and settlements are published to their own topics. Without `BINGEBOOK_KAFKA`, an
in-memory bus carries the same messages, so the project runs on any laptop.

## Roadmap: three more markets on the same engine

| Market | Question it trades | Signal it raises |
| --- | --- | --- |
| Premiere-to-Payoff Forecaster | Will a new title reach a top-10 chart within 72 hours? | De-risk upfront sponsorship packages |
| Brand-Safety Circuit Breaker | Will controversy around a title trigger advertiser pause requests? | Shift impressions to adjacent inventory early |
| Ad-Tier Churn & Frequency Optimizer | Will a higher ad load push 30-day churn past a set threshold? | Test ad load against retention before rollout |

## Limits, stated plainly

- Synthetic data only. The viewership model, participant behavior and outcome are simulated, so results show how the
  system behaves, not how any real audience behaves.
- Participants are simulated roles. Real internal markets also need incentives to participate, rules against trading
  on confidential information, and protections against manipulation.
- The approval step is simulated (`yield_lead (simulated)`). In production it would be a real reviewer with access
  controls.
- No authentication, multi-tenant isolation or production storage. The DuckDB file is an analysis store, not a
  compliance archive.
- Play money only. Real-money event contracts are regulated, and nothing here is built or intended for that.

## Project layout

```
bingebook/
  lmsr.py      pricing, trade cost, subsidy bound
  market.py    budgets, positions, close, reconciled settlement
  ledger.py    hash-chained audit ledger
  rules.py     surge rule (recommend, then approve)
  sim.py       synthetic live events and participants
  scoring.py   Brier, calibration, alert quality, threshold sweep
  storage.py   DuckDB persistence
  report.py    self-contained HTML dashboard
  stream.py    in-memory bus or Kafka
  cli.py       run a season end to end
tests/         16 tests: pricing, ledger tamper detection, settlement, rules, season results
```

Built with Claude Code. Apache-2.0 licensed.
