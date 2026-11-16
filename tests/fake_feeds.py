"""Fake GeckoTerminal / DexScreener responses, shaped exactly like the live ones (checked 2026-11-15)."""
from datetime import datetime, timezone

from radar.http import FetchError

NOW = datetime(2026, 11, 16, 19, 7, tzinfo=timezone.utc).timestamp()   # Mon 2:07 PM New York (EST)
WSOL = "So11111111111111111111111111111111111111112"
SOL_PRICE = 72.13


def iso(hours_ago):
    return datetime.fromtimestamp(NOW - hours_ago * 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


#        symbol   name              dex         age_h  fdv      liq     h1    h6    h24   vol_h1  vol_h24  buys sells buyers grad
COINS = [
    ("NEWA",  "New Kitty",        "pump-fun",  0.33,  6000,    4000,   40,   40,   40,   3000,   3000,    60,  20,   48,   30.0),
    ("NEWB",  "Quiet One",        "pump-fun",  0.15,  2500,    1800,   5,    5,    5,    200,    200,     6,   2,    5,    4.0),
    ("FSTR",  "Final Doge",       "pump-fun",  3,     27000,   9000,   25,   90,   300,  20000,  60000,   90,  50,   70,   92.0),
    ("FSLOW", "Slow Finisher",    "pump-fun",  9,     24000,   8500,   1,    3,    10,   300,    9000,    6,   4,    5,    80.0),
    ("DEADC", "Finished Curve",   "pump-fun",  8,     500000,  0,      0,    0,    0,    0,      0,       0,   0,    0,    100.0),
    ("OLDB",  "Stuck Bonding",    "pump-fun",  10,    7000,    4500,   -2,   -5,   -20,  400,    5000,    12,  14,   9,    40.0),
    ("MIGA",  "Agent Cat AI",     "pumpswap",  6,     420000,  58000,  34,   120,  260,  95000,  900000,  210, 160,  180,  None),
    ("MIGB",  "Whale Bag",        "pumpswap",  20,    90000,   20000,  8,    -10,  40,   6000,   150000,  40,  35,   30,   None),
    ("MIGC",  "Tiny Pool",        "pumpswap",  2,     35000,   9000,   12,   12,   12,   7000,   20000,   50,  30,   35,   None),
    ("RUG",   "Totally Safe",     "pumpswap",  5,     5000000, 30000,  60,   200,  400,  50000,  700000,  150, 90,   100,  None),
    ("ESTA",  "Trump Frog",       "raydium",   480,   12000000, 400000, 6,   18,   45,   180000, 2000000, 300, 220,  240,  None),
    ("BIG",   "Mega Cap",         "raydium",   9000,  5e9,     9e6,    1,    2,    3,    500000, 9e6,     500, 480,  400,  None),
    ("SOL",   "Wrapped SOL",      "orca",      20000, 4e10,    5e7,    0.2,  1,    -1.2, 2e6,    9e7,     900, 900,  700,  None),
    ("<B&D>", "Bad <b>Name</b>",  "pumpswap",  4,     200000,  40000,  20,   50,   80,   45000,  300000,  120, 80,   95,   None),
]
ADDR = {c[0]: (c[0].replace("<", "x").replace(">", "x").replace("&", "x") + "Token1111111111111111111111111pump") for c in COINS}
ADDR["SOL"] = WSOL
BY_ADDR = {ADDR[c[0]]: c for c in COINS}


def pool(c):
    sym, name, dex, age, fdv, liq, h1, h6, h24, v1, v24, buys, sells, buyers, grad = c
    is_sol = sym == "SOL"
    return {
        "id": f"solana_{sym}Pool", "type": "pool",
        "attributes": {
            "base_token_price_usd": str(fdv / 1e9), "quote_token_price_usd": "1.0" if is_sol else str(SOL_PRICE),
            "address": f"{sym}Pool", "name": f"{sym} / {'USDC' if is_sol else 'SOL'}", "pool_created_at": iso(age),
            "fdv_usd": str(fdv), "market_cap_usd": None,
            "price_change_percentage": {"m5": "0.5", "m15": "1", "m30": "2", "h1": str(h1), "h6": str(h6), "h24": str(h24)},
            "transactions": {"m5": {"buys": 1, "sells": 1, "buyers": 1, "sellers": 1},
                             "h1": {"buys": buys, "sells": sells, "buyers": buyers, "sellers": int(sells * 0.8)}},
            "volume_usd": {"m5": "10", "h1": str(v1), "h6": str(v1 * 3), "h24": str(v24)},
            "reserve_in_usd": str(liq),
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{ADDR[sym]}", "type": "token"}},
            "quote_token": {"data": {"id": "solana_USDC" if is_sol else f"solana_{WSOL}", "type": "token"}},
            "dex": {"data": {"id": dex, "type": "dex"}},
        },
    }


def pools(symbols):
    cs = [c for c in COINS if c[0] in symbols]
    return {"data": [pool(c) for c in cs],
            "included": [{"id": f"solana_{ADDR[c[0]]}", "type": "token",
                          "attributes": {"address": ADDR[c[0]], "name": c[1], "symbol": c[0], "decimals": 6}} for c in cs]}


INFO = {
    "MIGA": dict(top=31.0, holders=1204, mint="no", freeze="no", dev="1.9", tw="agentcat"),
    "MIGB": dict(top=72.0, holders=90, mint="no", freeze="no", dev="14.0", tw=None),
    "RUG": dict(top=55.0, holders=400, mint="yes", freeze="yes", dev="2.0", tw="safe"),
    "ESTA": dict(top=22.0, holders=18000, mint="no", freeze="no", dev="0.0", tw="trumpfrog"),
    "FSTR": dict(top=88.0, holders=260, mint="no", freeze="no", dev="3.0", tw="finaldoge"),
    "<B&D>": dict(top=30.0, holders=700, mint="no", freeze="no", dev="1.0", tw="bd"),
}


def fetch(url):
    if "geckoterminal" in url:
        if "trending_pools" in url:
            return pools({"MIGA", "ESTA", "RUG", "SOL", "FSTR"}) if "duration=1h" in url else pools({"ESTA", "BIG", "MIGB", "<B&D>"})
        if "new_pools" in url:
            return pools({"NEWA", "NEWB", "MIGC"}) if "page=1" in url else pools({"OLDB"})
        if "/dexes/pump-fun/" in url:
            return pools({"FSTR", "FSLOW", "DEADC", "NEWA"}) if "page=1" in url else pools({"OLDB"})
        if "/dexes/pumpswap/" in url:
            return pools({"MIGA", "MIGB", "MIGC", "RUG", "<B&D>"})
        if "/tokens/multi/" in url:
            addrs = url.split("/tokens/multi/")[1].split("?")[0].split(",")
            data = []
            for a in addrs:
                c = BY_ADDR.get(a)
                if c and c[14] is not None:
                    done = c[14] >= 100
                    data.append({"id": f"solana_{a}", "type": "token", "attributes": {"address": a, "launchpad_details": {
                        "graduation_percentage": c[14], "completed": done, "completed_at": iso(1) if done else None,
                        "migrated_destination_pool_address": None}}})
            return {"data": data}
        if url.endswith("/info"):
            a = url.split("/tokens/")[1].split("/")[0]
            sym = BY_ADDR[a][0]
            i = INFO.get(sym)
            if not i:
                raise FetchError("info -> HTTP 404")
            return {"data": {"attributes": {
                "address": a, "twitter_handle": i["tw"], "websites": [], "telegram_handle": None,
                "gt_score": 43.2, "holders": {"count": i["holders"], "distribution_percentage": {"top_10": str(i["top"]), "rest": "1"}},
                "mint_authority": i["mint"], "freeze_authority": i["freeze"], "is_honeypot": "unknown",
                "developer_holding_percentage": i["dev"], "launchpad_details": None}}}
    if "dexscreener" in url:
        if "/metas/trending" in url:
            mk = lambda n, e, v, h1, h24, k: {"name": n, "slug": n.lower().replace(" ", "-"), "icon": {"type": "emoji", "value": e},
                                             "marketCap": v * 20, "liquidity": v, "volume": v, "tokenCount": k,
                                             "marketCapChange": {"m5": 0, "h1": h1, "h6": h1 * 2, "h24": h24}}
            return [mk("Cat", "🐈", 15.6e6, 1.14, 4.78, 102), mk("AI", "🤖", 9e6, 3.2, 12.5, 80), mk("Dog", "🐕", 7e6, -0.4, -2.1, 95),
                    mk("Trump", "🇺🇸", 3e6, -2.5, -9.0, 40), mk("Tiny Meta", "🫥", 1000, 50, 90, 2)]
        if "/metas/meta/" in url:
            slug = url.rsplit("/", 1)[1]
            members = {"cat": ["MIGA"], "ai": ["MIGA"], "trump": ["ESTA"]}.get(slug, [])
            return {"name": slug.title(), "slug": slug, "pairs": [{"chainId": "solana", "baseToken": {"address": ADDR[s], "symbol": s}} for s in members]
                    + [{"chainId": "base", "baseToken": {"address": "0xabc", "symbol": "BASECAT"}}]}
        if "/token-boosts/top" in url:
            return [{"chainId": "solana", "tokenAddress": ADDR["MIGB"], "totalAmount": 500}, {"chainId": "bsc", "tokenAddress": "0x1", "totalAmount": 9}]
        if "/tokens/v1/solana/" in url:
            out = []
            for a in url.rsplit("/", 1)[1].split(","):
                c = BY_ADDR.get(a)
                if c and c[5] > 0:
                    out.append({"chainId": "solana", "baseToken": {"address": a, "symbol": c[0]}, "priceUsd": str(SOL_PRICE if c[0] == "SOL" else c[4] / 1e9),
                                "liquidity": {"usd": c[5]}, "fdv": c[4], "marketCap": c[4], "priceChange": {"h24": c[8]}})
            return out
    raise FetchError(f"unexpected url {url}")


def down(url):
    raise FetchError(f"{url.split('?')[0]} -> HTTP 403")


def junk(url):
    """Malformed but valid JSON, to check nothing crashes."""
    if "dexscreener" in url:
        return {"unexpected": True}
    return {"data": [{"id": None, "attributes": None, "relationships": None},
                     {"id": "solana_x", "attributes": {"name": None, "reserve_in_usd": "abc", "transactions": None,
                                                         "price_change_percentage": None, "volume_usd": None},
                      "relationships": {"base_token": {"data": {"id": "solana_JunkToken"}}, "dex": {"data": None}}}]}
