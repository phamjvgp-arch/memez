"""Public market feeds. No keys, no accounts, read-only.

GeckoTerminal: trending pools, new pools, launchpad (bonding) pools, graduation %, holder data.
DexScreener:   trending coin categories ("metas"), paid boosts, quick re-pricing.
"""
from .http import Http
from .model import Coin, num, parse_ts

GT = "https://api.geckoterminal.com/api/v2/networks/solana"
DS = "https://api.dexscreener.com"
WSOL = "So11111111111111111111111111111111111111112"


def _strip(token_id):
    return token_id.split("_", 1)[1] if "_" in token_id else token_id


def _rel_id(rel, key):
    return (((rel or {}).get(key) or {}).get("data") or {}).get("id", "") or ""


def parse_pools(payload, tag):
    """GeckoTerminal pool list -> [Coin]."""
    if not isinstance(payload, dict):
        return []
    tokens = {i.get("id"): (i.get("attributes") or {}) for i in (payload.get("included") or []) if i.get("type") == "token"}
    coins = []
    for d in payload.get("data") or []:
        a = d.get("attributes") or {}
        rel = d.get("relationships") or {}
        base_id, quote_id = _rel_id(rel, "base_token"), _rel_id(rel, "quote_token")
        addr = _strip(base_id)
        if not addr:
            continue
        tok = tokens.get(base_id, {})
        pair_name = a.get("name") or ""
        tx = ((a.get("transactions") or {}).get("h1")) or {}
        c = Coin(
            address=addr,
            symbol=(tok.get("symbol") or pair_name.split(" / ")[0] or "?").strip(),
            name=(tok.get("name") or pair_name.split(" / ")[0] or "").strip(),
            pool=a.get("address") or _strip(d.get("id", "")),
            dex=_rel_id(rel, "dex"),
            price=num(a.get("base_token_price_usd")),
            fdv=num(a.get("market_cap_usd")) or num(a.get("fdv_usd")),
            liq=num(a.get("reserve_in_usd")),
            chg={k: num(v) for k, v in (a.get("price_change_percentage") or {}).items()},
            vol={k: num(v) for k, v in (a.get("volume_usd") or {}).items()},
            tx={k: int(num(v)) for k, v in tx.items()},
            created=parse_ts(a.get("pool_created_at")),
            sol_price=num(a.get("quote_token_price_usd")) or None if _strip(quote_id) == WSOL else None,
        )
        c.sources.add(tag)
        coins.append(c)
    return coins


def merge(coins):
    """One record per token: keep the pool with the most liquidity, remember every list it was on."""
    best = {}
    for c in coins:
        cur = best.get(c.address)
        if cur is None:
            best[c.address] = c
        else:
            keep, other = (c, cur) if c.liq > cur.liq else (cur, c)
            keep.sources |= other.sources
            best[c.address] = keep
    return best


