"""One run: fetch -> classify -> filter -> score -> build the report data."""
import tomllib
from statistics import median

from . import state as S
from .model import classify, keyword_hit, num, tag_topics, tag_types, words_of
from .scoring import early_eligible, early_score, passes_filters, score

SHORTLIST_STAGES = ("final_stretch", "migrated", "established")
FRESH_STAGES = ("new_pair", "bonding", "final_stretch", "migrated")
STOPWORDS = {
    "the", "coin", "token", "sol", "solana", "pump", "fun", "official", "new", "and", "for", "you", "with", "just",
    "this", "that", "not", "are", "its", "was", "but", "all", "get", "has", "who", "why", "how", "what", "one", "two",
    "inu", "meme", "memes", "cto", "bonk", "dev", "ceo", "lol", "usd", "big", "little", "baby", "mini", "super", "real",
}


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

    # Your narratives: search every topic's keywords so matching coins are found at any market cap
    nar = cfg.get("narratives") or {}
    searches = 0
    for topic, keys in (nar.get("topics") or {}).items():
        for q in keys[: nar.get("searches_per_topic", 2)]:
            if searches >= nar.get("max_searches", 12):
                break
            searches += 1
            for c in feeds.search(q, f"search:{topic}"):
                if c.address in coins or not keyword_hit(c.name, c.symbol, keys):
                    continue
                if c.fdv > nar.get("max_mcap_usd", 50_000_000) or (num(c.vol.get("h24")) < 1000 and c.trades_h1() < 5):
                    continue
                c.sol_price = sol_from_pools
                coins[c.address] = c

    tracked = []
    for c in coins.values():
        if classify(c, cfg, now):
            tag_types(c, cfg)
            tag_topics(c, cfg)
            c.persistence = S.persistence(st, c.address, now) + 1
            c.prev_fdv = S.prev_fdv(st, c.address)
            tracked.append(c)

    themes = find_themes(st, tracked, cfg, now)
    hot_words = {t["word"] for t in themes}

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
        for n, c in enumerate(checked):
            c.info = feeds.token_info(c.address)
            if n < sl.get("rugcheck_lookups", 5):
                c.rug = feeds.rugcheck(c.address)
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

    # Early runners: small coins that look like they are starting to move
    early = find_early(tracked, cfg, now, hot_words, feeds, short_ids)

    # Narrative boards and news
    topic_coins = {}
    for topic in (nar.get("topics") or {}):
        rows = [c for c in tracked if topic in c.topics and c.fdv > 0 and (c.liq >= 3000 or c.stage in ("final_stretch", "bonding", "new_pair"))]
        rows.sort(key=lambda c: (num(c.vol.get("h1")), num(c.vol.get("h24"))), reverse=True)
        topic_coins[topic] = rows
    news = {}
    if deep and nar.get("news", True):
        for topic in list(nar.get("topics") or {})[: nar.get("max_news_topics", 8)]:
            n = feeds.news(topic, now)
            if n:
                news[topic] = n

    radar = [c for c in tracked if c.address in short_ids or c in cands or "trending_1h" in c.sources]
    sol_price, sol_change = (feeds.sol() if deep else (None, None))
    return {
        "early": early, "themes": themes, "topic_coins": topic_coins, "news": news,
        "now": now, "tracked": tracked, "cands": cands, "shortlist": shortlist, "boards": boards,
        "new_pairs": fresh_active[:3], "new_pairs_active": fresh_active, "new_pair_count": len(fresh),
        "metas": metas, "radar": radar, "sol_price": sol_price or sol_from_pools, "sol_change": sol_change,
        "coins": coins, "lists_ok": ok_lists, "lists_total": total_lists, "errors": feeds.errors(),
    }


