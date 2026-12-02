"""Turns screened data into Telegram messages (HTML). Pure formatting, no network."""
import html
import math
from statistics import median

from .model import num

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


def mcap(x):
    """Market cap, or n/a when the feed has not priced the coin yet (instead of a misleading $0)."""
    return usd(x) if num(x) > 0 else "n/a"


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


KIND_LABEL = {"early": "early runners", "narrative": "narrative pings", "shortlist": "shortlist"}


def track_record(r):
    """How every coin the radar showed you in the last 7 days has done. Returns (text, rows).

    Peaks are from hourly checks, so real highs between checks can be higher."""
    picks = [p for p in r.get("picks", {}).values() if p.get("p")]
    if not picks:
        return ("<b>📊 Track record</b>\nNothing to grade yet. Every coin the radar shows you is logged and "
                "re-checked each hour; results appear here from tomorrow night."), []
    rows = []
    for p in picks:
        peak = (p.get("hi", p["p"]) / p["p"] - 1) * 100
        now_ = (p.get("last", p["p"]) / p["p"] - 1) * 100
        gone = p["ts"] < r["now"] - 6 * 3600 and p.get("lt", 0) < r["now"] - 6 * 3600
        rows.append({**p, "peak": peak, "now": now_, "gone": gone})
    n = len(rows)
    x2 = [x for x in rows if x["peak"] >= 100]
    up = sum(1 for x in rows if x["now"] > 0 and not x["gone"])
    rekt = sum(1 for x in rows if x["now"] <= -50 or x["gone"])
    out = ["<b>📊 Track record</b> (last 7 days, every coin shown to you)",
           f"{n} picks · {len(x2)} hit 2x+ at some point ({len(x2) / n * 100:.0f}%) · {up} up now · {rekt} down 50%+ or gone"]
    for kind in ("early", "narrative", "shortlist"):
        ks = [x for x in rows if x.get("k") == kind]
        if ks:
            k2 = sum(1 for x in ks if x["peak"] >= 100)
            out.append(f"• {KIND_LABEL[kind]}: {len(ks)} picks · {k2} hit 2x · median now {pct(median(x['now'] for x in ks))}")
    d24 = [(x["p24"] / x["p"] - 1) * 100 for x in rows if x.get("p24")]
    if d24:
        out.append(f"After 24h: median {pct(median(d24))} · {sum(1 for v in d24 if v > 0)}/{len(d24)} were up")
    best = [x for x in sorted(rows, key=lambda x: x["peak"], reverse=True)[:3] if x["peak"] > 0]
    if best:
        out.append("Best: " + " · ".join(f"${esc(x['s'])} peak {pct(x['peak'])} (now {pct(x['now'])})" for x in best))
    out.append("Peaks come from hourly checks, so real highs between checks can be higher.")
    return "\n".join(out), rows


def short_usd(x):
    x = num(x)
    if x >= 1e9:
        return f"${x / 1e9:.1f}B"
    if x >= 1e6:
        return f"${x / 1e6:.1f}M"
    if x >= 1e3:
        return f"${x / 1e3:.0f}K"
    return f"${x:.0f}"


def plain_sym(c):
    return f"${esc(c.symbol[:14])}"


def badge(c):
    return "🟢" if c.strong else "🟡"


def safety_line(c):
    """One line: either a clean bill or the single biggest caution."""
    meds = [t for lvl, t in c.flags if lvl == "med"]
    if meds:
        return "⚠️ " + esc(meds[0])
    i, rc = c.info or {}, c.rug or {}
    ok = []
    if i.get("mint") == "no" and i.get("freeze") == "no":
        ok.append("can't mint or freeze")
    if rc and not rc.get("danger") and not rc.get("warn"):
        ok.append("RugCheck clean")
    if i.get("twitter") or i.get("telegram") or i.get("website"):
        ok.append("has socials")
    return "✅ Passed safety checks" + (f": {' · '.join(ok[:2])}" if ok else "")


