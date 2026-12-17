"""Render a self-contained HTML dashboard (no JavaScript, no external data)."""

from __future__ import annotations

import copy
import html
from pathlib import Path

from .rules import DEFAULT_THRESHOLD, REVIEW_MINUTES
from .scoring import Scorecard
from .sim import CLOSE_MINUTE, MINUTES, THRESHOLD, EventResult, rolling_audience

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
    p.hline(DEFAULT_THRESHOLD, AMBER, f"{DEFAULT_THRESHOLD:.0%} surge rule")
    p.line(range(len(r.prices)), r.prices, BLUE, 3)
    if r.alert_minute is not None:
        p.vline(r.alert_minute, AMBER, f"alert, minute {r.alert_minute}", anchor="end")
        p.dot(r.alert_minute, r.prices[r.alert_minute], AMBER, 6)
    p.axis_label("minutes since the stream opened (trading closes at 90)", "x")
    p.axis_label("market's implied probability", "y")
    return p.svg("Implied probability over time for the featured event")


def _viewer_chart(r: EventResult) -> str:
    average = rolling_audience(r.viewers)
    top = max(max(average), THRESHOLD) * 1.08 / 1e6
    p = Plot(900, 280, 0, MINUTES - 1, 0, top)
    p.grid(range(0, MINUTES, 30), [0, 10, 20, int(top // 5) * 5], xfmt=lambda t: f"{t}m", yfmt=lambda v: f"{v:g}M")
    p.hline(THRESHOLD / 1e6, RED, "25M threshold")
    p.vline(CLOSE_MINUTE, MUTED, "trading closes", anchor="start")
    if r.alert_minute is not None:
        p.vline(r.alert_minute, AMBER, "alert", anchor="end")
    if r.crossing_minute is not None:
        p.dot(r.crossing_minute, average[r.crossing_minute] / 1e6, RED, 6)
    p.line(range(MINUTES), [v / 1e6 for v in average], GREEN, 2.5)
    p.axis_label("minutes since the stream opened", "x")
    p.axis_label("five-minute average viewers", "y")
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
    original_ok, _ = r.ledger.verify()
    badge = '<b class="pass">verified</b>' if original_ok else '<b class="fail">FAILED</b>'
    summary = (
        f"Original ledger {badge} "
        f"({r.ledger.checkpoint.count} entries, final hash <code>{r.ledger.checkpoint.head[:16]}…</code>)."
    )
    checks = []
    for label in ("Changed trade size", "Removed final settlement"):
        forged = copy.deepcopy(r.ledger)
        if label == "Changed trade size":
            trade = next((e for e in forged.entries if e.kind == "trade"), None)
            if trade is None:
                continue
            trade.payload["shares"] *= 10
        else:
            forged.entries.pop()
        ok, bad = forged.verify()
        result = "unexpectedly passed" if ok else f"detected at entry {bad}"
        checks.append(f"<li>{label} · <b>{result}</b></li>")
    return f"<p>{summary}</p><p>Integrity checks on copies of this ledger</p><ul>{''.join(checks)}</ul>"


def _event_summary(r: EventResult) -> str:
    alert, crossing = r.alert_minute, r.crossing_minute
    if alert is None:
        return ("No review was triggered. The audience stayed below the target." if crossing is None
                else f"The audience reached the target at minute {crossing} without an alert.")
    review = alert + REVIEW_MINUTES
    text = f"The rule fired at minute {alert}. The simulated reviewer signed off at minute {review}. "
    if crossing is None:
        return text + "The audience stayed below the target, so this was a false alarm."
    text += f"The five-minute average reached 25 million at minute {crossing}. "
    if review >= crossing:
        return text + "The review finished too late to act before the crossing."
    return text + f"That left {crossing - review} minutes to act."


def _minutes(value: float | None) -> str:
    return "n/a" if value is None else f"{value:g} min"


def _decision_panel(sweep: list[dict]) -> tuple[str, str]:
    """Render keyboard-accessible, precomputed scenarios without scripts or network calls."""
    choices, rules, panels = [], [], []
    defaults = sweep[0]["review_minutes"]
    total = sweep[0]["positive_events"]
    for minutes in sweep[0]["timely_by_delay"]:
        ident = f"delay-{minutes}"
        checked = " checked" if minutes == defaults else ""
        choices.append(f'<input type="radio" name="delay" id="{ident}"{checked}>'
                       f'<label for="{ident}">{minutes} min</label>')
        rules.append(f"#{ident}:checked ~ .view-{minutes} {{display:block}}")
        rows = []
        for row in sweep:
            count = row["timely_by_delay"][minutes]
            threshold = row["threshold"]
            width = 100 * count / total if total else 0
            mark = ' <small>default</small>' if threshold == DEFAULT_THRESHOLD else ''
            count_label = f"{count} of {total}" if total else "n/a"
            rows.append(
                f'<tr><th scope="row">{threshold:.0%}{mark}</th>'
                f'<td class="count">{count_label}<div class="track"><i style="width:{width:.2f}%"></i></div></td>'
                f'<td>{row["false_alarms"]}</td><td>{row["alerts"]}</td>'
                f'<td>{_pct(row["precision"])}</td><td>{_pct(row["recall"])}</td>'
                f'<td>{_minutes(row["median_lead_minutes"])}</td><td>{row["at_or_after"]}</td></tr>'
            )
        by_threshold = {row["threshold"]: row for row in sweep}
        summary = ""
        if total and 0.7 in by_threshold and DEFAULT_THRESHOLD in by_threshold:
            low, high = by_threshold[0.7], by_threshold[DEFAULT_THRESHOLD]
            gain = low["timely_by_delay"][minutes] - high["timely_by_delay"][minutes]
            extra = low["false_alarms"] - high["false_alarms"]
            summary = (f'<p class="summary">Moving the threshold from {DEFAULT_THRESHOLD:.0%} to 70% '
                       f'adds <b>{gain} timely reviews</b> and <strong>{extra} false alarms</strong>.</p>')
        elif not total:
            summary = "<p>No event reached 25 million. Recall is undefined for this season.</p>"
        panels.append(f"""
        <div class="scenario view-{minutes}">
        {summary}
        <div class="scroll" tabindex="0" role="region" aria-label="Threshold results for {minutes} minutes of review">
        <table class="comparison"><thead><tr>
        <th>Threshold</th><th>Timely reviews</th><th>False alarms</th><th>Alerts</th>
        <th>Precision</th><th>Recall</th><th>Median lead</th><th>At or after target</th>
        </tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>""")
    panel = f"""
    <section id="review"><h2>How much time does the team need?</h2>
    <p>Replay the same events with different approval delays. A review counts as timely only if
    it finishes <b>before</b> the audience reaches 25 million. Each alert requires two consecutive minutes
    at or above its threshold.</p>
    <fieldset class="panel"><legend>Review time</legend>
    {''.join(choices)}
{''.join(panels)}
    <details><summary>How to read these results</summary>
    <p>Precision measures how often an alert was right. Recall measures how many events reaching the target had an alert.
    Both include correct alerts that arrived too late. Median lead uses correct alerts at or before the crossing.
    The last column counts alerts at or after it. Same-minute alerts have zero lead.</p>
    <p>Only timely reviews depend on the delay. The market still runs with the {DEFAULT_THRESHOLD:.0%} rule
    and a {REVIEW_MINUTES}-minute simulated approval. The replay never changes a price or an approval.</p></details>
    </fieldset></section>"""
    return panel.strip(), "".join(rules)


def render(results: list[EventResult], card: Scorecard, sweep: list[dict], out: Path) -> Path:
    r = pick_featured(results)
    indiv_avg = sum(card.trader_brier.values()) / len(card.trader_brier)
    improvement = 1 - card.market_brier / indiv_avg
    comparison, rules = _decision_panel(sweep)
    direction = "lower" if improvement >= 0 else "higher"
    relative = f"{abs(improvement):.0%}"
    s = r.settlement

    tiles = [
        (f"{card.events}", "synthetic live events simulated"),
        (f"{card.reconciled}/{card.events}", "settlements reconciled to the share"),
        (f"{card.ledgers_verified}/{card.events}", "audit ledgers verified"),
        (relative, f"{direction} forecast error than the average participant"),
    ]
    tiles_html = "".join(
        f'<div class="tile"><div class="big">{_esc(v)}</div><div class="lbl">{_esc(l)}</div></div>' for v, l in tiles)

    board_rows = "".join(
        f"<tr><td>{_esc(name.replace('_', ' '))}</td><td>{b:.3f}</td></tr>"
        for name, b in sorted(card.trader_brier.items(), key=lambda kv: kv[1]))
    board_rows = f"<tr class='hl'><td>the market (all four pooled)</td><td>{card.market_brier:.3f}</td></tr>" + board_rows

    styles = """*{box-sizing:border-box}
.tile,.panel{min-width:0}
.tile:first-child .big{color:var(--amber)}
.tile:nth-child(2) .big,.tile:nth-child(3) .big,.pass,.summary b{color:var(--green)}
.tile:last-child .big{color:var(--blue)}
.lbl,.note,small{color:#b2bbc7}
legend{padding:0 8px;color:#d5dbe6;font-weight:600}
fieldset.panel{padding-top:12px}
input[type=radio]{position:absolute;opacity:0;width:1px;height:1px}
label{display:inline-block;padding:9px 17px;margin:4px 6px 4px 0;border-radius:8px;border:1px solid #657286;cursor:pointer;color:#e8eaf0;font-weight:600}
label:hover{background:#283342}
input:checked+label{background:var(--amber);border-color:var(--amber);color:#18130d}
input:focus-visible+label,:focus-visible{outline:3px solid #93caff;outline-offset:4px}
.scenario{display:none}
.summary{margin:16px 0 8px;max-width:none}
.fail{color:#ff8277}
.summary strong,small{color:var(--amber)}
.scroll{overflow-x:auto}
.comparison{min-width:820px}
.comparison td,.comparison th{padding:11px 8px;text-align:right}
.comparison th[scope=row]{font-weight:700;color:#f7f7f7}
.comparison th:first-child,.comparison th:nth-child(2),.comparison .count{text-align:left}
.count{min-width:144px}
.track{background:#323d4b;height:5px;border-radius:4px;margin:5px 0}
.track i{display:block;height:100%;background:var(--green);border-radius:4px}
summary{cursor:pointer;color:#9ccfff;font-weight:600}
details{margin-top:18px}
code{overflow-wrap:anywhere}
.chart{min-width:670px}
@media(max-width:940px){
 .comparison th:first-child{position:sticky;left:0;background:#161b22;box-shadow:1px 0 #38404c}
 .scenario .scroll:before{content:"Scroll across for more metrics";display:block;color:#b2bbc7;font-size:14px}
}
.row>.panel{min-width:0}
@media(max-width:700px){
 main{padding:24px 14px 36px}.panel{padding:13px}.tiles{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
 .tile{padding:11px}.big{font-size:clamp(1.15rem,5vw,1.7rem)}.lbl,.note{font-size:.875rem}
 label{font-size:14px;padding:10px 8px;margin-right:3px}
 th,td{padding:8px 6px}small{display:block}
}
"""
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>BingeBook: an internal prediction market for live-event ad yield</title>
<style>
:root{{--green:{GREEN};--blue:{BLUE};--amber:{AMBER}}}
body{{margin:0;background:{BG};color:{INK};font-family:Inter,system-ui,-apple-system,sans-serif;line-height:1.5;font-variant-numeric:tabular-nums}}
main{{max-width:1100px;margin:0 auto;padding:40px 20px 64px}}
h1{{font-size:clamp(2.6rem,6vw,4rem);line-height:1.1;margin:8px 0 12px;letter-spacing:-.045em}}
h2{{font-size:clamp(1.3rem,3vw,1.6rem);letter-spacing:-.025em;margin:40px 0 8px}}
p{{color:#DCD8D0;max-width:80ch}}
.eyebrow{{font-family:ui-monospace,Menlo,monospace;font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:{AMBER}}}
.note{{font-size:14px;color:{MUTED}}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:24px 0}}
.tile{{background:{PANEL};border:1px solid {BORDER};border-radius:14px;padding:18px 20px}}
.big{{font-size:32px;font-weight:700}}
.lbl{{font-size:14px;color:{MUTED}}}
.panel{{background:{PANEL};border:1px solid {BORDER};border-radius:16px;padding:20px;margin:12px 0}}
.row{{display:flex;flex-wrap:wrap;gap:16px}} .row>.panel{{flex:1 1 420px}}
table{{border-collapse:collapse;width:100%;font-size:15px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid {BORDER}}}
th{{color:{MUTED};font-weight:500}}
tr.hl td{{color:{AMBER};font-weight:600}}
code{{font-family:ui-monospace,Menlo,monospace;font-size:13px;color:{INK}}}
{styles}
{rules}
</style></head><body><main>
<div class="eyebrow">Synthetic data · play money · not affiliated with any streaming service</div>
<h1>BingeBook</h1>
<p>Should the ad sales team review its minimum price for the remaining breaks?
Four simulated participants trade on whether the five-minute average audience will reach
<b>25 million viewers</b>. A sustained {DEFAULT_THRESHOLD:.0%} probability triggers a human review.
The market never changes an ad price.</p>
<div class="tiles">{tiles_html}</div>
{comparison}
<h2>One event, minute by minute</h2>
<p>Event <code>{_esc(r.event_id)}</code> · {_event_summary(r)}</p>
<div class="panel scroll" tabindex="0" role="region" aria-label="Forecast timeline"><div class="chart">{_price_chart(r)}</div></div>
<div class="panel scroll" tabindex="0" role="region" aria-label="Audience timeline"><div class="chart">{_viewer_chart(r)}</div></div>

<h2>Measure the forecasters</h2>
<div class="row">
<div class="panel"><p class="note" style="margin-top:0">Calibration across {card.events} events. Points on the dashed line mean
"70% forecasts happen 70% of the time." Bigger dots hold more events.</p>{_calibration_chart(card)}</div>
<div class="panel"><p class="note" style="margin-top:0">Brier score at market close (lower is better; 0.25 is a coin flip).</p>
<table><tr><th>Forecaster</th><th>Brier score</th></tr>{board_rows}</table>
<p class="note">The market’s forecast error was {relative} {direction} than the participant average of {indiv_avg:.3f}. Compare it with the forecast agent alone.</p></div>
</div>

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
<div class="note">{_tamper_demo(r)}</div></div>

<p class="note" style="margin-top:32px">All viewership, participants and outcomes are simulated. No real money, no payouts,
no real platform data. This is a reference implementation for decision intelligence, not a production system.
Generated with <code>python -m bingebook.cli</code>. The simulation writes a DuckDB database and a separate ledger checkpoint file.</p>
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out
