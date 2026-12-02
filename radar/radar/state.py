"""Small memory between runs: recent snapshots, coins the radar flagged, and what was already sent."""
import json
import os

SNAPSHOT_KEEP_HOURS = 36
FLAGGED_KEEP_HOURS = 72
PICKS_KEEP_DAYS = 7
MAX_COINS_PER_SNAPSHOT = 150
MAX_PICKS = 600


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            st = json.load(f)
        if not isinstance(st, dict):
            raise ValueError
    except (OSError, ValueError):
        st = {}
    st.setdefault("version", 1)
    st.setdefault("sent", {})
    st.setdefault("snapshots", [])
    st.setdefault("flagged", {})
    st.setdefault("picks", {})     # every coin the radar showed you, for the track record
    st.setdefault("pinged", {})    # coins / themes already pinged, so you are not pinged twice
    st.setdefault("newcoins", {})  # recent new coins' name words, for spotting themes forming
    return st


def save(path, st):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)


def persistence(st, address, now, hours=12):
    """How many snapshots in the last `hours` included this coin."""
    cutoff = now - hours * 3600
    return sum(1 for s in st["snapshots"] if s["ts"] >= cutoff and address in s["coins"])


def add_snapshot(st, now, coins, shortlist, metas, kind):
    """Record this run. `coins` are all tracked coins, `shortlist` the ones shown as candidates."""
    short = {c.address for c in shortlist}
    ranked = sorted(coins, key=lambda c: (c.address in short, max(c.score, c.early), c.vol.get("h1", 0)), reverse=True)
    snap = {
        "ts": int(now), "kind": kind,
        "coins": {c.address: {"s": c.symbol, "p": c.price, "f": round(c.fdv), "l": round(c.liq), "st": c.stage,
                              "sc": c.score, "es": c.early, "sh": 1 if c.address in short else 0, "ty": c.types[:2]}
                  for c in ranked[:MAX_COINS_PER_SNAPSHOT]},
        "metas": {m["slug"]: {"n": m["name"], "h1": round(m["h1"], 2), "h24": round(m["h24"], 2)} for m in metas},
    }
    st["snapshots"].append(snap)
    for c in (shortlist if kind in ("alert", "nightly") else []):   # only coins actually shown to you
        rec = st["flagged"].get(c.address)
        if rec is None:
            st["flagged"][c.address] = {"ts": int(now), "p": c.price, "s": c.symbol, "st": c.stage, "sc": c.score,
                                        "n": 1, "ty": c.types[:2]}
        else:
            rec["n"] = rec.get("n", 1) + 1
            rec["sc"] = max(rec.get("sc", 0), c.score)
    prune(st, now)


def prune(st, now):
    st["snapshots"] = [s for s in st["snapshots"] if s["ts"] >= now - SNAPSHOT_KEEP_HOURS * 3600]
    st["flagged"] = {a: r for a, r in st["flagged"].items() if r["ts"] >= now - FLAGGED_KEEP_HOURS * 3600}
    picks = {a: r for a, r in st["picks"].items() if r["ts"] >= now - PICKS_KEEP_DAYS * 86400}
    if len(picks) > MAX_PICKS:
        picks = dict(sorted(picks.items(), key=lambda kv: kv[1]["ts"])[-MAX_PICKS:])
    st["picks"] = picks
    st["pinged"] = {k: r for k, r in st["pinged"].items() if r["ts"] >= now - 3 * 86400}
    st["newcoins"] = {a: r for a, r in st["newcoins"].items() if r["ts"] >= now - 24 * 3600}


def prev_fdv(st, address):
    """Market cap at the most recent earlier run that saw this coin."""
    for s in reversed(st["snapshots"]):
        rec = s["coins"].get(address)
        if rec and rec.get("f"):
            return rec["f"]
    return None


def add_pick(st, now, c, kind):
    """Remember a coin the radar showed you. kind: "shortlist", "early" or "narrative"."""
    if not c.price:
        return
    rec = st["picks"].get(c.address)
    if rec is None:
        st["picks"][c.address] = {"ts": int(now), "s": c.symbol, "p": c.price, "f": round(c.fdv), "k": kind,
                                  "st": c.stage, "ty": (c.topics or c.types)[:1], "hi": c.price, "lo": c.price, "last": c.price}
    elif kind == "early" and rec.get("k") == "shortlist":
        rec["k"] = "early"   # first time it showed up early counts as an early pick


def update_picks(st, now, prices):
    """Fold the latest prices into each pick: highest / lowest seen, and the price at the 24h and 72h marks."""
    for addr, rec in st["picks"].items():
        cur = prices.get(addr)
        if not cur or not cur.get("price"):
            continue
        p = cur["price"]
        rec["last"], rec["hi"], rec["lo"] = p, max(rec.get("hi", p), p), min(rec.get("lo", p), p)
        rec["lt"] = int(now)
        age = now - rec["ts"]
        if age >= 24 * 3600 and "p24" not in rec:
            rec["p24"] = p
        if age >= 72 * 3600 and "p72" not in rec:
            rec["p72"] = p


def was_pinged(st, key, now, fdv=None, cooldown_hours=6):
    """True if this coin / theme was pinged recently. A coin that has doubled since its ping can ping again."""
    rec = st["pinged"].get(key)
    if not rec or rec["ts"] < now - cooldown_hours * 3600:
        return False
    return not (fdv and rec.get("f") and fdv >= rec["f"] * 2)


def mark_pinged(st, key, now, fdv=None):
    st["pinged"][key] = {"ts": int(now), "f": round(fdv) if fdv else None}


def last_alert_snapshot(st, before_ts):
    for s in reversed(st["snapshots"]):
        if s.get("kind") in ("alert", "nightly") and s["ts"] < before_ts:
            return s
    return None