def find_themes(st, tracked, cfg, now):
    """Words shared by several brand-new coins within a few hours: a narrative forming on its own."""
    nar = cfg.get("narratives") or {}
    window = nar.get("theme_window_hours", 3) * 3600
    for c in tracked:
        if c.stage in FRESH_STAGES and c.created and c.created >= now - 24 * 3600 and c.address not in st["newcoins"]:
            words = sorted({w for w in words_of(f"{c.name} {c.symbol}") if len(w) >= 3 and not w.isdigit() and w not in STOPWORDS})
            if words:
                st["newcoins"][c.address] = {"ts": int(c.created), "w": words[:6], "s": c.symbol[:14], "f": round(c.fdv)}
    by_word = {}
    for addr, rec in st["newcoins"].items():
        if rec["ts"] >= now - window:
            for w in rec["w"]:
                by_word.setdefault(w, []).append(rec)
    need = nar.get("min_theme_coins", 3)
    themes = []
    for w, recs in by_word.items():
        names = {r["s"].lower() for r in recs}
        if len(recs) >= need and len(names) >= 2:      # several coins, not one coin relaunched under one ticker
            recs.sort(key=lambda r: r.get("f", 0), reverse=True)
            themes.append({"word": w, "n": len(recs), "coins": [r["s"] for r in recs[:4]],
                           "best_f": recs[0].get("f", 0)})
    themes.sort(key=lambda t: t["n"], reverse=True)
    # a word that is part of a bigger theme's coins too (e.g. "vice" inside "vice city") is not listed twice
    out, seen = [], set()
    for t in themes:
        key = tuple(sorted(t["coins"]))
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out[:5]


def find_early(tracked, cfg, now, hot_words, feeds, short_ids):
    e = cfg["early"]
    pool = [c for c in tracked if early_eligible(c, cfg)]
    for c in pool:
        early_score(c, cfg, now, hot_words)
    pool.sort(key=lambda c: c.early, reverse=True)
    # Deep safety check on the top few (holders, authorities, RugCheck), then re-score
    for c in pool[: e.get("info_lookups", 4)]:
        if c.info is None:
            c.info = feeds.token_info(c.address)
        if c.rug is None:
            c.rug = feeds.rugcheck(c.address)
        early_score(c, cfg, now, hot_words)
    pool.sort(key=lambda c: c.early, reverse=True)
    strict = e.get("exclude_serious_flags", True)
    return [c for c in pool if c.early >= e["min_score"]
            and not (strict and any(lvl == "high" for lvl, _ in c.flags))]


def checked(c):
    """Got the deep safety look (holders / authorities or RugCheck)."""
    return c.info is not None or c.rug is not None


def clean_enough(c):
    """No serious red flag, not crashing, not already up so much you would buy the top."""
    if any(lvl == "high" for lvl, _ in c.flags):
        return False
    return not any(t.startswith(("dumping", "dropping fast", "already +")) for _, t in c.flags)


def kind_rates(st, now, min_n=10):
    """2x hit rate per kind of pick over the last 7 days, once there are enough picks to judge."""
    out = {}
    for kind in ("early", "shortlist"):
        ks = [p for p in st.get("picks", {}).values() if p.get("k") == kind and p.get("p") and p["ts"] < now - 24 * 3600]
        if len(ks) >= min_n:
            out[kind] = sum(1 for p in ks if p.get("hi", 0) >= p["p"] * 2) / len(ks)
    return out


