"""Synthetic emitters and walks only. No real places, readings or names."""
import math
import random
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

import locate
from airwaves import RadioLog
from library import Library

LAT, LON = 10.0, 20.0  # arbitrary open-sea origin
START = 1_700_000_000_000


def degrees(x, y):
    return LAT + y / 111320, LON + x / (111320 * math.cos(math.radians(LAT)))


def metres(lat, lon):
    return (lon - LON) * 111320 * math.cos(math.radians(LAT)), (lat - LAT) * 111320


def loop(side=30, step=4):
    line = [v for v in range(-side, side, step)]
    return ([(v, -side) for v in line] + [(side, v) for v in line]
            + [(-v, side) for v in line] + [(-side, -v) for v in line])


def tour():
    """An outer and an inner loop: a walk has to get nearer and farther, not only circle."""
    return loop() + [(x / 2, y / 2) for x, y in loop()]


def walk(path, emitter=(0, 0), visit=0, noise=4.0, seed=1, rssi=None, ref="ap"):
    """One visit an hour after the previous one. Returns (fixes, readings)."""
    rng = random.Random(seed + visit)
    fixes, readings = [], []
    for i, (x, y) in enumerate(path):
        elapsed = 1_000_000 + visit * 3_600_000 + i * 3000
        wall = START + elapsed
        lat, lon = degrees(x + rng.gauss(0, 2), y + rng.gauss(0, 2))
        fixes.append((elapsed, wall, lat, lon, 4.0, 1.2))
        at = emitter(i) if callable(emitter) else emitter
        level = -40 - 27 * math.log10(max(1, math.dist((x, y), at))) + rng.gauss(0, noise)
        readings.append(dict(ref=ref, source="Pixel Wi-Fi", localAddress=False, name="",
                             signal=round(level if rssi is None else rssi),
                             elapsedMicros=(elapsed + 200) * 1000, phoneTimeMs=wall + 200))
    return fixes, readings


def survey(*visits):
    return [f for v in visits for f in v[0]], [r for v in visits for r in v[1]]


def only(fixes, readings):
    result = locate.estimate(fixes, readings)
    assert len(result) == 1, result
    return result[0]


