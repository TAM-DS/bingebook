"""Render a self-contained HTML dashboard (no JavaScript, no external data)."""

from __future__ import annotations

import copy
import html
from pathlib import Path

from .scoring import Scorecard
from .sim import CLOSE_MINUTE, MINUTES, THRESHOLD, EventResult

BG, PANEL, BORDER, INK, MUTED = "#0E1116", "#161B22", "#2A313B", "#F2EFE9", "#9BA3AE"
AMBER, BLUE, GREEN, RED = "#F5A524", "#4DA3FF", "#3DD68C", "#FF6B5E"


def _esc(x) -> str:
    return html.escape(str(x))


def _pct(x: float | None, digits: int = 0) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


class Plot:
    """Tiny SVG plotting helper: linear axes, lines, markers, labels."""

    def __init__(self, w, h, x0, x1, y0, y1, pad=(48, 20, 36, 56)):
        self.w, self.h = w, h
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        self.pt, self.pr, self.pb, self.pl = pad
        self.parts: list[str] = []

    def X(self, x):
        return self.pl + (x - self.x0) / (self.x1 - self.x0) * (self.w - self.pl - self.pr)

    def Y(self, y):
        return self.h - self.pb - (y - self.y0) / (self.y1 - self.y0) * (self.h - self.pt - self.pb)

    def grid(self, xticks, yticks, xfmt=str, yfmt=str):
        for t in yticks:
            y = self.Y(t)
            self.parts.append(f'<line x1="{self.pl}" y1="{y:.1f}" x2="{self.w - self.pr}" y2="{y:.1f}" stroke="{BORDER}" stroke-width="1"/>')
            self.parts.append(f'<text x="{self.pl - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{MUTED}" font-size="12">{_esc(yfmt(t))}</text>')
        for t in xticks:
            x = self.X(t)
            self.parts.append(f'<text x="{x:.1f}" y="{self.h - self.pb + 18}" text-anchor="middle" fill="{MUTED}" font-size="12">{_esc(xfmt(t))}</text>')

    def line(self, xs, ys, color, width=2.5, dash=None):
        pts = " ".join(f"{self.X(x):.1f},{self.Y(y):.1f}" for x, y in zip(xs, ys))
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"{d}/>')

    def hline(self, y, color, label=None, dash="6 5"):
        yy = self.Y(y)
        self.parts.append(f'<line x1="{self.pl}" y1="{yy:.1f}" x2="{self.w - self.pr}" y2="{yy:.1f}" stroke="{color}" stroke-width="1.5" stroke-dasharray="{dash}"/>')
        if label:
            self.parts.append(f'<text x="{self.pl + 8}" y="{yy - 6:.1f}" text-anchor="start" fill="{color}" font-size="12">{_esc(label)}</text>')

    def vline(self, x, color, label=None, dash="4 4", anchor="start"):
        xx = self.X(x)
        self.parts.append(f'<line x1="{xx:.1f}" y1="{self.pt}" x2="{xx:.1f}" y2="{self.h - self.pb}" stroke="{color}" stroke-width="1.5" stroke-dasharray="{dash}"/>')
        if label:
            dx = 6 if anchor == "start" else -6
            self.parts.append(f'<text x="{xx + dx:.1f}" y="{self.pt + 12}" text-anchor="{anchor}" fill="{color}" font-size="12">{_esc(label)}</text>')

    def dot(self, x, y, color, r=5):
        self.parts.append(f'<circle cx="{self.X(x):.1f}" cy="{self.Y(y):.1f}" r="{r}" fill="{color}"/>')

    def axis_label(self, text, axis):
        if axis == "x":
            self.parts.append(f'<text x="{(self.pl + self.w - self.pr) / 2:.1f}" y="{self.h - 4}" text-anchor="middle" fill="{MUTED}" font-size="12">{_esc(text)}</text>')
        else:
            self.parts.append(f'<text transform="translate(14 {(self.pt + self.h - self.pb) / 2:.1f}) rotate(-90)" text-anchor="middle" fill="{MUTED}" font-size="12">{_esc(text)}</text>')

    def svg(self, title):
        return (f'<svg viewBox="0 0 {self.w} {self.h}" width="100%" role="img" aria-label="{_esc(title)}" '
                f'style="display:block;font-family:Inter,system-ui,sans-serif">' + "".join(self.parts) + "</svg>")


