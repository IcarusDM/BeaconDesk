"""Synthetic radar replies only."""
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import radar
from library import Library
from test_locate import tour, walk


def radios(**fields):
    return SimpleNamespace(**{**dict(pc={}, phone={}, cells=[], air=None), **fields})


class Reply(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "history.db"
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.lib = Library(self.db, Path(folder.name))

    def ask(self, sky, live, air=None, known={}):
        sky.reply(None, live, air, known, {})
        sky.thread.join()
        return sky.reply(None, live, air, known, {})

    def test_every_live_signal_appears_once_without_an_angle(self):
        now = time.time()
        seen = dict(stamp=now, dbm=-50, label="Net")
        live = radar.live_entries(now, 100, {"b": dict(last=99, r=-60.4, name="Tag")},
                                  {"l": dict(state="Connected", name="TV", signal="-44")},
                                  {"l": SimpleNamespace(last=now)},
                                  radios(pc={"w": seen}, phone={"w": dict(seen, label="")},
                                         cells=[dict(mode="LTE", band=1, channel=2, dbm=-90, stamp=now)]),
                                  dict(last=now, strength=-70))
        reply = self.ask(radar.Radar(self.path), live, known={"l": "Living room"})
        rows = {r["id"]: r for r in reply["unplaced"]}
        self.assertEqual({"b", "l", "w", "LTE band 1 channel 2 #0", "remoteid"}, set(rows))
        self.assertEqual(len(rows), len(reply["unplaced"]))
        self.assertEqual([], reply["areas"])
        self.assertEqual("Net", rows["w"]["label"])
        self.assertTrue(rows["l"]["own"] and rows["l"]["live"])
        for row in rows.values():
            self.assertEqual({"id", "kind", "label", "rssi", "lastSeen", "reason", "live", "own"}, set(row))

    def test_recorded_walks_give_an_area_and_reported_positions_are_marked(self):
        start = int(time.time() * 1000) - 86_400_000
        for visit in (0, 1):
            fixes, readings = walk(tour(), visit=visit)
            shift = start - 1_700_000_000_000
            points = [["ab"[visit] * 32, visit * 1000 + i + 1, wall + shift, lat, lon, accuracy, speed, -1, elapsed]
                      for i, (elapsed, wall, lat, lon, accuracy, speed) in enumerate(fixes)]
            for at in range(0, len(points), 100):
                self.lib.ingest(points[at:at + 100])
            for r in readings:
                r["phoneTimeMs"] += shift
                self.lib.record(r.pop("ref"), observed=r["phoneTimeMs"] / 1000, **r)
        air = dict(lat=1.0, lon=2.0, stamp=time.time())
        reply = self.ask(radar.Radar(self.path), [], air)
        areas = {a["id"]: a for a in reply["areas"]}
        self.assertEqual({"ap", "remoteid"}, set(areas), reply)
        self.assertFalse(areas["ap"]["live"])
        self.assertNotIn("source", areas["ap"])
        self.assertEqual("reported", areas["remoteid"]["source"])
        stale = self.ask(radar.Radar(self.path), [], dict(air, stamp=time.time() - 600))
        self.assertNotIn("remoteid", [a["id"] for a in stale["areas"]])
        self.assertIn("remoteid", [u["id"] for u in stale["unplaced"]])

    def test_home_is_validated(self):
        self.assertEqual(dict(lat=1, lon=2.5), radar.home_value(dict(lat=1, lon=2.5)))
        self.assertIsNone(radar.home_value(None))
        for bad in (dict(lat=86, lon=0), dict(lat=0, lon=181), dict(lat="1", lon=2), dict(lat=True, lon=2),
                    dict(lat=float("nan"), lon=2), dict(lat=1), [1, 2]):
            with self.assertRaises(ValueError):
                radar.home_value(bad)