def select_picks(r, st, cfg, now):
    """The coins worth your money right now: up to `max` (default 3), most of them early quick flips plus
    one sturdier swing. Each must pass the safety check and clear a high bar. Sets c.pick ("flip"/"swing")
    and c.strong. Learns from the track record: if one kind has clearly done better, it gets the extra slot."""
    pk = cfg["picks"]
    n_max, flip_slots = pk.get("max", 3), pk.get("flip_slots", 2)
    rates = kind_rates(st, now)
    if "early" in rates and "shortlist" in rates:
        if rates["shortlist"] > rates["early"] * 1.5:
            flip_slots = max(1, flip_slots - 1)
        elif rates["early"] > rates["shortlist"] * 1.5:
            flip_slots = min(n_max, flip_slots + 1)
    r["kind_rates"] = rates
    flips = [c for c in r["early"] if c.early >= pk["min_early_score"] and checked(c) and clean_enough(c)]
    swings = [c for c in r["shortlist"] if c.score >= pk["min_score"] and checked(c) and clean_enough(c)
              and c.stage in ("migrated", "established") and (c.age_hours(now) or 0) >= pk.get("swing_min_age_hours", 6)]
    for c in flips:
        c.pick, c.strong = "flip", c.early >= pk["strong_early_score"]
    for c in swings:
        c.pick, c.strong = "swing", c.score >= pk["strong_score"]
    chosen, seen = [], set()
    for c in flips[:flip_slots] + swings + flips[flip_slots:]:
        if c.address not in seen and len(chosen) < n_max:
            chosen.append(c)
            seen.add(c.address)
    chosen.sort(key=lambda c: (c.strong, c.early if c.pick == "flip" else c.score), reverse=True)
    r["picks_now"] = chosen
    return chosen


def pick_pings(r, st, cfg, now):
    """What is worth an immediate ping this run. Marks them as pinged."""
    pc = cfg["pings"]
    cool = pc.get("cooldown_hours", 6)
    out = {"early": [], "narrative": [], "themes": []}
    budget = pc.get("max_per_run", 4)
    for c in r["early"]:
        if budget <= 0:
            break
        checked = c.info is not None or c.rug is not None
        if c.early >= pc["min_early_score"] and checked and clean_enough(c) and not S.was_pinged(st, c.address, now, c.fdv, cool):
            out["early"].append(c)
            budget -= 1
    early_ids = {c.address for c in out["early"]}
    max_age = pc.get("narrative_max_age_hours", 24)
    for topic, rows in r["topic_coins"].items():
        for c in rows:
            if budget <= 0:
                break
            if c.address in early_ids or c.fdv > cfg["early"]["max_mcap_usd"]:
                continue
            age = c.age_hours(now)
            if age is None or age > max_age:
                continue
            if c.trades_h1() < pc.get("narrative_min_trades_1h", 30):
                continue
            if not clean_enough(c):
                continue
            if not S.was_pinged(st, c.address, now, c.fdv, cool):
                out["narrative"].append((topic, c))
                budget -= 1
    for t in r["themes"]:
        key = "theme:" + t["word"]
        if not S.was_pinged(st, key, now, None, pc.get("theme_cooldown_hours", 6)):
            out["themes"].append(t)
    return out


def remember_pings(st, pings, now):
    for c in pings["early"]:
        S.mark_pinged(st, c.address, now, c.fdv)
        S.add_pick(st, now, c, "early")
    for _, c in pings["narrative"]:
        S.mark_pinged(st, c.address, now, c.fdv)
        S.add_pick(st, now, c, "narrative")
    for t in pings["themes"]:
        S.mark_pinged(st, "theme:" + t["word"], now)


def add_watchlist(r, feeds, cfg):
    wl = cfg["profile"].get("watchlist") or []
    r["watch"] = []
    if wl:
        prices = feeds.reprice(wl)
        r["watch"] = [dict(prices[a], address=a) for a in wl if a in prices]


def track_picks(st, feeds, now):
    """Re-price every pick from the last 7 days (cheap: 30 coins per call) and fold it into the track record."""
    addrs = list(st["picks"])[-300:]
    if addrs:
        S.update_picks(st, now, feeds.reprice(addrs))


def add_nightly(r, st, feeds, cfg):
    """Extra data for the nightly overview: the track record, and migration survival."""
    now = r["now"]
    r["picks"] = st["picks"]
    seen = {}
    for s in st["snapshots"]:
        if s["ts"] >= now - 24 * 3600:
            for addr, rec in s["coins"].items():
                if rec.get("st") == "migrated":
                    seen[addr] = rec
    min_liq = cfg["filters"]["migrated"]["min_liquidity_usd"]
    r["migrated_seen"] = len(seen)
    r["migrated_alive"] = sum(1 for a in seen if a in r["coins"] and r["coins"][a].liq >= min_liq)
