import contextlib
import io
import os
import tempfile
import unittest
from datetime import datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from radar import report, schedule, state as S, telegram
from radar.__main__ import main
from radar.engine import add_dropped, add_nightly, add_watchlist, load_config, screen
from radar.http import Http
from radar.model import pumpfun_progress
from radar.sources import Feeds
from tests import fake_feeds as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config.toml")
NY = ZoneInfo("America/New_York")


def feeds(fetcher=F.fetch):
    return Feeds(Http(fetcher=fetcher), Http(fetcher=fetcher))


def ts(y, mo, d, h, mi=7):
    return datetime(y, mo, d, h, mi, tzinfo=NY).timestamp()


class TagCheck(HTMLParser):
    ALLOWED = {"b", "a", "code", "i"}

    def __init__(self):
        super().__init__()
        self.stack, self.bad = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.ALLOWED:
            self.bad.append(tag)
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.bad.append("/" + tag)


def check_html(test, msgs):
    for m in msgs:
        test.assertLessEqual(len(m), 4096)
        p = TagCheck()
        p.feed(m)
        test.assertEqual(p.bad, [], m)
        test.assertEqual(p.stack, [], m)


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(CFG)
        self.st = S.load("/nonexistent")
        self.r = screen(self.cfg, self.st, feeds(), F.NOW, deep=True)
        self.r["slot"], self.r["late"] = schedule.local_now(self.cfg, F.NOW), False
        self.by = {c.symbol: c for c in self.r["tracked"]}

    def test_stages(self):
        want = {"NEWA": "new_pair", "NEWB": "new_pair", "FSTR": "final_stretch", "FSLOW": "final_stretch", "OLDB": "bonding",
                "MIGA": "migrated", "MIGB": "migrated", "MIGC": "migrated", "RUG": "migrated", "ESTA": "established", "BIG": "established"}
        for sym, stage in want.items():
            self.assertEqual(self.by[sym].stage, stage, sym)
        self.assertNotIn("DEADC", self.by)   # finished curve is dropped
        self.assertNotIn("SOL", self.by)     # majors are ignored

    def test_filters_and_shortlist(self):
        cands = {c.symbol for c in self.r["cands"]}
        self.assertTrue({"MIGA", "ESTA", "FSTR"} <= cands)
        for sym in ("MIGC", "BIG", "FSLOW", "OLDB", "NEWA"):
            self.assertNotIn(sym, cands, sym)
        short = [c.symbol for c in self.r["shortlist"]]
        self.assertEqual(short[0], "MIGA")
        self.assertIn("ESTA", short)
        self.assertLessEqual(len(short), self.cfg["shortlist"]["size"])
        self.assertTrue(all(c.score >= self.cfg["shortlist"]["min_score"] for c in self.r["shortlist"]))
        self.assertNotIn("RUG", short)       # serious red flags keep a coin off the shortlist
        self.assertIn("RUG", [c.symbol for c in self.r["boards"]["migrated"]])

    def test_flags(self):
        rug = {t for _, t in self.by["RUG"].flags}
        self.assertIn("mint authority not revoked", rug)
        self.assertIn("freeze authority not revoked", rug)
        self.assertTrue(any("thin liquidity" in t for t in rug))
        self.assertLess(self.by["RUG"].score, self.by["MIGA"].score)
        migb = {t for _, t in self.by["MIGB"].flags}
        self.assertTrue(any("top-10" in t for t in migb) and any("dev holds" in t for t in migb))
        self.assertIn("paid DexScreener boost", migb)
        # top-10 concentration is not flagged while a coin is still on the bonding curve
        self.assertFalse(any("top-10" in t for _, t in self.by["FSTR"].flags))

    def test_types(self):
        self.assertIn("cat", self.by["MIGA"].types)
        self.assertIn("ai", self.by["MIGA"].types)
        self.assertIn("political", self.by["ESTA"].types)
        self.assertEqual(self.by["MIGC"].types, ["other"])

    def test_alert_message(self):
        add_dropped(self.r, self.st, self.cfg)
        add_watchlist(self.r, feeds(), self.cfg)
        msgs = telegram.pack(report.alert_sections(self.r, self.cfg))
        check_html(self, msgs)
        text = "\n".join(msgs)
        self.assertIn("Mon Nov 16, 2:07 PM EST", text)
        self.assertIn("$MIGA", text)
        self.assertIn("&lt;B&amp;D&gt;", text)          # hostile token names are escaped
        self.assertNotIn("<b>Name</b>", text)
        self.assertIn("$30 a position", text)
        self.assertIn("New pairs, mood only", text)
        self.assertIn("⚠️ thin liquidity", text)         # flagged coins lower down carry their warning
        self.assertNotIn("Tiny Meta", text)              # tiny categories are filtered out

    def test_persistence_and_dropped(self):
        S.add_snapshot(self.st, F.NOW - 7200, self.r["tracked"], self.r["shortlist"], self.r["metas"], "alert")
        cfg = load_config(CFG)
        cfg["profile"]["blocklist"] = [F.ADDR["MIGA"]]
        r2 = screen(cfg, self.st, feeds(), F.NOW, deep=True)
        add_dropped(r2, self.st, cfg)
        self.assertEqual({c.symbol: c for c in r2["tracked"]}["ESTA"].persistence, 2)
        self.assertIn("MIGA", [d["symbol"] for d in r2["dropped"]])

    def test_nightly_message(self):
        S.add_snapshot(self.st, F.NOW - 6 * 3600, self.r["tracked"], self.r["shortlist"], self.r["metas"], "alert")
        self.st["flagged"][F.ADDR["MIGA"]]["p"] /= 2                      # flagged at half today's price -> +100%
        self.st["flagged"]["GoneToken"] = {"ts": int(F.NOW - 3600), "p": 1.0, "s": "GONE", "st": "migrated", "sc": 60, "n": 1}
        add_watchlist(self.r, feeds(), self.cfg)
        add_nightly(self.r, self.st, feeds(), self.cfg)
        msgs = telegram.pack(report.nightly_sections(self.r, self.cfg))
        check_html(self, msgs)
        text = "\n".join(msgs)
        self.assertIn("$MIGA +100%", text)
        self.assertIn("1 no longer priced", text)
        self.assertIn("What to look for tomorrow", text)
        self.assertIn("AI coins led the day", text)


