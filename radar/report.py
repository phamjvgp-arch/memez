"""Turns screened data into Telegram messages (HTML). Pure formatting, no network."""
import html
import math
from collections import Counter
from statistics import median

from .model import STAGE_LABEL, num

CHART = "https://dexscreener.com/solana/"


def esc(s):
    return html.escape(str(s), quote=False)


def usd(x):
    x = num(x)
    if x >= 1e9:
        return f"${x / 1e9:.1f}B"
    if x >= 1e6:
        return f"${x / 1e6:.1f}M"
    if x >= 1e5:
        return f"${x / 1e3:.0f}K"
    if x >= 1e3:
        return f"${x / 1e3:.1f}K"
    return f"${x:.0f}"


def price(x):
    x = num(x)
    if x <= 0:
        return "$0"
    if x >= 1:
        return f"${x:,.2f}"
    decimals = min(12, -int(math.floor(math.log10(x))) + 3)
    return f"${x:.{decimals}f}"


def pct(x):
    x = num(x)
    if abs(x) >= 10:
        return f"{x:+,.0f}%"
    return f"{x:+.1f}%"


def ago(hours):
    if hours is None:
        return "age unknown"
    if hours < 1:
        return f"{max(1, round(hours * 60))}m"
    if hours < 48:
        return f"{hours:.0f}h"
    return f"{hours / 24:.0f}d"


def when(dt):
    hour = dt.strftime("%I").lstrip("0") or "12"
    return f"{dt.strftime('%a %b')} {dt.day}, {hour}:{dt.strftime('%M %p')} {dt.strftime('%Z')}"


def sym(c):
    return f'<a href="{CHART}{c.address}">${esc(c.symbol[:14])}</a>'


def stage_text(c, now):
    age = c.age_hours(now)
    if c.stage == "final_stretch":
        return f"Final stretch {num(c.grad_pct):.0f}%"
    if c.stage == "migrated":
        return f"Migrated {ago(age)} ago"
    if c.stage == "established":
        return f"Established, {ago(age)} old"
    if c.stage == "new_pair":
        return f"New pair, {ago(age)} old"
    return STAGE_LABEL.get(c.stage, c.stage)


def card(i, c, now):
    """Full shortlist entry."""
    lines = [f"<b>{i}. {sym(c)}</b> · {stage_text(c, now)} · <b>{c.score}</b>/100"]
    lines.append(f"MC {usd(c.fdv)} · Liq {usd(c.liq)} · 1h {pct(c.chg.get('h1'))} · 6h {pct(c.chg.get('h6'))} · 24h {pct(c.chg.get('h24'))}")
    lines.append(f"Vol 1h {usd(c.vol.get('h1'))} · buys/sells {int(num(c.tx.get('buys')))}/{int(num(c.tx.get('sells')))}"
                 f" · {int(num(c.tx.get('buyers')))} buyers · type: {esc(', '.join(c.types[:2]))}")
    if c.reasons:
        lines.append("Why: " + esc("; ".join(c.reasons)))
    good = []
    i_ = c.info
    if i_:
        if i_.get("mint") == "no" and i_.get("freeze") == "no":
            good.append("mint + freeze revoked")
        if i_.get("top10") is not None and c.stage not in ("final_stretch", "new_pair"):
            good.append(f"top-10 hold {i_['top10']:.0f}%")   # on the curve, the curve itself holds most supply
        if i_.get("holders") is not None:
            good.append(f"{i_['holders']:,} holders")
        if good:
            lines.append("🔎 " + esc(" · ".join(good)))
    else:
        lines.append("🔎 holder check not available this run")
    warn = [t for lvl, t in c.flags if lvl in ("high", "med")]
    notes = [t for lvl, t in c.flags if lvl == "note"]
    if warn:
        lines.append("⚠️ " + esc(" · ".join(warn)))
    if notes:
        lines.append("ℹ️ " + esc(" · ".join(notes)))
    lines.append(f"<code>{esc(c.address)}</code>")
    return "\n".join(lines)


def line(c, now):
    """One-line board entry."""
    if c.stage == "final_stretch":
        return f"• {sym(c)} · {num(c.grad_pct):.0f}% bonded · MC {usd(c.fdv)} · {c.trades_h1()} trades/1h · 1h {pct(c.chg.get('h1'))}{warn(c)}"
    if c.stage == "new_pair":
        return f"• {sym(c)} · {ago(c.age_hours(now))} old · MC {usd(c.fdv)} · {int(num(c.tx.get('buyers')))} buyers"
    return f"• {sym(c)} · MC {usd(c.fdv)} · liq {usd(c.liq)} · 1h {pct(c.chg.get('h1'))} · 24h {pct(c.chg.get('h24'))} · score {c.score}{warn(c)}"


def warn(c):
    """Short warning suffix for one-line entries."""
    high = [t for lvl, t in c.flags if lvl == "high"]
    med = [t for lvl, t in c.flags if lvl == "med"]
    if high:
        return f" · ⚠️ {esc(high[0])}" + (f" +{len(high) + len(med) - 1} more" if len(high) + len(med) > 1 else "")
    if med:
        return f" · ⚠️ {esc(med[0])}"
    return ""


