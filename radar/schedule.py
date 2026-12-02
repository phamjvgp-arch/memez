"""Decides what a run should do, in the user's own timezone (so daylight saving is handled here)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def local_now(cfg, now_ts):
    return datetime.fromtimestamp(now_ts, ZoneInfo(cfg["schedule"]["timezone"]))


def _is_alert_slot(cfg, dt):
    s = cfg["schedule"]
    return (DAYS[dt.weekday()] in s["alert_days"] and dt.hour % s["alert_every_hours"] == 0
            and dt.hour not in s.get("quiet_hours", []))


def slot_key(dt):
    return dt.strftime("%Y-%m-%dT%H")


def decide(cfg, st, now_ts):
    """Returns ("nightly" | "alert" | "snapshot", slot_datetime, late: bool).

    The cloud scheduler fires once an hour and can run late, so a missed slot is caught up on the next run.
    """
    dt = local_now(cfg, now_ts).replace(minute=0, second=0, microsecond=0)
    sent = st.get("sent", {})
    nightly_hour = cfg["schedule"]["nightly_hour"]
    today = dt.strftime("%Y-%m-%d")
    if dt.hour >= nightly_hour and sent.get("nightly") != today:
        return "nightly", dt, dt.hour > nightly_hour
    if _is_alert_slot(cfg, dt) and sent.get("alert") != slot_key(dt):
        return "alert", dt, False
    prev = dt - timedelta(hours=1)
    if _is_alert_slot(cfg, prev) and prev.hour != nightly_hour and sent.get("alert") != slot_key(prev):
        # only catch up if we have any record of running before (avoid a surprise alert on first install)
        if sent.get("alert") or sent.get("nightly"):
            return "alert", prev, True
    return "snapshot", dt, False


def mark_sent(st, kind, slot_dt):
    if kind == "nightly":
        st["sent"]["nightly"] = slot_dt.strftime("%Y-%m-%d")
    elif kind == "alert":
        st["sent"]["alert"] = slot_key(slot_dt)


def next_times(cfg, now_ts, count=3):
    """Upcoming alert / nightly times, for the test message."""
    dt = local_now(cfg, now_ts).replace(minute=0, second=0, microsecond=0)
    out = []
    for _ in range(24 * 8):
        dt = dt + timedelta(hours=1)
        if dt.hour == cfg["schedule"]["nightly_hour"]:
            out.append(("nightly overview", dt))
        elif _is_alert_slot(cfg, dt):
            out.append(("alert", dt))
        if len(out) >= count:
            break
    return out


def ping_allowed(cfg, now_ts):
    """Pings go out on the hourly runs between alerts, on the days and hours you allow in [pings]."""
    p = cfg.get("pings") or {}
    if not p.get("enabled", True):
        return False
    dt = local_now(cfg, now_ts)
    return DAYS[dt.weekday()] in p.get("days", DAYS) and dt.hour not in p.get("quiet_hours", [])