class Robustness(unittest.TestCase):
    def test_feeds_down(self):
        cfg = load_config(CFG)
        r = screen(cfg, S.load("/nonexistent"), feeds(F.down), F.NOW, deep=True)
        self.assertEqual(r["lists_ok"], 0)
        self.assertTrue(r["errors"])
        self.assertEqual(r["shortlist"], [])

    def test_junk_payloads(self):
        cfg = load_config(CFG)
        r = screen(cfg, S.load("/nonexistent"), feeds(F.junk), F.NOW, deep=True)
        r["slot"], r["late"] = schedule.local_now(cfg, F.NOW), False
        add_dropped(r, S.load("/nonexistent"), cfg)
        r["watch"] = []
        check_html(self, telegram.pack(report.alert_sections(r, cfg)))

    def test_progress_formula(self):
        # live check 2026-11-15: a coin at $5,439 market cap with SOL at $72.13 showed 52.9% on GeckoTerminal
        self.assertAlmostEqual(pumpfun_progress(5439.05, 72.13), 52.9, delta=0.6)
        self.assertEqual(pumpfun_progress(1e9, 72.13), 100.0)

    def test_pack(self):
        msgs = telegram.pack(["a" * 3000, "b" * 3000, "c\n" * 4000])
        self.assertTrue(all(len(m) <= telegram.LIMIT for m in msgs))
        self.assertEqual(sum(m.count("a") for m in msgs), 3000)
        self.assertEqual(sum(m.count("c") for m in msgs), 4000)

    def test_state_prune(self):
        st = S.load("/nonexistent")
        st["snapshots"] = [{"ts": 0, "coins": {}, "metas": {}}, {"ts": F.NOW - 3600, "coins": {"x": {}}, "metas": {}}]
        st["flagged"] = {"old": {"ts": 0}, "new": {"ts": F.NOW}}
        S.prune(st, F.NOW)
        self.assertEqual(len(st["snapshots"]), 1)
        self.assertEqual(list(st["flagged"]), ["new"])
        self.assertEqual(S.persistence(st, "x", F.NOW), 1)


