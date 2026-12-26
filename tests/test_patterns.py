import unittest

from patterns import analyze


def route(offset=0, trip="out", positions=(0, 1, 2, 3)):
    return [
        dict(time=offset + i * 30, lat=40 + x * 0.002, lon=-90, accuracy=10, signal=-65, trip=trip)
        for i, x in enumerate(positions)
    ]


class PatternTests(unittest.TestCase):
    def test_stationary_overlap_and_jitter(self):
        rows = route(positions=(0, 0.05, -0.04, 0) * 10)
        self.assertEqual(analyze({"a": rows, "b": rows}, 2000), {"links": [], "zones": [], "flags": {}})

    def test_separate_visits_without_joint_movement(self):
        rows = [route(i * 600, str(i), [i])[0] for i in range(4)]
        self.assertFalse(analyze({"a": rows, "b": rows}, 2000)["links"])

    def test_repeated_travel_and_zones(self):
        rows = route() + route(900, "back", (3, 2, 1, 0))
        result = analyze({"a": rows, "b": [dict(r, time=r["time"] + 1) for r in rows]}, 1100)
        self.assertEqual(len(result["links"]), 1)
        link = result["links"][0]
        self.assertEqual(2, len(link["paths"]))
        self.assertTrue(all(len(segment) >= 3 for segment in link["paths"]))
        self.assertEqual((link["a"], link["b"]), ("a", "b"))
        self.assertTrue(0 < link["score"] <= 100)
        self.assertIn("2 runs", " ".join(link["reasons"]))
        self.assertEqual(set(result["flags"]), {"a", "b"})
        self.assertEqual(len(result["zones"]), 4)
        self.assertTrue(all(z["ids"] == ["a", "b"] and z["radius"] >= 10 for z in result["zones"]))

    def test_crowds_and_ubiquity(self):
        rows = route()
        self.assertFalse(analyze({i: rows for i in range(20)}, 2000)["links"])
        baseline = analyze({"a": rows, "b": rows}, 2000)["links"][0]
        extra = route(300, "other", range(7))
        result = analyze({"a": rows + extra, "b": rows, "c": extra}, 2000)
        link = next(x for x in result["links"] if x["b"] == "b")
        self.assertLess(link["score"], baseline["score"])

    def test_unmatched_inaccurate_and_future_fixes(self):
        for change in (dict(accuracy=200), dict(lon=-89), dict(trip="other")):
            self.assertFalse(
                analyze({"a": route(), "b": [dict(r, **change) for r in route()]}, 2000)["links"]
            )
        self.assertFalse(analyze({"a": route(), "b": route()}, 30)["links"])