def pick_featured(results: list[EventResult]) -> EventResult:
    good = [r for r in results if r.outcome and r.alert_minute is not None and r.crossing_minute is not None
            and r.crossing_minute - r.alert_minute >= 4]
    return good[0] if good else results[0]


def _price_chart(r: EventResult) -> str:
    p = Plot(900, 320, 0, CLOSE_MINUTE, 0, 1)
    p.grid(range(0, CLOSE_MINUTE + 1, 15), [0, 0.25, 0.5, 0.75, 1.0], xfmt=lambda t: f"{t}m", yfmt=lambda v: f"{int(v * 100)}%")
    p.hline(0.80, AMBER, "80% surge rule")
    p.line(range(len(r.prices)), r.prices, BLUE, 3)
    if r.alert_minute is not None:
        p.vline(r.alert_minute, AMBER, f"alert, minute {r.alert_minute}", anchor="end")
        p.dot(r.alert_minute, r.prices[r.alert_minute], AMBER, 6)
    p.axis_label("minutes since the stream opened (trading closes at 90)", "x")
    p.axis_label("market's implied probability", "y")
    return p.svg("Implied probability over time for the featured event")


def _viewer_chart(r: EventResult) -> str:
    top = max(max(r.viewers), THRESHOLD) * 1.08 / 1e6
    p = Plot(900, 280, 0, MINUTES - 1, 0, top)
    p.grid(range(0, MINUTES, 30), [0, 10, 20, round(top / 5) * 5 if top > 25 else 25], xfmt=lambda t: f"{t}m", yfmt=lambda v: f"{v:g}M")
    p.hline(THRESHOLD / 1e6, RED, "25M threshold")
    p.vline(CLOSE_MINUTE, MUTED, "trading closes", anchor="start")
    if r.alert_minute is not None:
        p.vline(r.alert_minute, AMBER, "alert", anchor="end")
    if r.crossing_minute is not None:
        p.dot(r.crossing_minute, THRESHOLD / 1e6, RED, 6)
    p.line(range(MINUTES), [v / 1e6 for v in r.viewers], GREEN, 2.5)
    p.axis_label("minutes since the stream opened", "x")
    p.axis_label("concurrent viewers (synthetic)", "y")
    return p.svg("Synthetic concurrent viewership for the featured event")


def _calibration_chart(card: Scorecard) -> str:
    p = Plot(440, 400, 0, 1, 0, 1, pad=(24, 20, 44, 56))
    ticks = [0, 0.25, 0.5, 0.75, 1.0]
    p.grid(ticks, ticks, xfmt=lambda v: f"{int(v * 100)}%", yfmt=lambda v: f"{int(v * 100)}%")
    p.line([0, 1], [0, 1], MUTED, 1.5, dash="5 5")
    p.line([c["mean_forecast"] for c in card.calibration], [c["observed_rate"] for c in card.calibration], AMBER, 2)
    biggest = max(c["n"] for c in card.calibration)
    for c in card.calibration:
        p.dot(c["mean_forecast"], c["observed_rate"], AMBER, 3 + 7 * (c["n"] / biggest) ** 0.5)
    p.axis_label("market forecast at close", "x")
    p.axis_label("how often it actually happened", "y")
    return p.svg("Calibration of market forecasts")


def _tamper_demo(r: EventResult) -> str:
    forged = copy.deepcopy(r.ledger)
    trade = next(e for e in forged.entries if e.kind == "trade")
    trade.payload["shares"] = trade.payload["shares"] * 10
    ok, bad = forged.verify()
    original_ok, _ = r.ledger.verify()
    return (f"Original ledger: <b style='color:{GREEN}'>{'verified' if original_ok else 'FAILED'}</b> "
            f"({len(r.ledger.entries)} entries, head <code>{r.ledger.head[:16]}…</code>). "
            f"After multiplying one trade's shares by 10: <b style='color:{RED}'>{'verified' if ok else f'rejected at entry {bad}'}</b>.")