def types_section(r):
    metas = [m for m in r["metas"] if m["volume"] >= 250_000]
    out = []
    if metas:
        hot = [m for m in sorted(metas, key=lambda m: m["h1"], reverse=True)[:3] if m["h1"] > 0]
        cold = [m for m in sorted(metas, key=lambda m: m["h1"])[:3] if m["h1"] < 0]
        out.append("<b>Coin types right now</b> (market-wide, DexScreener)")
        for m in hot:
            out.append(f"🔥 {m['emoji']} {esc(m['name'])} {pct(m['h1'])} 1h · {pct(m['h24'])} 24h · {usd(m['volume'])} vol")
        if not hot:
            out.append("No type is up in the last hour.")
        if cold:
            out.append("🧊 Cooling: " + ", ".join(f"{esc(m['name'])} {pct(m['h1'])} 1h" for m in cold))
    counts = Counter(c.types[0] for c in r["radar"])
    if counts:
        named = [(t, n) for t, n in counts.most_common() if t != "other"][:5]
        top = [f"{n} {esc(t)}" for t, n in named]
        if counts.get("other"):
            top.append(f"{counts['other']} other")
        out.append("On your radar: " + " · ".join(top))
    return "\n".join(out)


def header(title, r):
    bits = [f"{title} · {when(r['slot'])}" + (" (sent late)" if r.get("late") else "")]
    mk = []
    if r.get("sol_price"):
        ch = f" ({pct(r['sol_change'])} 24h)" if r.get("sol_change") is not None else ""
        mk.append(f"SOL {price(r['sol_price'])}{ch}")
    mk.append(f"{len(r['tracked'])} coins scanned")
    bits.append(" · ".join(mk))
    return "\n".join(bits)


def footer(r, cfg):
    p = cfg["profile"]
    out = []
    if p.get("monthly_budget_usd") and p.get("positions_per_month"):
        cap = p["monthly_budget_usd"] / p["positions_per_month"]
        out.append(f"Size cap by your rules: ${cap:.0f} a position (${p['monthly_budget_usd']:.0f}/mo ÷ {p['positions_per_month']}).")
    out.append("A screen, not a buy signal. Check the chart and holders in Axiom before any entry.")
    if r.get("errors"):
        out.append("⚠️ Some data was unavailable this run: " + esc("; ".join(r["errors"][:3])))
    return "\n".join(out)


def alert_sections(r, cfg):
    now = r["now"]
    secs = [header("🛰 <b>Radar</b>", r), types_section(r)]
    if r["shortlist"]:
        secs.append("<b>Shortlist</b>: cleared your filters, ranked by score")
        secs += [card(i, c, now) for i, c in enumerate(r["shortlist"], 1)]
    else:
        secs.append("<b>Shortlist</b>\nNothing cleared your filters this run. That is a real result, not an error.")
    boards = [("Final stretch", "final_stretch", "moves in minutes; likely changed by the time you read this"),
              ("Just migrated", "migrated", None), ("Established runners", "established", None)]
    for title, stage, note in boards:
        rows = r["boards"].get(stage) or []
        if rows:
            head = f"<b>{title}</b>" + (f" ({note})" if note else "")
            secs.append("\n".join([head] + [line(c, now) for c in rows]))
    np_ = r["new_pairs"]
    if r["new_pair_count"]:
        head = (f"<b>New pairs, mood only</b>\nOf the {r['new_pair_count']} newest launches sampled, "
                f"{len(r['new_pairs_active'])} have real buyer activity")
        secs.append("\n".join([head] + [line(c, now) for c in np_]))
    if r.get("dropped"):
        rows = ["<b>Dropped off since the last alert</b>"]
        for d in r["dropped"]:
            rows.append(f"• ${esc(d['symbol'])} · {esc(d['why'])}" + (f" · {pct(d['change'])} since" if d.get("change") is not None else ""))
        secs.append("\n".join(rows))
    if r.get("watch"):
        rows = ["<b>Your watchlist</b>"]
        for w in r["watch"]:
            rows.append(f"• ${esc(w['symbol'])} · {price(w['price'])} · MC {usd(w['fdv'])} · liq {usd(w['liq'])} · 24h {pct(w['h24'])}")
        secs.append("\n".join(rows))
    secs.append(footer(r, cfg))
    return secs


def performance(r):
    """How coins flagged in the last 24h have done since they were first flagged."""
    rows, dead = [], 0
    for addr, rec in r["flagged_24h"].items():
        cur = r["reprices"].get(addr)
        if not cur or not cur["price"] or not rec.get("p"):
            dead += 1
            continue
        rows.append({"symbol": rec["s"], "stage": rec.get("st", ""), "types": rec.get("ty") or ["other"],
                     "change": (cur["price"] / rec["p"] - 1) * 100, "liq": cur["liq"], "address": addr})
    rows.sort(key=lambda x: x["change"], reverse=True)
    return rows, dead