class Feeds:
    def __init__(self, gt_http=None, ds_http=None):
        self.gt = gt_http or Http(min_interval=2.2)   # GeckoTerminal allows 30 calls a minute
        self.ds = ds_http or Http(min_interval=0.3)

    # ---- GeckoTerminal ----------------------------------------------------
    def pool_lists(self, deep):
        """Fetch every list we screen from. `deep` adds the slower extra lists."""
        plan = [
            ("trending_1h", f"{GT}/trending_pools?include=base_token&duration=1h"),
            ("new", f"{GT}/new_pools?include=base_token&page=1"),
            ("bonding_active", f"{GT}/dexes/pump-fun/pools?sort=h24_tx_count_desc&include=base_token&page=1"),
            ("amm_active", f"{GT}/dexes/pumpswap/pools?sort=h24_tx_count_desc&include=base_token&page=1"),
        ]
        if deep:
            plan += [
                ("trending_24h", f"{GT}/trending_pools?include=base_token&duration=24h"),
                ("new", f"{GT}/new_pools?include=base_token&page=2"),
                ("bonding_active", f"{GT}/dexes/pump-fun/pools?sort=h24_tx_count_desc&include=base_token&page=2"),
            ]
        coins, ok = [], 0
        for tag, url in plan:
            payload = self.gt.try_json(url)
            if payload is not None:
                ok += 1
                coins += parse_pools(payload, tag)
        return merge(coins), ok, len(plan)

    def launchpad_details(self, addresses):
        """{address: (graduation %, completed_at epoch)} for up to 60 tokens (30 per call)."""
        out = {}
        addresses = list(addresses)[:60]
        for i in range(0, len(addresses), 30):
            chunk = addresses[i:i + 30]
            payload = self.gt.try_json(f"{GT}/tokens/multi/{','.join(chunk)}")
            for d in (payload or {}).get("data") or []:
                a = d.get("attributes") or {}
                lp = a.get("launchpad_details") or {}
                if a.get("address") and lp:
                    pct = lp.get("graduation_percentage")
                    out[a["address"]] = (None if pct is None else num(pct), parse_ts(lp.get("completed_at")) if lp.get("completed") else None)
        return out

    def token_info(self, address):
        """Holder spread, authorities, dev holding, socials. None if unavailable."""
        payload = self.gt.try_json(f"{GT}/tokens/{address}/info")
        a = ((payload or {}).get("data") or {}).get("attributes")
        if not a:
            return None
        holders = a.get("holders") or {}
        dist = holders.get("distribution_percentage") or {}
        lp = a.get("launchpad_details") or {}
        return {
            "holders": int(num(holders.get("count"))) if holders.get("count") is not None else None,
            "top10": num(dist.get("top_10"), None) if dist.get("top_10") is not None else None,
            "mint": a.get("mint_authority"),
            "freeze": a.get("freeze_authority"),
            "honeypot": a.get("is_honeypot"),
            "dev_pct": num(a.get("developer_holding_percentage"), None) if a.get("developer_holding_percentage") is not None else None,
            "gt_score": num(a.get("gt_score"), None) if a.get("gt_score") is not None else None,
            "twitter": a.get("twitter_handle"),
            "website": (a.get("websites") or [None])[0],
            "telegram": a.get("telegram_handle"),
            "grad_pct": lp.get("graduation_percentage"),
        }

    # ---- DexScreener ------------------------------------------------------
    def metas(self):
        """Trending coin categories across DexScreener, e.g. Cat / Dog / AI."""
        payload = self.ds.try_json(f"{DS}/metas/trending/v1")
        out = []
        for m in payload if isinstance(payload, list) else []:
            ch = m.get("marketCapChange") or {}
            out.append({
                "slug": m.get("slug") or "",
                "name": m.get("name") or m.get("slug") or "?",
                "emoji": ((m.get("icon") or {}).get("value") if (m.get("icon") or {}).get("type") == "emoji" else "") or "",
                "volume": num(m.get("volume")),
                "mcap": num(m.get("marketCap")),
                "tokens": int(num(m.get("tokenCount"))),
                "h1": num(ch.get("h1")), "h6": num(ch.get("h6")), "h24": num(ch.get("h24")),
            })
        return out

    def meta_members(self, slugs):
        """{solana token address: [category names]} for the given categories."""
        out = {}
        for slug in slugs:
            payload = self.ds.try_json(f"{DS}/metas/meta/v1/{slug}")
            if not isinstance(payload, dict):
                continue
            name = (payload.get("name") or slug).lower()
            for p in payload.get("pairs") or []:
                if p.get("chainId") == "solana":
                    addr = (p.get("baseToken") or {}).get("address")
                    if addr:
                        out.setdefault(addr, [])
                        if name not in out[addr]:
                            out[addr].append(name)
        return out

    def boosts(self):
        """{solana token address: boost amount}. A boost is a paid promotion, not a quality signal."""
        payload = self.ds.try_json(f"{DS}/token-boosts/top/v1")
        return {b.get("tokenAddress"): num(b.get("totalAmount")) for b in (payload if isinstance(payload, list) else [])
                if b.get("chainId") == "solana" and b.get("tokenAddress")}

    def reprice(self, addresses):
        """{address: {price, liq, fdv, h24}} using each token's deepest pool."""
        out = {}
        addresses = list(dict.fromkeys(addresses))
        for i in range(0, len(addresses), 30):
            payload = self.ds.try_json(f"{DS}/tokens/v1/solana/{','.join(addresses[i:i + 30])}")
            for p in payload if isinstance(payload, list) else []:
                addr = (p.get("baseToken") or {}).get("address")
                liq = num((p.get("liquidity") or {}).get("usd"))
                if not addr:
                    continue
                if addr not in out or liq > out[addr]["liq"]:
                    out[addr] = {
                        "price": num(p.get("priceUsd")), "liq": liq,
                        "fdv": num(p.get("marketCap")) or num(p.get("fdv")),
                        "h24": num((p.get("priceChange") or {}).get("h24")),
                        "symbol": (p.get("baseToken") or {}).get("symbol") or "?",
                    }
        return out

    def sol(self):
        """(SOL price, 24h % change) or (None, None)."""
        r = self.reprice([WSOL]).get(WSOL)
        return (r["price"], r["h24"]) if r else (None, None)

    def errors(self):
        return self.gt.errors + self.ds.errors
