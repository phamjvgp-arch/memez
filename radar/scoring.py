"""Filters, red flags and the 0-100 score. Every rule is plain arithmetic you can read and change."""
import math
import re

from .model import num


def passes_filters(c, cfg, now):
    """Does this coin clear the bar for its stage? Returns (ok, why_not)."""
    f = cfg["filters"]
    prof = cfg["profile"]
    if c.address in prof.get("blocklist", []):
        return False, "blocklisted"
    if any(t in prof.get("avoid_types", []) for t in c.types):
        return False, "avoided type"
    if c.stage == "new_pair":
        r = f["new_pairs"]
        return (num(c.tx.get("buyers")) >= r["min_buyers_1h"]), "too few buyers"
    if c.stage == "final_stretch":
        r = f["final_stretch"]
        return (c.trades_h1() >= r["min_trades_1h"]), "too few trades"
    if c.stage == "migrated":
        r = f["migrated"]
        ok = c.liq >= r["min_liquidity_usd"] and num(c.vol.get("h1")) >= r["min_volume_1h_usd"] and c.fdv >= r["min_market_cap_usd"]
        return ok, "below liquidity / volume / market cap minimums"
    if c.stage == "established":
        r = f["established"]
        ok = (c.liq >= r["min_liquidity_usd"] and num(c.vol.get("h24")) >= r["min_volume_24h_usd"]
              and r["min_market_cap_usd"] <= c.fdv <= r["max_market_cap_usd"])
        return ok, "outside liquidity / volume / market cap range"
    return False, "bonding, not in a tracked stage"


def find_flags(c, cfg):
    """Red flags. 'high' = serious, 'med' = caution, 'note' = worth knowing."""
    fl = cfg["flags"]
    out = []
    buys, sells = num(c.tx.get("buys")), num(c.tx.get("sells"))
    on_curve = c.stage in ("new_pair", "final_stretch", "bonding")
    if sells > buys * 1.3 and sells >= 20:
        out.append(("med", "sells outpacing buys"))
    if num(c.chg.get("h1")) >= fl["chasing_1h_pct"]:
        out.append(("med", f"already +{num(c.chg.get('h1')):.0f}% in 1h"))
    dump = fl.get("dump_1h_pct", -30)
    if num(c.chg.get("h1")) <= dump:
        out.append(("med", f"dumping: {num(c.chg.get('h1')):.0f}% in the last hour"))
    elif num(c.chg.get("m15")) <= dump / 2 and c.chg.get("m15") is not None:
        out.append(("med", f"dropping fast: {num(c.chg.get('m15')):.0f}% in 15 min"))
    if not on_curve:
        if c.fdv > 0 and c.liq / c.fdv * 100 < fl["min_liquidity_to_mcap_pct"]:
            out.append(("high", f"thin liquidity ({c.liq / c.fdv * 100:.1f}% of market cap)"))
        if c.liq > 0 and num(c.vol.get("h1")) / c.liq > fl["churn_volume_to_liquidity"]:
            out.append(("med", "volume far above liquidity (possible wash trading)"))
    if c.boosted:
        out.append(("note", "paid DexScreener boost"))
    i = c.info
    if i:
        if i.get("mint") not in (None, "no"):
            out.append(("high", "mint authority not revoked"))
        if i.get("freeze") not in (None, "no"):
            out.append(("high", "freeze authority not revoked"))
        if i.get("honeypot") == "yes":
            out.append(("high", "flagged as honeypot"))
        if not on_curve and i.get("top10") is not None and i["top10"] > fl["top10_holders_max_pct"]:
            out.append(("high", f"top-10 wallets hold {i['top10']:.0f}%"))
        if i.get("dev_pct") is not None and i["dev_pct"] > fl["dev_holding_max_pct"]:
            out.append(("high", f"dev holds {i['dev_pct']:.0f}%"))
        if i.get("holders") is not None and i["holders"] < fl["min_holders"]:
            # The free holder count lags on fast coins. If more wallets bought in the last hour than it
            # reports as holders, the number is stale, so it is not treated as a warning.
            if i["holders"] >= num(c.tx.get("buyers")):
                out.append(("med", f"only {i['holders']} holders"))
        if not (i.get("twitter") or i.get("website") or i.get("telegram")):
            out.append(("med", "no socials listed"))
    rc = c.rug
    if rc:
        for name in rc.get("danger", [])[:2]:
            out.append(("high", f"RugCheck: {name}"))
        for name in rc.get("warn", [])[:1]:
            out.append(("med", f"RugCheck: {name}"))
        if (not on_curve and rc.get("lp_locked") is not None and rc["lp_locked"] < fl.get("min_lp_locked_pct", 0)):
            out.append(("med", f"only {rc['lp_locked']:.0f}% of liquidity locked"))
    return out