def render(results: list[EventResult], card: Scorecard, sweep: list[dict], out: Path) -> Path:
    r = pick_featured(results)
    indiv_avg = sum(card.trader_brier.values()) / len(card.trader_brier)
    improvement = 1 - card.market_brier / indiv_avg
    lead = r.crossing_minute - r.alert_minute if (r.alert_minute is not None and r.crossing_minute is not None) else None
    s = r.settlement

    tiles = [
        (f"{card.events}", "synthetic live events simulated"),
        (f"{card.reconciled}/{card.events}", "settlements reconciled to the share"),
        (f"{card.ledgers_verified}/{card.events}", "audit ledgers verified"),
        (f"{improvement * 100:.0f}%", "lower forecast error than the average participant"),
    ]
    tiles_html = "".join(
        f'<div class="tile"><div class="big">{_esc(v)}</div><div class="lbl">{_esc(l)}</div></div>' for v, l in tiles)

    board_rows = "".join(
        f"<tr><td>{_esc(name.replace('_', ' '))}</td><td>{b:.3f}</td></tr>"
        for name, b in sorted(card.trader_brier.items(), key=lambda kv: kv[1]))
    board_rows = f"<tr class='hl'><td>the market (all four pooled)</td><td>{card.market_brier:.3f}</td></tr>" + board_rows

    sweep_rows = "".join(
        f"<tr{' class=hl' if row['threshold'] == 0.7 else ''}><td>{int(row['threshold'] * 100)}%</td><td>{row['alerts']}</td>"
        f"<td>{row['false_alarms']}</td><td>{_pct(row['precision'])}</td><td>{_pct(row['recall'])}</td>"
        f"<td>{'n/a' if row['median_lead_minutes'] is None else f'{row['median_lead_minutes']:g} min'}</td></tr>"
        for row in sweep)

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>BingeBook: an internal prediction market for live-event ad yield</title>
<style>
body{{margin:0;background:{BG};color:{INK};font-family:Inter,system-ui,-apple-system,sans-serif;line-height:1.5}}
main{{max-width:1040px;margin:0 auto;padding:40px 20px 64px}}
h1{{font-size:40px;line-height:1.1;margin:8px 0 12px;letter-spacing:-0.02em}}
h2{{font-size:22px;margin:40px 0 8px}}
p{{color:#DCD8D0;max-width:760px}}
.eyebrow{{font-family:ui-monospace,Menlo,monospace;font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:{AMBER}}}
.note{{font-size:14px;color:{MUTED}}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:24px 0}}
.tile{{background:{PANEL};border:1px solid {BORDER};border-radius:14px;padding:18px}}
.big{{font-size:32px;font-weight:700}}
.lbl{{font-size:14px;color:{MUTED}}}
.panel{{background:{PANEL};border:1px solid {BORDER};border-radius:16px;padding:20px;margin:12px 0}}
.row{{display:flex;flex-wrap:wrap;gap:16px}} .row>.panel{{flex:1 1 420px}}
table{{border-collapse:collapse;width:100%;font-size:15px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid {BORDER}}}
th{{color:{MUTED};font-weight:500}}
tr.hl td{{color:{AMBER};font-weight:600}}
code{{font-family:ui-monospace,Menlo,monospace;font-size:13px;color:{INK}}}
.callout{{border-left:0;border:1px dashed {AMBER};border-radius:12px;padding:14px 18px;margin:16px 0}}
</style></head><body><main>
<div class="eyebrow">Synthetic data · play money · not affiliated with any streaming service</div>
<h1>BingeBook</h1>
<p>An internal prediction market for live-event ad yield. Sales planners, ad ops, content marketing and a forecast agent
trade play-money contracts on one question: <b>will peak concurrent viewers reach 25 million?</b> When the market's
implied probability holds above 80%, BingeBook recommends a CPM-floor review before the remaining ad breaks sell too cheaply.
Every market resolves against what actually happened, and every forecaster is scored.</p>
<div class="tiles">{tiles_html}</div>

<h2>One event, minute by minute</h2>
<p>Event <code>{_esc(r.event_id)}</code>. The surge rule fired at minute {r.alert_minute}; the 5-minute average audience crossed 25 million
at minute {r.crossing_minute}{f', a {lead}-minute warning' if lead is not None else ''}. The recommendation stayed
<b>pending</b> until a reviewer signed off. The market can propose; the system decides what is authorized.</p>
<div class="panel">{_price_chart(r)}</div>
<div class="panel">{_viewer_chart(r)}</div>

<h2>Measure the forecasters</h2>
<div class="row">
<div class="panel"><p class="note" style="margin-top:0">Calibration across {card.events} events. Points on the dashed line mean
"70% forecasts happen 70% of the time." Bigger dots hold more events.</p>{_calibration_chart(card)}</div>
<div class="panel"><p class="note" style="margin-top:0">Brier score at market close (lower is better; 0.25 is a coin flip).</p>
<table><tr><th>Forecaster</th><th>Brier score</th></tr>{board_rows}</table>
<p class="note">Pooling beat the average participant by {improvement * 100:.0f}%. The forecast agent on its own
scored {card.trader_brier['forecast_agent']:.3f}; the market's value is combining it with three human reads.</p></div>
</div>

<h2>Tune the rule on outcomes, not intuition</h2>
<p>Every price path replayed under four alert thresholds (2 consecutive minutes above the line).</p>
<div class="panel"><table><tr><th>Threshold</th><th>Alerts</th><th>False alarms</th><th>Precision</th><th>Recall</th><th>Median warning</th></tr>{sweep_rows}</table></div>
<div class="callout">At 80% the rule never cried wolf, but it caught only {_pct(sweep[2]['recall'])} of sellouts with about
{sweep[2]['median_lead_minutes']} minutes to spare. At 70% it kept precision at {_pct(sweep[1]['precision'])} while catching
{_pct(sweep[1]['recall'])}, with a median {sweep[1]['median_lead_minutes']}-minute warning. The data, not the first guess, sets the threshold.</div>

<h2>Settlement that reconciles</h2>
<div class="panel"><table>
<tr><th>Event {_esc(r.event_id)}</th><th></th></tr>
<tr><td>Outcome</td><td>{_esc(s['outcome'])}</td></tr>
<tr><td>Winning shares outstanding</td><td>{s['winning_shares']:.2f}</td></tr>
<tr><td>Points paid out</td><td>{s['paid_out']:.2f}</td></tr>
<tr><td>Points collected from trades</td><td>{s['collected']:.2f}</td></tr>
<tr><td>Market maker result (cap: −{s['subsidy_cap']:.2f})</td><td>{s['market_maker_pnl']:+.2f}</td></tr>
<tr class="hl"><td>Reconciled</td><td>{'yes' if s['reconciled'] else 'NO'}</td></tr>
</table>
<p class="note">{_tamper_demo(r)}</p></div>

<h2>Roadmap: three more markets on the same engine</h2>
<div class="panel"><table>
<tr><th>Market</th><th>Question it trades</th><th>Signal it raises</th></tr>
<tr><td>Premiere-to-Payoff Forecaster</td><td>Will a new title reach a top-10 chart within 72 hours?</td><td>De-risk upfront sponsorship packages</td></tr>
<tr><td>Brand-Safety Circuit Breaker</td><td>Will controversy around a title trigger advertiser pause requests?</td><td>Shift impressions to adjacent inventory early</td></tr>
<tr><td>Ad-Tier Churn &amp; Frequency Optimizer</td><td>Will a higher ad load push 30-day churn past a set threshold?</td><td>Test ad load against retention before rollout</td></tr>
</table></div>

<p class="note" style="margin-top:32px">All viewership, participants and outcomes are simulated. No real money, no payouts,
no real platform data. This is a reference implementation for decision intelligence, not a production system.
Generated by <code>python -m bingebook.cli</code>; every figure above is queryable in <code>out/bingebook.duckdb</code>.</p>
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out