def pick_stats(c, now):
    """Market cap · move · the single most useful activity fact."""
    bits = [f"{short_usd(c.fdv)} MC" if c.fdv > 0 else "MC n/a"]
    h1 = num(c.chg.get("h1"))
    bits.append(f"{pct(h1)} 1h")
    if c.pick == "swing":
        bits.append(f"{pct(c.chg.get('h24'))} 24h")
    elif c.stage in ("final_stretch", "bonding") and c.grad_pct is not None:
        bits.append(f"{num(c.grad_pct):.0f}% bonded")
    else:
        age = c.age_hours(now)
        if age is not None:
            bits.append(f"{ago(age)} old")
    return " · ".join(bits)


def why(c):
    rs = (c.early_reasons if c.pick == "flip" or not c.reasons else c.reasons)[:2]
    return esc(" · ".join(rs)) if rs else ""


def pick_block(i, c, now):
    label = "quick flip" if c.pick == "flip" else "swing"
    lines = [f"<b>{i}. {badge(c)} {sym(c)}</b> · {label}", pick_stats(c, now)]
    w = why(c)
    if w:
        lines.append(w[0].upper() + w[1:])
    lines.append(safety_line(c))
    lines.append(f"<code>{esc(c.address)}</code>")
    return "\n".join(lines)


def market_line(r):
    metas = [m for m in r["metas"] if m["volume"] >= 250_000]
    bits = []
    hot = [m for m in sorted(metas, key=lambda m: m["h1"], reverse=True) if m["h1"] > 0.5][:2]
    cold = [m for m in sorted(metas, key=lambda m: m["h1"]) if m["h1"] < -0.5][:1]
    bits += [f"{esc(m['name'])} 🔥" for m in hot]
    bits += [f"{esc(m['name'])} 🧊" for m in cold]
    if r.get("sol_price"):
        bits.append(f"SOL {price(r['sol_price'])}" + (f" ({pct(r['sol_change'])})" if r.get("sol_change") is not None else ""))
    return "Market: " + " · ".join(bits) if bits else ""


def narrative_line(r):
    """Only topics with something going on: hot news or coins riding them."""
    out = []
    for t, rows in r["topic_coins"].items():
        n = r["news"].get(t) or {}
        hot = n.get("count", 0) >= 60 or n.get("recent", 0) >= 20
        if not hot and not rows:
            continue
        bits = []
        if hot:
            bits.append(f"in the news ({n['count']}{'+' if n['count'] >= 100 else ''} today)")
        if rows:
            best = rows[0]
            bits.append(f"{len(rows)} coin{'s' if len(rows) != 1 else ''}, top {sym(best)} {short_usd(best.fdv)}")
        out.append(f"🎯 {esc(t)}: " + " · ".join(bits))
    for th in r.get("themes", [])[:1]:
        out.append(f"🧩 New trend: “{esc(th['word'])}” ({th['n']} new coins)")
    return "\n".join(out[:3])


def cap_line(cfg):
    p = cfg["profile"]
    cap = p["monthly_budget_usd"] / p["positions_per_month"] if p.get("positions_per_month") else None
    return (f"Max ${cap:.0f} each" if cap else "Size small") + " · check the chart in Axiom first"


def next_check_text(cfg, now):
    from .schedule import next_times
    nxt = next_times(cfg, now, 1)
    if not nxt:
        return ""
    dt = nxt[0][1]
    hour = dt.strftime("%I").lstrip("0") or "12"
    return f"next check {hour} {dt.strftime('%p')}"


def alert_sections(r, cfg):
    """2-hour alert. Returns sections; the caller sends them silently when there are no picks."""
    now = r["now"]
    picks = r.get("picks_now") or []
    if not picks:
        nc = next_check_text(cfg, now)
        line1 = "🛰 Nothing worth your money right now" + (f" · {nc}" if nc else "")
        extra = [x for x in (market_line(r), narrative_line(r)) if x]
        return ["\n".join([line1] + extra)]
    head = f"🛰 <b>{len(picks)} pick{'s' if len(picks) > 1 else ''}</b> · " + ", ".join(f"{plain_sym(c)} {badge(c)}" for c in picks)
    secs = ["\n".join(x for x in (head, market_line(r)) if x)]
    secs += [pick_block(i, c, now) for i, c in enumerate(picks, 1)]
    tail = [x for x in (narrative_line(r), cap_line(cfg)) if x]
    secs.append("\n".join(tail))
    if r.get("watch"):
        secs.append("Watchlist: " + " · ".join(f"${esc(w['symbol'])} {short_usd(w['fdv'])} ({pct(w['h24'])} 24h)" for w in r["watch"]))
    return secs