def holders_lagging(c):
    i = c.info or {}
    return i.get("holders") is not None and i["holders"] < num(c.tx.get("buyers"))


def score(c, cfg, now):
    """0-100 = momentum (40) + staying power (30) + safety (30). Sets c.score, c.reasons, c.flags."""
    reasons = []
    liq = max(c.liq, 1.0)
    vol1 = num(c.vol.get("h1"))
    buys, sells, buyers = num(c.tx.get("buys")), num(c.tx.get("sells")), num(c.tx.get("buyers"))
    h1, h6, h24 = num(c.chg.get("h1")), num(c.chg.get("h6")), num(c.chg.get("h24"))
    chase = cfg["flags"]["chasing_1h_pct"]

    # Momentum, 40 points
    turnover = vol1 / liq
    m = min(turnover, 1.0) * 12
    m += min(buyers / 150.0, 1.0) * 10
    buy_share = buys / (buys + sells) if (buys + sells) > 0 else 0.5
    m += min(max((buy_share - 0.5) / 0.15, 0.0), 1.0) * 8
    m += 2 if h1 >= chase else min(max(h1, 0.0) / 60.0, 1.0) * 6
    m += min(max(h6, 0.0) / 100.0, 1.0) * 4
    dump = cfg["flags"].get("dump_1h_pct", -30)
    if h1 <= dump:
        m -= 15          # heavy trading during a crash looks like momentum; it is not
    elif h1 <= dump / 2:
        m -= 6
    if turnover >= 0.5:
        reasons.append("heavy trading")
    if buyers >= 75:
        reasons.append(f"{int(buyers)} buyers in the last hour")
    if buy_share >= 0.58 and (buys + sells) >= 30:
        reasons.append("mostly buys")

    # Staying power, 30 points
    s = min(max((math.log10(liq) - 4.0) / 1.5, 0.0), 1.0) * 12      # $10K -> 0, ~$316K -> full
    s += min(c.persistence, 6) / 6.0 * 10
    s += 4 if h24 >= 0 else (2 if h24 > -30 else 0)
    age = c.age_hours(now)
    if age is not None and (c.stage == "established" or age >= 3):
        s += 4
    if c.persistence >= 3:
        reasons.insert(0, f"strong for {c.persistence}h straight")
    if c.stage == "migrated" and age is not None and age >= 3 and h6 >= 0:
        reasons.insert(0, f"held up {age:.0f}h after launch")

    # Safety, 30 points (20 when the deep check was not run, since it is unknown)
    c.flags = find_flags(c, cfg)
    base = 30 if c.info else 20
    pen = sum(10 if lvl == "high" else 5 if lvl == "med" else 0 for lvl, _ in c.flags)
    safety = max(base - pen, 0)

    total = m + s + safety
    if any(t in cfg["profile"].get("favorite_types", []) for t in c.types):
        total += 5
        reasons.insert(0, "one of your favorite types")
    c.score = int(round(max(0, min(100, total))))
    c.reasons = reasons[:2]
    return c.score


