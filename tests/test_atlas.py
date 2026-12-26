import json
import math
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import atlas
import server
from inventory import Inventory


def loop(trip, base, shift=0):
    samples = []
    for x in range(-60, 61, 30):
        for y in range(-60, 61, 30):
            dbm = round(-34 - 24 * math.log10(max(1, math.hypot(x - 14, y + 11))))
            samples.append(
                dict(
                    trip=trip,
                    time=base + len(samples) * 10,
                    lat=40 + y / 111195,
                    lon=-88 + (x + shift) / 85180,
                    accuracy=4,
                    signal=dbm,
                )
            )
    return samples


class SurveyTests(unittest.TestCase):
    def test_weak_fix_only_places_receiver_and_cached_scans_stay_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(":memory:", isolation_level=None)
            self.addCleanup(db.close)
            store = Inventory(db, Path(tmp))
            atlas.prepare(db)
            now = int(time.time())
            assert not atlas.load(db, 1)["receiver"]
            trip = "1" * 32
            store.ingest(
                [
                    [trip, 1, (now - 20) * 1000, 40.0, -88.0, 92, -1, -1],
                    [trip, 2, (now - 10) * 1000, 40.001, -88.002, 6, -1, -1],
                ]
            )
            rough = store.observe(
                "BLE", "123456771234", "Pixel BLE", -51, observed=now - 20, sample_id="nearby/20"
            )
            test = "aabb12345678"
            store.observe("Wi-Fi", test, "PC Wi-Fi", -40, observed=now - 10, sample_id="pc/3")
            store.observe("Wi-Fi", test, "Pixel Wi-Fi", -60, observed=now - 10, sample_id="pixel/1/402")
            store.observe(
                "Wi-Fi", test, "Pixel Wi-Fi", -60, observed=now - 10, sample_id="pixel/legacy/100"
            )
            key = store.observe(
                "Wi-Fi", test, "Pixel Wi-Fi", -70, observed=now - 14, sample_id="pixel/1/443"
            )
            survey = atlas.load(db, 1, now)
            self.assertEqual(2, survey["fixes"])
            self.assertEqual(1, survey["usable"])
            self.assertEqual({rough}, set(survey["coarse"]))
            self.assertNotIn(rough, survey["radios"])
            self.assertEqual(1, survey["radios"][key]["samples"])
            self.assertIsNone(survey["radios"][key]["estimate"])

    def test_usual_estimate_excludes_moved_trip(self):
        visits = loop("first", 0) + loop("second", 500, 3) + loop("third", 1000, -4)
        item = atlas.analyze_tracks({"desk": visits + loop("fourth", 1400, 400)}, 2000)["radios"]["desk"]
        self.assertEqual(3, item["usual"]["visits"])
        self.assertEqual(1, item["usual"]["excluded"])
        self.assertTrue(item["change"])
        self.assertGreater(len(item["usual"]["outline"]), 3)
        self.assertGreater(item["estimate"]["lon"], item["change"]["previous"]["lon"])

    def test_fixed_pc_fills_in_the_side_nobody_walked(self):
        # The transmitter sits at x=14, y=-11. The walk only covers one side of it.
        walk = [p for p in loop("half", 0) if p["lon"] <= -88]
        pc = dict(lat=40 + 20 / 111195, lon=-88 + 60 / 85180, accuracy=4, tolerance=5,
                  signal=-34 - 24 * math.log10(math.hypot(46, 31)))
        self.assertIsNone(atlas.fit_radio(walk))
        fit = atlas.fit_radio(walk, pc)
        self.assertTrue(fit and fit["pc"])
        miss = math.hypot((fit["lon"] + 88) * 85180 - 14, (fit["lat"] - 40) * 111195 + 11)
        self.assertLess(miss, fit["radius"] + 5)

    def test_pc_antenna_is_compared_and_bad_anchor_files_are_ignored(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        db.execute("CREATE TABLE measurements(device TEXT,stamp REAL,reading TEXT)")
        tracks = {}
        for key in "abc":
            tracks[key] = [dict(lat=40, lon=-88, time=1000, accuracy=5, signal=-60)]
            db.execute("INSERT INTO measurements VALUES(?,1001,?)",
                       (key, '{"source":"PC BLE","signal":-52}'))
        rows, compared = atlas.anchor_readings(db, tracks, dict(lat=40, lon=-88))
        self.assertEqual((3, -60, 5), (compared, rows["a"]["signal"], rows["a"]["tolerance"]))
        del tracks["c"]
        rows, _ = atlas.anchor_readings(db, tracks, dict(lat=40, lon=-88))
        self.assertEqual((-52, 10), (rows["a"]["signal"], rows["a"]["tolerance"]))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "anchor.json"
            path.write_text('{"lat": 91, "lon": 0}')
            self.assertIsNone(atlas.read_anchor(path))

    def test_server_reads_its_own_location_and_addresses(self):
        self.assertEqual({"AA:BB:CC:00:11:22"}, server.parse_addresses('"aa-bb-cc-00-11-22","x"'))
        spot = server.parse_location('{"lat":40,"lon":-88,"accuracy":96}')
        self.assertTrue(spot["auto"])
        self.assertIsNone(server.parse_location(""))
        self.assertIsNone(server.parse_location('{"lat":40,"lon":-88,"accuracy":0}'))

    def test_phone_measured_server_position_keeps_its_error(self):
        self.assertEqual(12.0, atlas.measured_anchor(dict(lat=40, lon=-88, accuracy=12))["accuracy"])
        for bad in (dict(lat=40, lon=-88), dict(lat=40, lon=-88, accuracy=60), dict(lat=40, lon=-88, accuracy="5")):
            self.assertIsNone(atlas.measured_anchor(bad))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "anchor.json"
            path.write_text('{"lat": 40, "lon": -88, "accuracy": 12}')
            self.assertEqual(12.0, atlas.read_anchor(path)["accuracy"])

    def test_one_fixed_point_never_maps_a_transmitter(self):
        radio = [
            dict(lat=40, lon=-88, time=i, accuracy=6, signal=-60 - i % 9, trip="sit") for i in range(60)
        ]
        out = atlas.analyze_tracks({"a": radio, "b": radio}, 64)
        self.assertIsNone(out["radios"]["a"]["estimate"])
        self.assertEqual([], out["links"])
        self.assertEqual([], out["radios"]["a"]["flags"])

    def test_repeated_receiver_paths_make_reviewable_links(self):
        def walk():
            return [
                dict(
                    time=trip * 1000 + i * 30,
                    lat=40 + i * 0.002,
                    lon=-88,
                    accuracy=8,
                    signal=-64,
                    trip=str(trip),
                )
                for trip in range(2)
                for i in range(6)
            ]

        out = atlas.analyze_tracks({"one": walk(), "two": walk()}, 3000)
        self.assertGreaterEqual(out["links"][0]["score"], 65)
        self.assertEqual("two", out["radios"]["one"]["peers"][0]["id"])
        self.assertTrue(out["radios"]["two"]["flags"])
        self.assertTrue(out["zones"])
        self.assertIsNone(out["radios"]["two"]["estimate"])

    def test_movement_group_is_explainable_and_reversible(self):
        pairs = [
            dict(a="c", b="b", score=75),
            dict(a="a", b="b", score=80),
            dict(a="c", b="d", score=36),
        ]
        result = atlas.movement_groups(pairs)
        self.assertEqual([dict(ids=["a", "b", "c"])], result)
        self.assertEqual([], atlas.movement_groups(pairs[-1:]))


def forget():
    cache = getattr(atlas, "_solved", None)
    if cache is not None:
        cache.clear()


def two_visits(north=0):
    rows = loop("first", 0) + loop("second", 500, 12)
    return [dict(p, lat=p["lat"] + north / 111195) for p in rows]


def counted():
    return patch.object(atlas, "estimate", wraps=atlas.estimate)


def inputs(solver):
    return [repr(call.args) for call in solver.call_args_list]


class SolverWorkTests(unittest.TestCase):
    """Bound the solver work by counting calls, never by timing."""

    def setUp(self):
        forget()
        self.addCleanup(forget)

    def test_unchanged_reload_does_no_solver_work(self):
        tracks = {"a": two_visits(), "b": two_visits(1000)}
        first = atlas.analyze_tracks(tracks, 2000)
        self.assertTrue(first["radios"]["a"]["estimate"])
        with counted() as solver:
            again = atlas.analyze_tracks(tracks, 2000)
        self.assertEqual(0, solver.call_count)
        self.assertEqual(first, again)

    def test_identical_inputs_are_solved_once(self):
        with counted() as solver:
            atlas.analyze_tracks({"a": two_visits()}, 2000)
        alone = solver.call_count
        self.assertEqual(alone, len(set(inputs(solver))))
        forget()
        with counted() as solver:
            out = atlas.analyze_tracks({"a": two_visits(), "b": two_visits()}, 2000)
        self.assertEqual(alone, solver.call_count)
        self.assertEqual(out["radios"]["a"]["estimate"], out["radios"]["b"]["estimate"])

    def test_new_sample_re_solves_only_the_fits_it_changes(self):
        tracks = {"a": two_visits(), "b": two_visits(1000)}
        with counted() as solver:
            atlas.analyze_tracks(tracks, 2000)
        before = set(inputs(solver))
        tracks["a"] = tracks["a"] + [dict(tracks["a"][-1], time=900, signal=-35)]
        with counted() as solver:
            atlas.analyze_tracks(tracks, 2000)
        # The whole survey and the current visit changed. The past visit did not.
        self.assertIn(solver.call_count, (1, 2))
        self.assertFalse(before & set(inputs(solver)))
        for call in solver.call_args_list:
            self.assertTrue(all(p["lat"] < 40.005 for p in call.args[0]))

    def test_cached_results_match_uncached_and_cannot_be_corrupted(self):
        pc = dict(lat=40 + 20 / 111195, lon=-88 + 60 / 85180, accuracy=4, tolerance=5, signal=-75)
        tracks = {"a": two_visits()}
        for anchors in ({}, {"a": pc}, {"a": dict(pc, signal=-50)}):
            with patch.object(atlas, "_CACHE_SIZE", 0):
                plain = atlas.analyze_tracks(tracks, 2000, anchors)
            forget()
            warm = atlas.analyze_tracks(tracks, 2000, anchors)
            self.assertEqual(plain, warm)
            item = warm["radios"]["a"]
            item["estimate"]["outline"][0][0] = 0
            item["estimate"]["radius"] = 0
            item["usual"]["outline"].clear()
            self.assertEqual(plain, atlas.analyze_tracks(tracks, 2000, anchors))

    def test_anchor_is_part_of_the_cache_key(self):
        pc = dict(lat=40 + 20 / 111195, lon=-88 + 60 / 85180, accuracy=4, tolerance=5, signal=-75)
        points = loop("only", 0)
        atlas.fit_radio(points, pc)
        for key, value in (("lat", 40), ("lon", -88), ("accuracy", 9), ("signal", -60), ("tolerance", 10)):
            with self.subTest(key=key), counted() as solver:
                atlas.fit_radio(points, dict(pc, **{key: value}))
                self.assertGreaterEqual(solver.call_count, 1)

    def test_cache_is_bounded_and_keeps_the_recently_used(self):
        def visit(north):
            return [dict(p, lat=p["lat"] + north / 111195) for p in loop("only", 0)]

        with patch.object(atlas, "_CACHE_SIZE", 2), counted() as solver:
            for north in (0, 1000, 0, 2000, 0):
                atlas.fit_radio(visit(north))
            self.assertEqual(3, solver.call_count)
            atlas.fit_radio(visit(1000))
            self.assertEqual(4, solver.call_count)
            self.assertEqual(2, len(atlas._solved))


class ClickedPositionTests(unittest.TestCase):
    """A hand-placed PC point carries the accuracy of the zoom it was clicked at."""

    def saved(self, payload):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "anchor.json"
            path.write_text(json.dumps(payload))
            return atlas.read_anchor(path)

    def test_click_keeps_its_accuracy_across_a_restart(self):
        for accuracy in (4, 60, 5000):
            with self.subTest(accuracy=accuracy):
                spot = atlas.clicked_anchor(dict(lat=40, lon=-88, accuracy=accuracy))
                self.assertEqual(accuracy, spot["accuracy"])
                self.assertEqual(spot, self.saved(spot))

    def test_click_without_accuracy_is_unchanged(self):
        self.assertEqual(dict(lat=40.0, lon=-88.0), atlas.clicked_anchor(dict(lat=40, lon=-88)))
        self.assertEqual(dict(lat=40.0, lon=-88.0), self.saved(dict(lat=40, lon=-88)))

    def test_bad_click_is_refused(self):
        for bad in (
            None,
            {},
            dict(lat=40),
            dict(lat=91, lon=-88, accuracy=4),
            *(dict(lat=40, lon=-88, accuracy=v) for v in (0, -1, "4", True, float("nan"), float("inf"))),
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(atlas.clicked_anchor(bad))

    def test_rough_click_stays_out_of_the_fits(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""CREATE TABLE fixes(stamp INTEGER,trip TEXT,lat REAL,lon REAL,accuracy REAL,speed REAL);
            CREATE TABLE endpoints(id TEXT PRIMARY KEY,protocol TEXT);
            CREATE TABLE measurements(device TEXT,stamp REAL,reading TEXT,sample_id TEXT);""")
        db.execute("INSERT INTO fixes VALUES(100000,'a',40,-88,8,0)")
        spot = atlas.clicked_anchor(dict(lat=40, lon=-88, accuracy=60))
        with patch.object(atlas, "anchor_readings", side_effect=AssertionError("used")):
            self.assertEqual(spot, atlas.load(db, 1, 101, spot)["anchor"])