def ping_sections(r, pings, cfg):
    """Between alerts: one short block per coin. First line = the notification."""
    now = r["now"]
    secs = []
    for c in pings["early"]:
        c.pick = c.pick or "flip"
        c.strong = c.early >= cfg["picks"]["strong_early_score"]
        lines = [f"⚡ <b>{sym(c)} is starting to run</b> {badge(c)}", pick_stats(c, now)]
        w = why(c)
        if w:
            lines.append(w[0].upper() + w[1:])
        lines += [safety_line(c), f"<code>{esc(c.address)}</code>"]
        secs.append("\n".join(lines))
    for topic, c in pings["narrative"]:
        c.pick = c.pick or "flip"
        lines = [f"🎯 <b>New {esc(topic)} coin: {sym(c)}</b>", pick_stats(c, now), safety_line(c),
                 f"<code>{esc(c.address)}</code>"]
        secs.append("\n".join(lines))
    for t in pings["themes"][:1]:
        secs.append(f"🧩 <b>New trend: “{esc(t['word'])}”</b>\n{t['n']} new coins in a few hours: "
                    + ", ".join(f"${esc(x)}" for x in t["coins"][:3]) + "\nEarly and unchecked. Watch, don't chase.")
    secs.append(cap_line(cfg))
    return secs


def nightly_sections(r, cfg):
    """9pm: how the picks did, and what to watch tomorrow. Short."""
    now = r["now"]
    text, rows = track_record_rows(r)
    week = [x for x in rows]
    today = [x for x in rows if x["ts"] >= now - 24 * 3600]
    if week:
        hits = sum(1 for x in week if x["peak"] >= 100)
        head = f"🌙 <b>Tonight</b> · {hits} of {len(week)} picks hit 2x this week"
    else:
        head = "🌙 <b>Tonight</b> · your track record starts with today's picks"
    secs = [head]
    body = []
    pool, when_ = (today, "Today's") if any(x["peak"] > 0 for x in today) else (week, "This week's")
    if pool and any(x["peak"] > 0 for x in pool):
        best = max(pool, key=lambda x: x["peak"])
        worst = min(pool, key=lambda x: x["now"])
        body.append(f"{when_} best: ${esc(best['s'])} peaked {pct(best['peak'])}" +
                    (f" · worst: ${esc(worst['s'])} {pct(worst['now'])}" if worst is not best and worst["now"] < 0 else ""))
    rates = r.get("kind_rates") or {}
    if len(rates) == 2:
        better = max(rates, key=rates.get)
        body.append(f"Working best: {'quick flips' if better == 'early' else 'swings'} "
                    f"({rates[better] * 100:.0f}% hit 2x) · the radar now leans that way")
    ml = market_line(r)
    if ml:
        body.append(ml)
    if body:
        secs.append("\n".join(body))

    tips = []
    metas = [m for m in r["metas"] if m["volume"] >= 250_000]
    if metas:
        lead = max(metas, key=lambda m: m["h24"])
        if lead["h24"] > 0:
            tips.append(f"{esc(lead['name'])} coins led today ({pct(lead['h24'])})"
                        + (" and are still rising" if lead["h1"] > 0 else ", but cooling now"))
    for t, n in sorted(r.get("news", {}).items(), key=lambda kv: kv[1]["recent"], reverse=True)[:1]:
        if n["recent"] >= 10:
            coins = r["topic_coins"].get(t) or []
            tips.append(f"{esc(t)} is busy in the news" + (f"; {len(coins)} coin(s) on it" if coins else "; no coin on it yet, watch for launches"))
    for th in r.get("themes", [])[:1]:
        tips.append(f"New trend forming: “{esc(th['word'])}”")
    picks = r.get("picks_now") or []
    if picks:
        tips.append("Still worth watching: " + ", ".join(f"{sym(c)} {badge(c)}" for c in picks))
    if r.get("sol_change") is not None and r["sol_change"] <= -5:
        tips.append(f"SOL is down {abs(r['sol_change']):.0f}% today; memecoins usually fall harder")
    if tips:
        secs.append("<b>Tomorrow</b>\n" + "\n".join("• " + t for t in tips[:4]))
    secs.append(cap_line(cfg))
    return secs


def track_record_rows(r):
    return track_record(r)
