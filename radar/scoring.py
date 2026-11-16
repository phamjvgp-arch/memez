"""Filters, red flags and the 0-100 score. Every rule is plain arithmetic you can read and change."""
import math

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
            out.append(("med", f"only {i['holders']} holders"))
        if not (i.get("twitter") or i.get("website") or i.get("telegram")):
            out.append(("med", "no socials listed"))
    return out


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
    if turnover >= 0.5:
        reasons.append(f"1h volume is {turnover:.1f}x its liquidity")
    if buyers >= 75:
        reasons.append(f"{int(buyers)} unique buyers in 1h")
    if buy_share >= 0.58 and (buys + sells) >= 30:
        reasons.append(f"{buy_share * 100:.0f}% of 1h trades are buys")

    # Staying power, 30 points
    s = min(max((math.log10(liq) - 4.0) / 1.5, 0.0), 1.0) * 12      # $10K -> 0, ~$316K -> full
    s += min(c.persistence, 6) / 6.0 * 10
    s += 4 if h24 >= 0 else (2 if h24 > -30 else 0)
    age = c.age_hours(now)
    if age is not None and (c.stage == "established" or age >= 3):
        s += 4
    if c.persistence >= 3:
        reasons.append(f"on the radar {c.persistence} runs in a row")
    if c.stage == "migrated" and age is not None and age >= 3 and h6 >= 0:
        reasons.append(f"holding up {age:.0f}h after migrating")

    # Safety, 30 points (20 when the deep check was not run, since it is unknown)
    c.flags = find_flags(c, cfg)
    base = 30 if c.info else 20
    pen = sum(10 if lvl == "high" else 5 if lvl == "med" else 0 for lvl, _ in c.flags)
    safety = max(base - pen, 0)

    total = m + s + safety
    if any(t in cfg["profile"].get("favorite_types", []) for t in c.types):
        total += 5
        reasons.append("one of your favorite types")
    c.score = int(round(max(0, min(100, total))))
    c.reasons = reasons[:2]
    return c.score
