#!/usr/bin/env python3
"""Render public/index.html from data/cohorts.json (no dependencies).

Rates for cohort ages 0-6 days are exact (full index retention).
Ages 7/14/30: survivor counts are exact; rates are estimated against
recent daily birth volume and drawn hollow. See METHODOLOGY.md.
"""
import html
import json
import math
import statistics

DAYS = ["0", "1", "2", "3", "4", "5", "6", "7", "14", "30"]
EXACT = {"0", "1", "2", "3", "4", "5", "6"}
COLORS = ["#f59e0b", "#38bdf8", "#a78bfa", "#34d399", "#f472b6", "#facc15"]


def fmt(n):
    return f"{n:,}"


def births_baseline(lp):
    """Median daily births over ages 1-6 (full-retention window)."""
    vals = [lp["cohorts"][d]["total"] for d in ["1", "2", "3", "4", "5", "6"]
            if lp["cohorts"].get(d, {}).get("total")]
    return statistics.median(vals) if vals else 0


def rate(lp, day):
    """(percent, is_exact) or None."""
    c = lp["cohorts"].get(day, {})
    if not c.get("total") and day in EXACT:
        return None
    if day in EXACT:
        return 100.0 * c["real_liquidity"] / c["total"], True
    base = births_baseline(lp)
    if not base:
        return None
    return 100.0 * c.get("real_liquidity", 0) / base, False


def line_chart(series, y_ticks, y_label_fmt, x_labels):
    """series: [(name, color, [(x_index, value, exact), ...])], log10 y."""
    W, H, PL, PR, PT, PB = 880, 360, 70, 175, 24, 44
    lo, hi = math.log10(y_ticks[0]), math.log10(y_ticks[-1])

    def X(j):
        return PL + j * (W - PL - PR) / (len(x_labels) - 1)

    def Y(v):
        return PT + (H - PT - PB) * (1 - (math.log10(max(v, y_ticks[0])) - lo)
                                     / (hi - lo))

    svg = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for t in y_ticks:
        svg.append(f'<line x1="{PL}" y1="{Y(t):.1f}" x2="{W-PR}" '
                   f'y2="{Y(t):.1f}" stroke="#2a2f3a"/>'
                   f'<text x="{PL-8}" y="{Y(t)+4:.1f}" fill="#9aa3b2" '
                   f'font-size="12" text-anchor="end">'
                   f'{y_label_fmt(t)}</text>')
    for j, lab in enumerate(x_labels):
        svg.append(f'<text x="{X(j):.1f}" y="{H-16}" fill="#9aa3b2" '
                   f'font-size="12" text-anchor="middle">{lab}</text>')
    for name, color, pts in series:
        if len(pts) < 2:
            continue
        path = " ".join(f"{'M' if k == 0 else 'L'}{X(j):.1f},{Y(v):.1f}"
                        for k, (j, v, _e) in enumerate(pts))
        svg.append(f'<path d="{path}" fill="none" stroke="{color}" '
                   f'stroke-width="2.5"/>')
        for j, v, exact in pts:
            fill = color if exact else "#0b0e14"
            svg.append(f'<circle cx="{X(j):.1f}" cy="{Y(v):.1f}" r="4" '
                       f'fill="{fill}" stroke="{color}" stroke-width="2">'
                       f'<title>{html.escape(name)} {x_labels[j]}: '
                       f'{v:.3g}{"" if exact else " (estimated rate)"}'
                       f'</title></circle>')
        lj, lv, _ = pts[-1]
        svg.append(f'<text x="{X(lj)+10:.1f}" y="{Y(lv)+4:.1f}" '
                   f'fill="{color}" font-size="13">'
                   f'{html.escape(name)}</text>')
    svg.append("</svg>")
    return "".join(svg)


