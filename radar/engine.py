"""One run: fetch -> classify -> filter -> score -> build the report data."""
import tomllib
from statistics import median

from . import state as S
from .model import classify, tag_types, num
from .scoring import passes_filters, score

SHORTLIST_STAGES = ("final_stretch", "migrated", "established")


def load_config(path="config.toml"):
    with open(path, "rb") as f:
        return tomllib.load(f)


def screen(cfg, st, feeds, now, deep):
    """Returns the dict the report module formats. `deep` adds holder checks and extra lists."""
    coins, ok_lists, total_lists = feeds.pool_lists(deep)
    sols = [c.sol_price for c in coins.values() if c.sol_price]
    sol_from_pools = median(sols) if sols else None
    for c in coins.values():
        c.sol_price = c.sol_price or sol_from_pools

    # Bonding progress for coins still on a launchpad curve
    bonding_dexes = cfg["advanced"]["bonding_dexes"]
    on_curve = sorted((c for c in coins.values() if c.dex in bonding_dexes and c.liq >= 500),
                      key=lambda c: c.trades_h1(), reverse=True)
    details = feeds.launchpad_details([c.address for c in on_curve]) if on_curve else {}
    for addr, (pct, done) in details.items():
        if addr in coins:
            if pct is not None:
                coins[addr].grad_pct = pct
            if done:
                coins[addr].completed_at = done

    tracked = []
    for c in coins.values():
        if classify(c, cfg, now):
            tag_types(c, cfg)
            c.persistence = S.persistence(st, c.address, now) + 1
            tracked.append(c)

    metas = feeds.metas()
    if deep:
        top_slugs = [m["slug"] for m in sorted(metas, key=lambda m: m["volume"], reverse=True)[:8] if m["slug"]]
        members = feeds.meta_members(top_slugs)
        boosts = feeds.boosts()
        for c in tracked:
            for t in members.get(c.address, []):
                if t not in c.types:
                    c.types = [x for x in c.types if x != "other"] + [t]
            c.boosted = boosts.get(c.address, 0.0)

    # Filter and score
    cands = []
    for c in tracked:
        if c.stage in SHORTLIST_STAGES and passes_filters(c, cfg, now)[0]:
            score(c, cfg, now)
            cands.append(c)
    cands.sort(key=lambda c: c.score, reverse=True)
    sl = cfg["shortlist"]
    if deep:
        checked = cands[:sl["info_lookups"]]
        for c in checked:
            c.info = feeds.token_info(c.address)
            score(c, cfg, now)
        checked.sort(key=lambda c: c.score, reverse=True)
        pool = checked
    else:
        pool = cands
    strict = sl.get("exclude_serious_flags", True)
    shortlist = [c for c in pool if c.score >= sl["min_score"]
                 and not (strict and any(lvl == "high" for lvl, _ in c.flags))][:sl["size"]]
    short_ids = {c.address for c in shortlist}

    boards = {}
    for stage in SHORTLIST_STAGES:
        boards[stage] = [c for c in cands if c.stage == stage and c.address not in short_ids][:3]
    fresh = [c for c in tracked if c.stage == "new_pair"]
    fresh_active = sorted((c for c in fresh if passes_filters(c, cfg, now)[0]),
                          key=lambda c: num(c.tx.get("buyers")), reverse=True)

    radar = [c for c in tracked if c.address in short_ids or c in cands or "trending_1h" in c.sources]
    sol_price, sol_change = (feeds.sol() if deep else (None, None))
    return {
        "now": now, "tracked": tracked, "cands": cands, "shortlist": shortlist, "boards": boards,
        "new_pairs": fresh_active[:3], "new_pairs_active": fresh_active, "new_pair_count": len(fresh),
        "metas": metas, "radar": radar, "sol_price": sol_price or sol_from_pools, "sol_change": sol_change,
        "coins": coins, "lists_ok": ok_lists, "lists_total": total_lists, "errors": feeds.errors(),
    }


def add_dropped(r, st, cfg):
    """Coins on the previous alert's shortlist that are not on this one."""
    prev = S.last_alert_snapshot(st, r["now"])
    r["dropped"] = []
    if not prev:
        return
    cur_short = {c.address for c in r["shortlist"]}
    cand_ids = {c.address for c in r["cands"]}
    rows = []
    for addr, rec in prev["coins"].items():
        if not rec.get("sh") or addr in cur_short:
            continue
        c = r["coins"].get(addr)
        if c is None:
            rows.append({"symbol": rec["s"], "why": "off every trending list", "change": None})
        else:
            why = "outscored by stronger coins" if addr in cand_ids else "no longer clears your filters"
            ch = (c.price / rec["p"] - 1) * 100 if rec.get("p") else None
            rows.append({"symbol": rec["s"], "why": why, "change": ch})
    rows.sort(key=lambda d: (d["change"] is None, d["change"] or 0))
    r["dropped"] = rows[:4]


def add_watchlist(r, feeds, cfg):
    wl = cfg["profile"].get("watchlist") or []
    r["watch"] = []
    if wl:
        prices = feeds.reprice(wl)
        r["watch"] = [dict(prices[a], address=a) for a in wl if a in prices]


def add_nightly(r, st, feeds, cfg):
    """Extra data for the nightly overview: how flagged coins did, and migration survival."""
    now = r["now"]
    flagged = {a: rec for a, rec in st["flagged"].items() if rec["ts"] >= now - 24 * 3600}
    # most-flagged first, capped so the re-pricing stays within a few calls
    keep = sorted(flagged.items(), key=lambda kv: (kv[1].get("n", 1), kv[1].get("sc", 0)), reverse=True)[:90]
    r["flagged_24h"] = dict(keep)
    r["reprices"] = feeds.reprice(list(r["flagged_24h"])) if keep else {}
    seen = {}
    for s in st["snapshots"]:
        if s["ts"] >= now - 24 * 3600:
            for addr, rec in s["coins"].items():
                if rec.get("st") == "migrated":
                    seen[addr] = rec
    min_liq = cfg["filters"]["migrated"]["min_liquidity_usd"]
    r["migrated_seen"] = len(seen)
    r["migrated_alive"] = sum(1 for a in seen if a in r["coins"] and r["coins"][a].liq >= min_liq)