class Schedule(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(CFG)

    def kind(self, t, sent=None):
        return schedule.decide(self.cfg, {"sent": sent or {}}, t)[0]

    def test_winter_and_summer(self):
        self.assertEqual(self.kind(ts(2026, 11, 16, 14)), "alert")      # Mon 2pm EST
        self.assertEqual(self.kind(ts(2026, 7, 13, 14)), "alert")       # Mon 2pm EDT
        self.assertEqual(self.kind(ts(2026, 11, 16, 0)), "alert")       # Mon midnight
        self.assertEqual(self.kind(ts(2026, 11, 16, 15)), "snapshot")   # odd hour
        self.assertEqual(self.kind(ts(2026, 11, 20, 14)), "snapshot")   # Friday
        self.assertEqual(self.kind(ts(2026, 11, 22, 21)), "nightly")    # Sunday 9pm
        self.assertEqual(self.kind(ts(2026, 7, 18, 21)), "nightly")     # Saturday 9pm in summer
        self.assertEqual(self.kind(ts(2026, 11, 19, 22), {"nightly": "2026-11-19"}), "alert")   # Thu 10pm
        self.assertEqual(self.kind(ts(2026, 11, 20, 0)), "snapshot")    # Fri midnight: alerts are over

    def test_no_duplicates(self):
        self.assertEqual(self.kind(ts(2026, 11, 16, 14, 40), {"alert": "2026-11-16T14"}), "snapshot")
        self.assertEqual(self.kind(ts(2026, 11, 16, 21, 50), {"nightly": "2026-11-16", "alert": "2026-11-16T20"}), "snapshot")

    def test_catch_up(self):
        k, slot, late = schedule.decide(self.cfg, {"sent": {"alert": "2026-11-16T12"}}, ts(2026, 11, 16, 15, 2))
        self.assertEqual((k, slot.hour, late), ("alert", 14, True))
        k, slot, late = schedule.decide(self.cfg, {"sent": {"nightly": "2026-11-15"}}, ts(2026, 11, 16, 23, 5))
        self.assertEqual((k, late), ("nightly", True))
        self.assertEqual(self.kind(ts(2026, 11, 16, 15)), "snapshot")   # fresh install: no surprise catch-up

    def test_quiet_hours(self):
        self.cfg["schedule"]["quiet_hours"] = [2, 4]
        self.assertEqual(self.kind(ts(2026, 11, 17, 2)), "snapshot")
        self.assertEqual(self.kind(ts(2026, 11, 17, 6)), "alert")


class EndToEnd(unittest.TestCase):
    def run_main(self, args, now):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(args, feeds=feeds(), now=now)
        return buf.getvalue()

    def test_auto_cycle(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            base = ["--config", CFG, "--state", path]
            sent = []
            orig = telegram.send
            telegram.send = lambda token, chat, sections: sent.append(telegram.pack(sections))
            os.environ.update(TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1")
            try:
                self.run_main(["auto"] + base, ts(2026, 11, 16, 14))          # alert
                self.run_main(["auto"] + base, ts(2026, 11, 16, 14, 50))      # same slot: silent
                self.run_main(["auto"] + base, ts(2026, 11, 16, 15))          # odd hour: silent
                self.run_main(["auto"] + base, ts(2026, 11, 16, 21))          # nightly
            finally:
                telegram.send = orig
            self.assertEqual(len(sent), 2)
            self.assertIn("Radar", sent[0][0])
            self.assertIn("Nightly overview", sent[1][0])
            st = S.load(path)
            self.assertEqual(len(st["snapshots"]), 4)
            self.assertEqual(st["sent"], {"alert": "2026-11-16T14", "nightly": "2026-11-16"})
            self.assertIn(F.ADDR["MIGA"], st["flagged"])

    def test_dry_run_and_test_mode(self):
        out = self.run_main(["alert", "--dry-run", "--config", CFG, "--state", "/nonexistent/x.json"], F.NOW)
        self.assertIn("Shortlist", out)
        out = self.run_main(["test", "--dry-run", "--config", CFG, "--state", "/nonexistent/x.json"], F.NOW)
        self.assertIn("Radar is connected", out)


if __name__ == "__main__":
    unittest.main()