def main():
    data = json.load(open("data/cohorts.json"))
    lps = data["launchpads"]
    by_id = {lp["id"]: lp for lp in lps}
    x_labels = [f"{d}d" for d in DAYS]

    # survival series (skip launchpads too small for a meaningful curve)
    surv_series = []
    for i, lp in enumerate(lps):
        if births_baseline(lp) < 100:
            continue
        pts = []
        for j, d in enumerate(DAYS):
            r = rate(lp, d)
            if r and r[0] > 0:
                pts.append((j, r[0], r[1]))
        surv_series.append((lp["name"], COLORS[i % len(COLORS)], pts))
    surv_svg = line_chart(surv_series, [0.01, 0.1, 1, 10, 100],
                          lambda t: f"{t:g}%", x_labels)

    # retention series: indexed pools per cohort day
    ret_series = []
    for i, lp in enumerate(lps):
        if births_baseline(lp) < 100:
            continue
        pts = [(j, lp["cohorts"][d]["total"], True)
               for j, d in enumerate(DAYS)
               if lp["cohorts"].get(d, {}).get("total")]
        ret_series.append((lp["name"], COLORS[i % len(COLORS)], pts))
    ret_svg = line_chart(ret_series, [10, 100, 1000, 10000, 100000],
                         lambda t: fmt(int(t)), x_labels)

    # insights from data
    pump = by_id.get("pump-fun", {})
    pc = pump.get("cohorts", {})
    base = births_baseline(pump) if pump else 0
    insights = []
    if pc:
        insights.append(
            f"<b>The first day kills almost everything.</b> Pump.fun "
            f"births run at ~{fmt(int(base))} pools/day. Of the cohort "
            f"born 1 day ago, {fmt(pc['1']['real_liquidity'])} "
            f"({rate(pump, '1')[0]:.2f}%) still trade with real "
            f"liquidity; by day 3 it is {fmt(pc['3']['real_liquidity'])} "
            f"({rate(pump, '3')[0]:.2f}%), and by day 6, "
            f"{fmt(pc['6']['real_liquidity'])} "
            f"({rate(pump, '6')[0]:.3f}%).")
        insights.append(
            f"<b>A month later, survivors are countable on two hands "
            f"per launch day.</b> {fmt(pc['30']['real_liquidity'])} pools "
            f"born 30 days ago on Pump.fun still have real liquidity — "
            f"an estimated {rate(pump, '30')[0]:.3f}% of that day's "
            f"births. The 7-day cohort has "
            f"{fmt(pc['7']['real_liquidity'])} survivors "
            f"(~{rate(pump, '7')[0]:.3f}%).")
        insights.append(
            f"<b>The index forgets the dead.</b> Indexed Pump.fun pools "
            f"per cohort day hold at ~{fmt(int(base))} through age 6 "
            f"days, then collapse to {fmt(pc['7']['total'])} at 7 days "
            f"and {fmt(pc['30']['total'])} at 30 days. Anyone dividing "
            f"survivors by <i>retained</i> pools would conclude old "
            f"cohorts are healthier — the opposite of the truth. That "
            f"is why 7/14/30-day rates here are estimated against "
            f"recent birth volume and marked hollow.")

    # table
    rows = []
    for lp in lps:
        b = births_baseline(lp)
        cells = [f"<td><b>{html.escape(lp['name'])}</b></td>",
                 f"<td>{fmt(int(b)) if b else '—'}</td>"]
        for d in ["1", "3", "7", "30"]:
            c = lp["cohorts"].get(d, {})
            r = rate(lp, d)
            if r is None:
                cells.append("<td>—</td>")
            else:
                mark = "" if r[1] else " ~"
                cells.append(f"<td>{fmt(c.get('real_liquidity', 0))}"
                             f"<br><small>{mark}{r[0]:.3f}%</small></td>")
        cells.append(f"<td>{fmt(lp['cohorts'].get('7', {}).get('reserve_10000', 0))}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")

    surv = []
    for lp in lps:
        for s in lp.get("top_survivors_7d", []):
            surv.append((lp["name"], s))
    surv.sort(key=lambda t: t[1]["reserve_usd"], reverse=True)
    surv_rows = "".join(
        f"<tr><td>{html.escape(s['name'] or '?')}</td>"
        f"<td>{html.escape(name)}</td>"
        f"<td>${s['reserve_usd']:,.0f}</td>"
        f"<td>${s['volume_h24_usd']:,.0f}</td>"
        f"<td><a href='https://solscan.io/token/{html.escape(s['token'])}' "
        f"target='_blank' rel='noopener'>mint</a> · "
        f"<a href='https://www.geckoterminal.com/solana/pools/"
        f"{html.escape(s['pool'])}' target='_blank' rel='noopener'>pool</a>"
        f"</td></tr>" for name, s in surv[:12])

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solana Launchpad Survival — who is still alive after 7/30 days?</title>
<style>
body{{background:#0b0e14;color:#e6e9f0;font-family:system-ui,sans-serif;
padding:32px 20px;max-width:980px;margin-inline:auto;line-height:1.55}}
h1{{font-size:2rem;margin:.2em 0}} .sub{{color:#9aa3b2}}
.card{{background:#12161f;border:1px solid #232936;border-radius:14px;
padding:20px 22px;margin:18px 0}}
table{{width:100%;border-collapse:collapse;font-size:.95rem}}
th,td{{padding:9px 10px;border-bottom:1px solid #232936;text-align:right}}
th:first-child,td:first-child{{text-align:left}}
small{{color:#9aa3b2}} a{{color:#38bdf8}}
.def{{background:#0f1a12;border-color:#1e3a26}}
footer{{color:#9aa3b2;font-size:.85rem;margin-top:28px}}
svg{{width:100%;height:auto}}
</style></head><body>
<p class="sub">CoinGecko Long Tail hackathon · Analytics, Data &amp; Media ·
snapshot {html.escape(data['generated_at'][:16].replace('T', ' '))} UTC</p>
<h1>Solana Launchpad Survival</h1>
<p class="sub">Of the tokens born on a Solana launchpad, how many still
have <b>real liquidity</b> days later? Exact counts from the CoinGecko
API — and an honest account of where exactness ends.</p>

<div class="card def"><b>“Real liquidity” (our definition, not a
CoinGecko field):</b> pool reserve ≥ $1,000 <b>and</b> ≥ $100 traded in
the last 24h <b>and</b> ≥ 5 transactions in the last 24h. The activity
filters matter: bonding curves keep four-figure <i>virtual</i> reserves
long after trading stops. A cohort is every pool created on that
launchpad in one 24-hour birth window ending N days before the snapshot.</div>

<div class="card"><h2>Survival curves (log scale)</h2>{surv_svg}
<p><small>Solid points (ages 0–6d) are exact rates: the index still
retains every birth. Hollow points (7/14/30d) are estimated rates —
survivor counts are exact, the birth denominator is estimated from
recent daily launch volume (see retention chart). Launchpads with
&lt;100 births/day are in the table only.</small></p></div>

<div class="card"><h2>What the data says</h2>
{''.join(f'<p>{t}</p>' for t in insights)}</div>

<div class="card"><h2>By launchpad</h2>
<table><tr><th>Launchpad</th><th>Births/day<br>(recent median)</th>
<th>Alive 1d</th><th>Alive 3d</th><th>Alive 7d</th><th>Alive 30d</th>
<th>Reserve ≥$10k<br>(7d cohort)</th></tr>{''.join(rows)}</table>
<p><small>Alive = pools from that cohort day still trading with real
liquidity, then survival %. “~” = estimated rate (exact survivor count
÷ recent median births/day). Small launchpads (tens of births/day)
carry wide uncertainty.</small></p></div>

<div class="card"><h2>The retention cliff — why old cohorts lie</h2>
{ret_svg}
<p><small>Indexed pools per cohort day. Flat through age ~6 days, then
the index prunes the dead. Dividing survivors by retained pools would
make old cohorts look healthier than young ones.</small></p></div>

<div class="card"><h2>Top survivors — born 7 days ago, still trading</h2>
<table><tr><th>Pool</th><th>Launchpad</th><th>Reserve</th>
<th>Volume 24h</th><th>Verify</th></tr>{surv_rows}</table></div>

<div class="card"><h2>Methodology &amp; known biases</h2>
<p>Cohorts and counts come from CoinGecko
<code>/onchain/pools/megafilter</code> (Analyst) with
<code>networks=solana</code>, the launchpad's DEX ID, and
<code>pool_created_hour_min/max</code> birth windows; survival filters
are <code>reserve_in_usd_min</code>, <code>h24_volume_usd_min</code>,
<code>tx_count_min</code>. Megafilter returns 20 pools/page with no
total, so every count is exact via binary search on the last non-empty
page ({fmt(data.get('api_calls', 0))} API calls for this snapshot).</p>
<ul>
<li><b>Retention cliff:</b> dead pools are pruned after ~a week, so
7/14/30-day denominators are estimated from recent birth volume,
assuming launch volume is roughly stable.</li>
<li><b>Graduation:</b> a graduated token migrates to a new pool; its
birth pool can look dead while the token lives elsewhere.</li>
<li><b>Snapshot:</b> reserve/volume as of the timestamp above.</li>
<li><b>Wash activity:</b> thresholds are a low bar for “not
abandoned”, not proof of organic demand.</li>
<li>Boop.fun, Wavebreak, Token Mill return no pools newer than
Sep–Nov 2025 and are excluded as inactive.</li>
</ul></div>

<footer>Market data by <a href="https://www.coingecko.com">CoinGecko</a>
(onchain / GeckoTerminal). Built 13–15 Dec 2026 for the CoinGecko Long
Tail hackathon. Definitions and thresholds are the author's.</footer>
</body></html>"""
    import os
    os.makedirs("public", exist_ok=True)
    open("public/index.html", "w").write(page)
    print("Wrote public/index.html", len(page), "bytes")


if __name__ == "__main__":
    main()
