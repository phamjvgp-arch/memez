"""Command line entry point.

  python3 -m radar auto      decide from the clock: alert, nightly overview, or a silent snapshot
  python3 -m radar alert     send an alert now
  python3 -m radar nightly   send the nightly overview now
  python3 -m radar ping      check for pings now (early runners, narrative coins, themes forming)
  python3 -m radar test      send a short "connected" message with feed status
  python3 -m radar setup     the bot replies to you with your chat ID
  add --dry-run to print instead of sending (nothing is saved)
"""
import argparse
import os
import sys
import time

from . import report, schedule, state as S, telegram
from .engine import (add_nightly, add_watchlist, load_config, pick_pings, remember_pings, screen,
                     select_picks, track_picks)
from .sources import Feeds

STATE_PATH = os.path.join("data", "state.json")


def deliver(sections, dry, silent=False):
    if dry:
        print(("(silent) " if silent else "") + "\n\n".join(telegram.pack(sections)))
        return
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        sys.exit("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID. Add both as repository secrets (see README).")
    telegram.send(token, chat, sections, silent=silent)


def main(argv=None, feeds=None, now=None):
    ap = argparse.ArgumentParser(prog="radar")
    ap.add_argument("mode", choices=["auto", "alert", "nightly", "snapshot", "ping", "test", "setup"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--state", default=STATE_PATH)
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    now = now or float(os.environ.get("RADAR_NOW") or time.time())
    st = S.load(a.state)

    if a.mode == "setup":
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            sys.exit("Missing TELEGRAM_BOT_TOKEN secret.")
        n = telegram.setup_reply(token)
        print(f"Replied to {n} chat(s)." if n else "No messages found. Open your bot in Telegram, press Start, then run setup again.")
        return 0

    feeds = feeds or Feeds()
    kind, slot, late = a.mode, schedule.local_now(cfg, now), False
    if a.mode == "auto":
        kind, slot, late = schedule.decide(cfg, st, now)
    print(f"mode={a.mode} -> {kind} for slot {slot:%Y-%m-%d %H:%M %Z}")

    if kind == "test":
        r = screen(cfg, st, feeds, now, deep=False)
        nxt = schedule.next_times(cfg, now)
        lines = ["✅ <b>Radar is connected</b>",
                 f"Feeds: {r['lists_ok']}/{r['lists_total']} lists loaded · {len(r['tracked'])} coins scanned · "
                 f"{len(r['cands'])} clear your filters right now",
                 "Next up: " + "; ".join(f"{name} {report.when(dt)}" for name, dt in nxt)]
        if r["errors"]:
            lines.append("⚠️ " + report.esc("; ".join(r["errors"][:3])))
        deliver(["\n".join(lines)], a.dry_run)
        return 0

    deep = kind in ("alert", "nightly")
    r = screen(cfg, st, feeds, now, deep)
    r["slot"], r["late"] = slot, late

    track_picks(st, feeds, now)
    pings = pick_pings(r, st, cfg, now)
    if deep and r["lists_ok"] == 0:
        deliver([f"⚠️ <b>Radar</b> · {report.when(slot)}\nCould not reach the market data feeds this run, so there is no "
                 f"update. It will try again next hour.\n{report.esc('; '.join(r['errors'][:3]))}"], a.dry_run)
    elif kind == "alert":
        add_watchlist(r, feeds, cfg)
        picks = select_picks(r, st, cfg, now)
        if picks or cfg["picks"].get("quiet_message", True):
            deliver(report.alert_sections(r, cfg), a.dry_run, silent=not picks)
        for c in picks:
            S.add_pick(st, now, c, "early" if c.pick == "flip" else "shortlist")
            S.mark_pinged(st, c.address, now, c.fdv)   # already in front of you; no separate ping for it
        for rows in r["topic_coins"].values():           # the alert already named the top narrative coin
            if rows:
                S.mark_pinged(st, rows[0].address, now, rows[0].fdv)
        remember_pings(st, {"early": [], "narrative": [], "themes": pings["themes"]}, now)
    elif kind == "nightly":
        add_watchlist(r, feeds, cfg)
        add_nightly(r, st, feeds, cfg)
        select_picks(r, st, cfg, now)
        deliver(report.nightly_sections(r, cfg), a.dry_run)
        remember_pings(st, {"early": [], "narrative": [], "themes": pings["themes"]}, now)
    elif kind in ("snapshot", "ping"):
        anything = pings["early"] or pings["narrative"] or pings["themes"]
        if anything and (kind == "ping" or schedule.ping_allowed(cfg, now)):
            deliver(report.ping_sections(r, pings, cfg), a.dry_run)
            remember_pings(st, pings, now)
            print(f"pinged: {len(pings['early'])} early, {len(pings['narrative'])} narrative, {len(pings['themes'])} themes")
        elif kind == "ping":
            deliver(["⚡ Nothing worth a ping right now"], a.dry_run, silent=True)

    if not a.dry_run:
        if r["lists_ok"]:
            S.add_snapshot(st, now, r["tracked"], r["shortlist"], r["metas"], kind)
        if a.mode == "auto":
            schedule.mark_sent(st, kind, slot)
        S.save(a.state, st)
    print(f"done: {len(r['tracked'])} coins, {len(r['shortlist'])} shortlisted, {len(feeds.errors())} feed errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