class Estimates(unittest.TestCase):
    def refused(self, word, fixes, readings):
        row = only(fixes, readings)
        self.assertEqual("refused", row["status"], row)
        self.assertNotIn("lat", row)
        self.assertIn(word, row["reason"])

    def test_noisy_loops_give_an_area_that_holds_the_emitter(self):
        for seed in range(5):
            row = only(*survey(walk(tour(), (8, -5), seed=seed), walk(tour(), (8, -5), 1, seed=seed)))
            self.assertEqual("estimate", row["status"], row)
            self.assertIn("not an exact position", row["label"])
            self.assertGreaterEqual(row["radiusMetres"], 25)
            self.assertLessEqual(math.dist(metres(row["lat"], row["lon"]), (8, -5)), row["radiusMetres"])
            self.assertEqual(round(row["lat"], 4), row["lat"])

    def test_a_single_ring_around_it_does_not_bound_it(self):
        self.refused("bound", *survey(walk(loop()), walk(loop(), visit=1)))

    def test_a_straight_walk_has_a_mirror_and_is_refused(self):
        path = [(x, 0) for x in range(-60, 60, 3)]
        self.refused("line", *survey(walk(path, (0, 20)), walk(path, (0, 20), 1)))

    def test_emitter_moved_between_visits_is_refused(self):
        self.refused("", *survey(walk(tour(), (-25, -25)), walk(tour(), (25, 25), 1)))

    def test_modest_moves_between_visits_are_refused(self):
        for shift in (30, 50):
            for seed in range(8):
                row = only(*survey(walk(tour(), (-shift / 2, 0), seed=seed),
                                   walk(tour(), (shift / 2, 0), 1, seed=seed)))
                self.assertEqual("refused", row["status"], (shift, seed, row))

    def test_wandering_emitter_is_refused(self):
        for seed in range(8):
            rng = random.Random(seed)
            spots = [(rng.uniform(-30, 30), rng.uniform(-30, 30)) for _ in range(500)]
            row = only(*survey(walk(tour(), lambda i: spots[i], seed=seed),
                               walk(tour(), lambda i: spots[i + 200], 1, seed=seed)))
            self.assertEqual("refused", row["status"], (seed, row))

    def test_emitter_carried_around_a_square_is_refused(self):
        for noise_free in (-55,):
            row = only(*survey(walk(loop(40), rssi=noise_free), walk(loop(40), visit=1, rssi=noise_free)))
            self.assertEqual("refused", row["status"], row)

    def test_passing_on_one_side_is_refused(self):
        lane = [(x, y) for y in (-30, -10) for x in range(-40, 40, 3)]
        for seed in range(5):
            row = only(*survey(walk(lane, (0, 20), seed=seed), walk(lane, (0, 20), 1, seed=seed)))
            self.assertEqual("refused", row["status"], (seed, row))

    def test_carried_emitter_is_refused(self):
        row = only(*survey(walk(tour(), rssi=-55), walk(tour(), visit=1, rssi=-55)))
        self.assertEqual("refused", row["status"], row)

    def test_too_few_readings_and_one_reading(self):
        fixes, readings = survey(walk(tour()), walk(tour(), visit=1))
        self.refused("few", fixes, readings[:1])
        self.refused("few", fixes, readings[:5])

    def test_positions_too_close(self):
        path = [(20 + i % 3, 20 + i % 5) for i in range(40)]
        row = only(*survey(walk(path), walk(path, visit=1)))
        self.assertEqual("refused", row["status"], row)

    def test_one_visit_cannot_show_the_emitter_stays_put(self):
        self.refused("visit", *walk(tour()))

    def test_clock_gaps_reboots_and_poor_fixes_do_not_join(self):
        fixes, readings = walk(tour())
        self.assertEqual(len(readings), len(locate.join(fixes, readings)))
        self.assertEqual([], locate.join([], readings))
        gap = [dict(r, elapsedMicros=r["elapsedMicros"] + 60_000_000_000) for r in readings]
        self.assertEqual([], locate.join(fixes, gap))
        # Same time since boot, another day: a different boot.
        reboot = [dict(r, phoneTimeMs=r["phoneTimeMs"] + 86_400_000) for r in readings]
        self.assertEqual([], locate.join(fixes, reboot))
        legacy = [{k: v for k, v in r.items() if k != "elapsedMicros"} for r in readings]
        self.assertEqual([], locate.join(fixes, legacy))
        self.assertEqual([], locate.join([(None, *f[1:]) for f in fixes], readings))
        self.assertEqual([], locate.join([(*f[:4], 80.0, f[5]) for f in fixes], readings))

    def test_only_fixed_address_access_points_heard_by_the_phone(self):
        fixes, readings = survey(walk(tour()), walk(tour(), visit=1))
        def changed(**fields):
            return [dict(r, **fields) for r in readings]
        self.refused("randomized", fixes, changed(localAddress=True))
        self.refused("not recorded", fixes, [{k: v for k, v in r.items() if k != "localAddress"} for r in readings])
        # The phone reports no names, so only the PC's reading can carry one.
        named = dict(readings[0], source="PC Wi-Fi", name="Sample's iPhone")
        self.refused("hotspot", fixes, readings + [named])
        self.refused("Bluetooth", fixes, changed(source="Pixel BLE"))
        self.refused("fixed receiver", fixes, changed(source="PC Wi-Fi"))
        self.assertEqual([], locate.estimate(fixes, changed(source="Wi-Fi")))


class Archive(unittest.TestCase):
    def test_archive_run_is_read_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.db"
            db = sqlite3.connect(path, isolation_level=None)
            lib = Library(db, Path(folder))
            for visit in (0, 1):
                fixes, readings = walk(tour(), visit=visit)
                trip = ("a" if visit == 0 else "b") * 32
                points = [[trip, visit * 1000 + i + 1, wall, lat, lon, accuracy, speed, -1, elapsed]
                          for i, (elapsed, wall, lat, lon, accuracy, speed) in enumerate(fixes)]
                for at in range(0, len(points), 100):  # the phone's batch limit
                    lib.ingest(points[at:at + 100])
                for r in readings:
                    ref = r.pop("ref")
                    lib.record(ref, **r)
            db.close()
            before = path.read_bytes()
            rows = locate.run(path)
            self.assertEqual(["estimate"], [r["status"] for r in rows], rows)
            self.assertEqual("ap", rows[0]["ref"])
            self.assertEqual(before, path.read_bytes())
            missing = Path(folder) / "none.db"
            with self.assertRaises(sqlite3.Error):
                locate.run(missing)
            self.assertFalse(missing.exists())

    def test_collection_records_the_address_type_not_the_address(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        with tempfile.TemporaryDirectory() as folder:
            lib = Library(db, Path(folder))
            log = RadioLog(db, "salt", lib)
            wall = int(time.time() * 1000)
            log.ingest({"aps": [["00:00:5e:00:53:01", 2412, -50, 0, 5, wall, 1],
                                ["02:00:5e:00:53:02", 2412, -50, 0, 6, wall, 1]]})
            stored = [r[0] for r in db.execute("SELECT reading FROM measurements ORDER BY seq")]
        self.assertIn('"localAddress":false', stored[0])
        self.assertIn('"localAddress":true', stored[1])
        self.assertNotIn("00:00:5e", "".join(stored).lower())