def _window(c, w):
    return c.txw.get(w) or {}


def early_eligible(c, cfg):
    e = cfg["early"]
    if not (e["min_mcap_usd"] <= c.fdv <= e["max_mcap_usd"]):
        return False
    if c.stage not in ("final_stretch", "bonding", "migrated", "established"):
        return False
    on_curve = c.stage in ("final_stretch", "bonding")
    if not on_curve and c.liq < e["min_liquidity_usd"]:
        return False
    return num(c.tx.get("buyers")) >= e["min_buyers_1h"] or c.trades_h1() >= e["min_buyers_1h"] * 2


def early_score(c, cfg, now, hot_words=()):
    """0-100 for coins under the early market-cap cap: is it *starting* to run, and is it reasonably clean?

    demand 30 + acceleration 30 + story 15 + safety 25, minus a penalty if it is crashing.
    Sets c.early and c.early_reasons.
    """
    reasons = []
    buys, sells = num(c.tx.get("buys")), num(c.tx.get("sells"))
    buyers = num(c.tx.get("buyers")) or (buys * 0.6)          # DexScreener search has no unique-buyer count
    h1, m15 = num(c.chg.get("h1")), num(c.chg.get("m15"), None) if c.chg.get("m15") is not None else None
    vol1 = num(c.vol.get("h1"))

    # Demand, 30
    d = min(buyers / 250.0, 1.0) * 15
    share = buys / (buys + sells) if buys + sells else 0.5
    d += min(max((share - 0.5) / 0.2, 0.0), 1.0) * 10
    if share >= 0.65 and buys + sells >= 50:
        reasons.append("mostly buys")
    d += min(vol1 / max(c.liq, 1.0), 1.0) * 5

    # Acceleration, 30: is the last 15 minutes busier than the hour's average pace?
    a = 0.0
    b15 = num(_window(c, "m15").get("buyers"))
    if b15 and buyers:
        pace = b15 * 4 / buyers                     # 1.0 = steady, 2.0 = twice the hour's pace
        a += min(max((pace - 0.8) / 0.8, 0.0), 1.0) * 12
        if pace >= 1.4:
            reasons.append("buyers picking up fast")
    v15 = num(c.vol.get("m15"))
    if v15 and vol1:
        a += min(max((v15 * 4 / vol1 - 0.8) / 0.8, 0.0), 1.0) * 10
    if c.prev_fdv and c.prev_fdv > 0 and c.fdv > 0:
        growth = c.fdv / c.prev_fdv
        a += min(max((growth - 1.0) / 1.0, 0.0), 1.0) * 8
        if growth >= 1.5:
            reasons.insert(0, f"MC up {growth:.1f}x in the last hour")
    elif 0 < h1 < cfg["flags"]["chasing_1h_pct"]:
        a += min(h1 / 50.0, 1.0) * 6

    # Story, 15
    story = 0
    if c.topics:
        story += 10
        reasons.insert(0, f"fits your {c.topics[0]} watch")
    words = set(re.findall(r"[a-z0-9]+", f"{c.name} {c.symbol}".lower()))
    hot = sorted(words & set(hot_words))
    if hot:
        story += 5
        reasons.append(f"part of the new “{hot[0]}” trend")
    if c.boosted:
        story -= 3

    # Safety, 25 (15 when the deep check has not run yet, since it is unknown)
    c.flags = find_flags(c, cfg)
    base = 25 if (c.info or c.rug) else 15
    pen = sum(12 if lvl == "high" else 5 if lvl == "med" else 0 for lvl, _ in c.flags)
    safety = max(base - pen, 0)

    total = d + a + story + safety
    dump = cfg["flags"].get("dump_1h_pct", -30)
    if h1 <= dump:
        total -= 20
    if m15 is not None and m15 <= dump / 2:
        total -= 10
    c.early = int(round(max(0, min(100, total))))
    c.early_reasons = reasons[:3]
    return c.early
