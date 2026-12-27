import math
import unittest

import calibrate as c

W, H = c.screen_size(65)
CORNERS = c.corner_positions(W, H)
TARGET = (1.5, 1.0, 5.0)   # made up


def measured(tier=c.UWB, target=TARGET, std=0.1, address="aa", repeats=3):
    return [c.Reading(address, i, tier, dist_ft=math.dist(target, p), std_ft=std)
            for i, p in enumerate(CORNERS) for _ in range(repeats)]


def signal(target=TARGET, tx=-59.0, address="bb"):
    return [c.Reading(address, i, c.RSSI,
                      rssi=tx - 20 * math.log10(math.dist(target, p) / c.FT_PER_M))
            for i, p in enumerate(CORNERS) for _ in range(3)]


def feed(gate, start, seconds, accel=0.05, rate=0.02, step=0.05):
    for k in range(int(round(seconds / step)) + 1):
        gate.sample(start + k * step, accel, rate)
    return start + seconds


class Screen(unittest.TestCase):
    def test_sizes(self):
        self.assertAlmostEqual(math.hypot(W, H) * 12, 65)
        self.assertAlmostEqual(W / H, 16 / 9)
        w, h = c.screen_size(34, "21:9")
        self.assertAlmostEqual(math.hypot(w, h) * 12, 34)
        self.assertAlmostEqual(w / h, 21 / 9)
        self.assertEqual(c.screen_size(width_ft=4, height_ft=2), (4.0, 2.0))
        for bad in ({}, {"diagonal_in": -1}, {"diagonal_in": 50, "aspect": "4:3"},
                    {"width_ft": 4}, {"diagonal_in": 50, "width_ft": 4, "height_ft": 2}):
            with self.assertRaises(ValueError):
                c.screen_size(**bad)

    def test_corner_order(self):
        z = 0.125
        self.assertEqual(c.corner_positions(4, 2), ((0, 0, z), (4, 0, z), (4, 2, z), (0, 2, z)))


class Gate(unittest.TestCase):
    def capturing(self):
        gate = c.StillGate()
        t = feed(gate, 0.0, 0.8)
        self.assertEqual(gate.state, "capturing")
        return gate, t

    def test_needs_stillness_first(self):
        gate = c.StillGate()
        feed(gate, 0.0, 0.7)
        gate.sample(0.75, 0.3, 0.0)       # not still, but no abort before capture
        feed(gate, 0.8, 0.7)
        self.assertEqual(gate.state, "settling")

    def test_passes_with_packets(self):
        gate, t = self.capturing()
        gate.packet(c.MIN_PACKETS)
        feed(gate, t, 6.0)
        self.assertEqual(gate.state, "passed")

    def test_fails_without_packets(self):
        gate = c.StillGate()
        gate.packet(100)                  # before capture: not counted
        t = feed(gate, 0.0, 0.8)
        feed(gate, t, 6.0)
        self.assertEqual((gate.state, gate.reason), ("failed", "too few packets"))

    def test_aborts(self):
        for accel, rate in ((0.5, 0.0), (0.0, 0.3)):
            gate, t = self.capturing()
            self.assertEqual(gate.sample(t + 0.05, accel, rate), "aborted")
        gate, t = self.capturing()
        feed(gate, t + 0.05, 1.0, accel=0.4)   # under the peak limit, but it travels
        self.assertEqual(gate.state, "aborted")
        self.assertGreater(gate.displacement, 0.05)
        gate, t = self.capturing()
        self.assertEqual(gate.sample(t + 1.0, 0.0, 0.0), "aborted")   # silence

    def test_bad_samples(self):
        gate = c.StillGate()
        gate.sample(1.0, 0, 0)
        for sample in ((0.5, 0, 0), (2.0, math.nan, 0), (2.0, -1, 0)):
            with self.assertRaises(ValueError):
                gate.sample(*sample)


class Anchors(unittest.TestCase):
    def one(self, readings, **kw):
        (anchor,) = c.solve_anchors(readings, W, H, **kw).values()
        return anchor

    def test_measured_distances_give_a_position_with_std(self):
        for tier in (c.UWB, c.SOUNDING, c.RTT):
            anchor = self.one(measured(tier))
            self.assertEqual((anchor.status, anchor.tier), ("ok", tier))
            self.assertLess(math.dist(anchor.position, TARGET), 0.1)
            self.assertTrue(all(s > 0 for s in anchor.std))
        best = self.one(measured())
        self.assertEqual((best.status, best.tier, best.note), ("ok", c.UWB, ""))
        self.assertGreaterEqual(best.position[2], 0)

    def test_best_tier_dominates(self):
        wrong = signal((8.0, 1.0, 10.0), address="aa")
        anchor = self.one(measured() + wrong)
        self.assertEqual((anchor.status, anchor.tier), ("ok", c.UWB))
        self.assertLess(math.dist(anchor.position, TARGET), 0.5)

    def test_signal_strength_alone_is_not_precise(self):
        anchor = self.one(signal((3.0, 1.0, 10.0)))
        self.assertEqual((anchor.status, anchor.position, anchor.std), ("ambiguous", None, None))
        self.assertIn("poor", anchor.note)

    def test_nothing_behind_the_wall(self):
        anchor = self.one(measured(target=(1.0, 1.0, -5.0)))
        self.assertTrue(anchor.position is None or anchor.position[2] >= 0)

    def test_moving_address_is_dropped_and_others_stay(self):
        moving = [c.Reading("cc", i, c.RSSI, rssi=v) for i in range(4) for v in (-40, -70)]
        found = c.solve_anchors(measured() + moving, W, H)
        self.assertEqual((found["cc"].status, found["cc"].position), ("moving", None))
        self.assertEqual(found["aa"].status, "ok")

    def test_missing_corner(self):
        anchor = self.one([r for r in measured() if r.corner != 2])
        self.assertEqual((anchor.status, anchor.position), ("ambiguous", None))

    def test_unusable_values(self):
        for rssi in (None, math.nan, -1e9):
            anchor = self.one([c.Reading("aa", i, c.RSSI, rssi=rssi) for i in range(4)])
            self.assertIsNone(anchor.position)
        for bad in (c.Reading("aa", 4, 1), c.Reading("aa", 0, 9)):
            with self.assertRaises(ValueError):
                c.solve_anchors([bad], W, H)

    def test_tx_power_calibration(self):
        tx = c.tx_power_from_truth(-65, 10)
        self.assertAlmostEqual(tx, -65 + 20 * math.log10(10 / 3.28084))
        self.assertAlmostEqual(c.rssi_distance(-65, tx), 10)
        with self.assertRaises(ValueError):
            c.tx_power_from_truth(-65, 0)


if __name__ == "__main__":
    unittest.main()
