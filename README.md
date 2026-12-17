# BingeBook

**A live-event prediction market for ad yield** · [Try the dashboard](https://tam-ds.github.io/bingebook/) · [View test runs](https://github.com/TAM-DS/bingebook/actions/workflows/ci.yml)

Live TV is back. If tonight’s audience beats the forecast, are we selling the last ad breaks too cheaply?

BingeBook brings a Wall Street market mechanism to that decision. Simulated sales, ad operations, marketing and
forecasting participants trade play-money contracts on one question.

> Will the peak five-minute average audience reach 25 million viewers?

When the implied probability holds at or above 80% for two consecutive minutes, the system recommends reviewing
the minimum price per thousand impressions (CPM floor). A named, simulated reviewer decides. The market never
changes an ad price. Every contract settles against the simulated audience, and every forecast gets scored.

**Try it.** Open [the review-time comparison](https://tam-ds.github.io/bingebook/#review) and switch from
two minutes to ten. Watch how many correct alerts still leave time to act.

![BingeBook overview: 300 events, 300/300 settlements reconciled, 300/300 ledgers verified, 13% lower forecast error](docs/img/overview.png)

> All viewership, participants and outcomes are synthetic. No real money, no payouts, no real platform data, and no
> affiliation with any streaming service. This is a reference implementation, not a production system.

## Results (300 synthetic events, seed 42)

| What was measured | Result |
| --- | --- |
| Settlements reconciled to the share | **300 / 300** |
| Ledgers verified against entry counts and final hashes | **300 / 300** |
| Market forecast error (Brier, lower is better) | **0.136** |
| Average individual participant | 0.156 (the market is **13% better**) |
| Best single participant (the forecast agent) | 0.133 |

The market’s Brier score was 13% lower than the average individual score. The forecast agent alone
scored slightly better than the market. Both results come from the same synthetic season.

In the featured event, the alert fired at minute 76, approval arrived at minute 78 and the five-minute
average crossed 25 million at minute 82. That left **four minutes to act**.

![One event minute by minute: implied probability crosses the 80% rule at minute 76; the audience crosses 25 million at minute 82](docs/img/live-event.png)

![Calibration across 300 events and the forecaster scoreboard](docs/img/forecasters.png)

### How often was there time to act?

Of 300 events, 145 reached the audience target. A **timely review** finishes strictly before the first crossing.
The table assumes a two-minute review. The live simulation uses the 80% rule. The other thresholds replay
the very same price paths without changing the original decisions.

| Threshold | Alerts | False alarms | Precision | Recall | Median lead | Timely reviews |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 60% | 169 | 61 | 64% | 74% | 33 min | 108 / 145 |
| **70% replay** | **71** | **4** | **94%** | **46%** | **12 min** | **63 / 145** |
| 80% default | 36 | 0 | 100% | 25% | 5 min | 22 / 145 |
| 90% | 12 | 0 | 100% | 8% | 0 min | 0 / 145 |

Moving from 80% to 70% adds **41 timely reviews and four false alarms**. With a ten-minute review,
the comparison changes to 42 timely reviews at 70% and three at 80%. The business decision depends on
how much each missed opportunity costs and how much review capacity the team has.

Precision and recall include correct alerts that arrive too late. Median lead includes true alerts at or
before the crossing. At 80%, one alert arrived at the crossing and five arrived afterward. An alert at the
crossing contributes zero minutes of lead and cannot count as timely.

![Approval delay comparison across four probability thresholds](docs/img/threshold-sweep.png)

### Build for the 1%

- **A settlement retries.** The same outcome returns the existing receipt with no second credit.
  A conflicting outcome fails. A reconciliation failure leaves balances and the final settlement record untouched.
- **A ledger loses its final entry.** The remaining prefix still forms a valid chain. Comparing the count and
  final hash with the saved checkpoint exposes the deletion.
- **A minute is repeated or missing.** Repeated observations cannot satisfy the two-minute rule, and a gap resets the streak.
- **Nobody reaches the target.** The report and command line show undefined recall as `n/a`.

![Settlement verification detects both an altered trade and a missing final entry](docs/img/settlement.png)

## How it works

```mermaid
flowchart TD
    A["Synthetic audience"] --> B["Four simulated forecasters"]
    B --> C["LMSR market"]
    C --> D["Sustained probability check"]
    D --> E["CPM floor review"]
    A --> F["Settle against five-minute average"]
    C --> F
    C --> G["Event ledger"]
    E --> G
    F --> G
    G --> H["Verify against checkpoints"]
    F --> I["Score and replay thresholds"]
```

- **LMSR pricing.** The logarithmic market scoring rule always quotes a price, so a thin internal market still
  works. The market maker's worst-case loss is capped at `b × ln 2`, which is checked at every settlement.
- **Dispersed information.** Each role has its own read on when the audience will arrive (promo pushes, social buzz,
  regional schedules). The market pools those reads into one number.
- **Governance.** Alerts are recommendations with
  status `pending_approval` until a reviewer signs off, and both steps land in the ledger.
- **Settlement that reconciles.** Every winning share pays exactly one point, paid-out points must equal winning shares,
  and the market maker must stay within its subsidy. If the books don't balance, settlement raises instead of finishing.
- **Tamper evidence.** Each ledger entry hashes its content and the previous hash. Each append also updates a separate checkpoint.
- **Measurement first.** Markets are scored with Brier score and calibration. Rules are scored with precision, recall
  and lead time, and tuned by replaying every price path.

## Run it

Use Python 3.11, 3.12 or 3.13 from the repository root. The default run uses an in-memory event bus.

```bash
pip install -e ".[dev]"
pytest -q
python -m bingebook.cli --events 300 --seed 42
python -m bingebook.verify out/bingebook.duckdb
```

The simulator stages and verifies a DuckDB database, then writes `out/bingebook.duckdb`,
`out/bingebook.duckdb.checkpoints.json` and a self-contained `docs/index.html`.
Open the HTML file locally to explore the results. You can also query the saved season.

```sql
SELECT count(*) FILTER (WHERE reconciled) AS reconciled, avg(market_brier) AS brier
FROM settlements JOIN events USING (event_id);
```

### Verify a saved season

Save a trusted copy of the checkpoint file separately before rerunning the simulator.
To check an archived database, pass that copy explicitly.

```bash
python -m bingebook.verify out/bingebook.duckdb --checkpoints /path/to/trusted.checkpoints.json
```

The verifier checks the event IDs, every ledger row, the entry count and the final hash. A mismatch exits
with status 1. Keep the trusted copy outside the database’s write boundary. Someone able to replace both
files can produce a matching pair. The verifier covers the event ledgers. It does not certify the numerical
contents of all analytical tables.

### Optional Kafka stream with Redpanda

```bash
docker compose up -d
pip install -e ".[kafka]"
BINGEBOOK_KAFKA=localhost:9092 python -m bingebook.cli
```

Trades, prices, viewership, alerts and settlements are published to their own topics. Without `BINGEBOOK_KAFKA`, an
in-memory bus carries the same messages, so the project runs on any laptop.

## Three possible markets for the same engine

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
  storage.py   staged DuckDB export and checkpoints
  verify.py    independent verification of persisted ledgers
  report.py    self-contained HTML dashboard
  stream.py    in-memory bus or Kafka
  cli.py       run a season end to end
tests/         pricing, tamper detection, settlement retries, approvals, CLI and season checks
```

Apache-2.0 licensed. Built with Claude Code and OpenAI Codex.
