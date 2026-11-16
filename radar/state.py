"""Small memory between runs: recent snapshots, coins the radar flagged, and what was already sent."""
import json
import os

SNAPSHOT_KEEP_HOURS = 36
FLAGGED_KEEP_HOURS = 72
MAX_COINS_PER_SNAPSHOT = 100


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
    ranked = sorted(coins, key=lambda c: (c.address in short, c.score, c.vol.get("h1", 0)), reverse=True)
    snap = {
        "ts": int(now), "kind": kind,
        "coins": {c.address: {"s": c.symbol, "p": c.price, "f": round(c.fdv), "l": round(c.liq), "st": c.stage,
                              "sc": c.score, "sh": 1 if c.address in short else 0, "ty": c.types[:2]}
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


def last_alert_snapshot(st, before_ts):
    for s in reversed(st["snapshots"]):
        if s.get("kind") in ("alert", "nightly") and s["ts"] < before_ts:
            return s
    return None