def nightly_sections(r, cfg):
    now = r["now"]
    secs = [header("🌙 <b>Nightly overview</b>", r)]

    # 1. What kind of coins did well
    metas = [m for m in r["metas"] if m["volume"] >= 250_000]
    if metas:
        best = [m for m in sorted(metas, key=lambda m: m["h24"], reverse=True)[:3] if m["h24"] > 0]
        worst = [m for m in sorted(metas, key=lambda m: m["h24"])[:3] if m["h24"] < 0]
        rows = ["<b>Types of coins today</b> (24h, market-wide)"]
        rows += [f"▲ {m['emoji']} {esc(m['name'])} {pct(m['h24'])} · {usd(m['volume'])} vol · {m['tokens']} coins" for m in best]
        rows += [f"▼ {m['emoji']} {esc(m['name'])} {pct(m['h24'])}" for m in worst]
        secs.append("\n".join(rows))

    # 2. How today's shortlisted coins did
    rows, dead = performance(r)
    total = len(rows) + dead
    if total:
        up = sum(1 for x in rows if x["change"] > 0)
        out = [f"<b>How the radar's picks held up</b> (last 24h, measured from when each was first shown to you)",
               f"{total} shown · {up} up · {len(rows) - up} down · {dead} no longer priced (likely dead)"]
        if rows:
            out.append(f"Median move: {pct(median(x['change'] for x in rows))}")
            out += [f"▲ ${esc(x['symbol'])} {pct(x['change'])} · {STAGE_LABEL.get(x['stage'], x['stage']).lower()} · {esc(x['types'][0])}"
                    for x in rows[:3] if x["change"] > 0]
            out += [f"▼ ${esc(x['symbol'])} {pct(x['change'])}" for x in rows[-3:] if x["change"] < 0 and x not in rows[:3]]
            win_types = Counter(x["types"][0] for x in rows if x["change"] > 0)
            if win_types:
                out.append("Winners by type: " + " · ".join(f"{n} {esc(t)}" for t, n in win_types.most_common(4)))
            win_stage = Counter(STAGE_LABEL.get(x["stage"], x["stage"]).lower() for x in rows if x["change"] > 0)
            if win_stage:
                out.append("Winners by stage: " + " · ".join(f"{n} {esc(t)}" for t, n in win_stage.most_common(3)))
        secs.append("\n".join(out))
    else:
        secs.append("<b>How the radar's picks held up</b>\nNo shortlisted coins in the last 24 hours yet. This fills in after the first day of alerts.")

    # 3. Still standing
    if r["shortlist"]:
        secs.append("<b>Still standing tonight</b>: on your list for tomorrow")
        secs += [card(i, c, now) for i, c in enumerate(r["shortlist"], 1)]
    else:
        secs.append("<b>Still standing tonight</b>\nNothing clears your filters right now.")

    # 4. What to look for tomorrow (rules, not predictions)
    tips = []
    if metas:
        lead = max(metas, key=lambda m: m["h24"])
        if lead["h24"] > 0:
            state = "and are still rising in the last hour" if lead["h1"] > 0 else "but are cooling in the last hour, so watch for rotation into another type"
            tips.append(f"{esc(lead['name'])} coins led the day ({pct(lead['h24'])}) {state}.")
        riser = max(metas, key=lambda m: m["h1"])
        if riser is not lead and riser["h1"] > 1:
            tips.append(f"{esc(riser['name'])} is the fastest riser this hour ({pct(riser['h1'])}); check whether it holds by morning.")
    if total >= 5:
        rate = up / total * 100
        if rate < 35:
            tips.append(f"Only {rate:.0f}% of shortlisted coins were up. Consider raising min_score or min_liquidity_usd in config.toml.")
        elif rate > 60:
            tips.append(f"{rate:.0f}% of shortlisted coins were up. The current filters fit today's market.")
        else:
            tips.append(f"{rate:.0f}% of shortlisted coins were up: roughly a coin flip, so position size matters more than selection.")
    if r.get("migrated_seen"):
        seen, alive = r["migrated_seen"], r["migrated_alive"]
        tips.append(f"Of {seen} freshly migrated coins seen in the last day, {alive} still hold your minimum liquidity.")
    if r.get("sol_change") is not None and r["sol_change"] <= -5:
        tips.append(f"SOL is down {abs(r['sol_change']):.0f}% today. Memecoins tend to fall harder than SOL on red days.")
    keep = [c for c in r["shortlist"] if c.persistence >= 3]
    if keep:
        tips.append("Longest on the radar: " + ", ".join(f"${esc(c.symbol)}" for c in keep[:3])
                    + ". See if they hold liquidity overnight before treating them as anything more than candidates.")
    if tips:
        secs.append("<b>What to look for tomorrow</b>\n" + "\n".join("• " + t for t in tips))
    if r.get("watch"):
        rows = ["<b>Your watchlist</b>"]
        for w in r["watch"]:
            rows.append(f"• ${esc(w['symbol'])} · {price(w['price'])} · MC {usd(w['fdv'])} · 24h {pct(w['h24'])}")
        secs.append("\n".join(rows))
    secs.append(footer(r, cfg))
    return secs
