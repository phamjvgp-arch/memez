"""The Coin record and the stage logic (new pair / final stretch / migrated / established)."""
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

STAGE_LABEL = {
    "new_pair": "New pair",
    "final_stretch": "Final stretch",
    "bonding": "Bonding",
    "migrated": "Migrated",
    "established": "Established",
}


def num(x, default=0.0):
    try:
        if x is None:
            return default
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def parse_ts(s):
    """ISO time string -> epoch seconds (or None)."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


@dataclass
class Coin:
    address: str
    symbol: str = "?"
    name: str = ""
    pool: str = ""
    dex: str = ""
    price: float = 0.0
    fdv: float = 0.0            # market cap (fully diluted)
    liq: float = 0.0            # liquidity in the pool, USD
    chg: dict = field(default_factory=dict)   # % price change: m5, h1, h6, h24
    vol: dict = field(default_factory=dict)   # USD volume: m5, h1, h6, h24
    tx: dict = field(default_factory=dict)    # h1 counts: buys, sells, buyers, sellers
    txw: dict = field(default_factory=dict)   # same counts per window: m5, m15, m30, h1 (when the feed has them)
    created: float = None       # when this pool was created (epoch)
    sol_price: float = None
    sources: set = field(default_factory=set)
    grad_pct: float = None      # bonding-curve progress, 0-100
    completed_at: float = None  # when it graduated
    stage: str = ""
    types: list = field(default_factory=list)
    info: dict = None           # holders / authorities, only for coins that got the deep check
    boosted: float = 0.0        # paid DexScreener boosts
    score: int = 0
    reasons: list = field(default_factory=list)
    flags: list = field(default_factory=list)  # (level, text): level is "high", "med" or "note"
    persistence: int = 0        # how many recent runs this coin showed up in
    early: int = 0              # early-runner score, 0-100 (only for coins under the early market-cap cap)
    early_reasons: list = field(default_factory=list)
    topics: list = field(default_factory=list)  # your narratives this coin matches, e.g. ["GTA 6"]
    rug: dict = None            # RugCheck summary, only for coins that got the deep check
    prev_fdv: float = None      # market cap at the previous run, for "MC up 2x since last check"
    pick: str = ""              # "flip" (early, quick) or "swing" (sturdier) when chosen as a pick
    strong: bool = False        # 🟢 strong pick vs 🟡 worth a look

    def age_hours(self, now):
        ref = self.completed_at if (self.stage == "migrated" and self.completed_at) else self.created
        if not ref:
            return None
        return max(0.0, (now - ref) / 3600.0)

    def trades_h1(self):
        return int(num(self.tx.get("buys")) + num(self.tx.get("sells")))


def pumpfun_progress(fdv_usd, sol_price):
    """Estimate pump.fun bonding progress from market cap (used when the feed gives no figure).

    pump.fun curve: 30 virtual SOL and 1,073M virtual tokens at launch; 793.1M tokens are sold on the curve.
    """
    if not fdv_usd or not sol_price:
        return None
    fdv_sol = fdv_usd / sol_price
    v = math.sqrt(32.19 * fdv_sol)
    if v <= 0:
        return None
    sold_m = 1073.0 - 32190.0 / v
    return max(0.0, min(100.0, sold_m / 793.1 * 100.0))


def classify(coin, cfg, now):
    """Set coin.stage. Returns False when the coin should be dropped (dead pool, ignored ticker)."""
    adv = cfg["advanced"]
    if coin.symbol.upper() in {s.upper() for s in adv["ignore_symbols"]}:
        return False
    f = cfg["filters"]
    age_h = None if not coin.created else max(0.0, (now - coin.created) / 3600.0)
    if coin.dex in adv["bonding_dexes"]:
        if coin.grad_pct is None and coin.dex == "pump-fun":
            coin.grad_pct = pumpfun_progress(coin.fdv, coin.sol_price)
        searched = coin.liq == 0 and any(str(t).startswith("search:") for t in coin.sources)  # search gives no curve liquidity
        if coin.completed_at or (coin.grad_pct is not None and coin.grad_pct >= 100) or (coin.liq < 500 and not searched):
            return False  # this curve is finished or empty; the migrated pool is the live one
        if coin.grad_pct is not None and coin.grad_pct >= f["final_stretch"]["min_progress_pct"]:
            coin.stage = "final_stretch"
        elif age_h is not None and age_h * 60 <= f["new_pairs"]["max_age_minutes"]:
            coin.stage = "new_pair"
        else:
            coin.stage = "bonding"
        return True
    ref = coin.completed_at or coin.created
    ref_age_h = None if not ref else max(0.0, (now - ref) / 3600.0)
    if ref_age_h is not None and ref_age_h <= f["migrated"]["max_age_hours"]:
        coin.stage = "migrated"
    else:
        coin.stage = "established"
    return True


def words_of(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def keyword_hit(name, symbol, keys):
    """True if any keyword matches. Keywords of 3 letters or fewer must be a whole word (so 'ai' does not
    match 'rain'); longer ones match anywhere, also with spaces removed ('vice city' matches 'VICECITY')."""
    text = f"{name} {symbol}".lower()
    squashed = re.sub(r"[^a-z0-9]", "", text)
    words = set(words_of(text))
    for k in keys:
        k = k.lower().strip()
        if not k:
            continue
        if len(k) <= 3:
            if k in words:
                return True
        elif k in text or k.replace(" ", "") in squashed:
            return True
    return False


def tag_types(coin, cfg):
    """Keyword match on name + ticker. Rough by design; 'other' when nothing matches."""
    out = [t for t, keys in cfg["types"].items() if keyword_hit(coin.name, coin.symbol, keys)]
    coin.types = out or ["other"]


def tag_topics(coin, cfg):
    """Which of your narratives (config [narratives.topics]) this coin's name or ticker matches."""
    topics = (cfg.get("narratives") or {}).get("topics") or {}
    coin.topics = [t for t, keys in topics.items() if keyword_hit(coin.name, coin.symbol, keys)]
