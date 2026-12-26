# tests/test_positioning.py
import math
import unittest

from positioning import estimate


def fix(x, y, signal=None, accuracy=3):
    if signal is None:
        signal = -35 - 23 * math.log10(max(1, math.hypot(x - 12, y + 8)))
    return dict(
        lat=40 + y / 111195,
        lon=-88 + x / 85180,
        accuracy=accuracy,
        signal=signal,
        time=1700000000 + x + y,
        trip="walk",
    )


def survey():
    return [fix(x, y) for x in range(-60, 61, 30) for y in range(-60, 61, 30)]


class PositioningTests(unittest.TestCase):
    def test_offset_source_and_area(self):
        result = estimate(survey())
        self.assertIsNotNone(result)
        x = (result["lon"] + 88) * 85180
        y = (result["lat"] - 40) * 111195
        self.assertLess(math.hypot(x - 12, y + 8), 8)
        self.assertGreaterEqual(result["radius"], 3)
        self.assertLess(result["radius"], 60)
        self.assertEqual(len(result["outline"]), 4)
        self.assertEqual(result["count"], 25)
        self.assertIn(result["confidence"], ("low", "medium", "high"))
        self.assertTrue(result["method"])

    def test_outliers_and_repeated_stops(self):
        points = survey() + [fix(5000, 5000, -20), fix(100, 100, -30, 200)]
        points += [fix(-60, -60, -10)] * 100
        result = estimate(points)
        self.assertIsNotNone(result)
        self.assertLessEqual(result["count"], 25)
        self.assertLess(abs(result["lon"] + 88) * 85180, 25)
        self.assertLess(abs(result["lat"] - 40) * 111195, 25)
        for lat, lon in result["outline"]:
            self.assertLess(abs(lat - 40) * 111195, 65)
            self.assertLess(abs(lon + 88) * 85180, 65)

    def test_rejects_uninformative_surveys(self):
        for points in (
            [],
            survey()[:3],
            [fix(0, 0)] * 20,
            [fix(x, x) for x in range(0, 100, 10)],
            [fix(x, x % 2) for x in range(0, 100, 9)],
            [dict(p, signal=-65) for p in survey()],
            [dict(p, accuracy=90) for p in survey()],
        ):
            with self.subTest(points=points[:1]):
                self.assertIsNone(estimate(points))

    def test_invalid_fixes_are_ignored(self):
        bad = [None, {}, fix(0, 0, float("nan")), dict(fix(0, 0), lat=91)]
        self.assertEqual(estimate(bad + survey()), estimate(survey()))
