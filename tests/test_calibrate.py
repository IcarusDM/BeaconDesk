import math
import random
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
        gate, t = self.capturing()
        self.assertEqual(gate.sample(t + 1.0, 0.0, 0.0), "aborted")   # silence

    def test_glide_after_a_burst_does_not_pass(self):
        # 0.4 m/s^2 for 0.3 s, a 2 s glide that reads as rest, then braking: about 0.28 m.
        gate, _ = self.capturing()
        gate.packet(c.MIN_PACKETS)
        for k, accel in enumerate([0.0] + [0.4] * 6 + [0.0] * 40 + [0.4] * 6 + [0.0] * 80):
            gate.sample(0.85 + k * 0.05, accel, 0.0)
        self.assertEqual(gate.state, "aborted")

    def test_small_burst_aborts(self):
        # 0.3 m/s^2 for 0.1 s is 0.03 m/s: 0.18 m if the phone then glides.
        gate, t = self.capturing()
        gate.sample(t + 0.05, 0.3, 0.0)
        gate.sample(t + 0.10, 0.3, 0.0)
        self.assertEqual(gate.state, "aborted")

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
        for bad in (c.Reading("aa", 4, 1), c.Reading("aa", 0, 9),
                    c.Reading("aa", 1.0, 1, dist_ft=3.0), c.Reading("aa", 0, 1.0, dist_ft=3.0)):
            with self.assertRaises(ValueError):
                c.solve_anchors([bad], W, H)

    def test_tx_power_calibration(self):
        tx = c.tx_power_from_truth(-65, 10)
        self.assertAlmostEqual(tx, -65 + 20 * math.log10(10 / 3.28084))
        self.assertAlmostEqual(c.rssi_distance(-65, tx), 10)
        with self.assertRaises(ValueError):
            c.tx_power_from_truth(-65, 0)


class Honesty(unittest.TestCase):
    CS_TRUTH = (1.8, 3.8, 4.6)

    def assert_honest(self, anchor, truth):
        if anchor.status == "ok":
            for p, s, t in zip(anchor.position, anchor.std, truth):
                self.assertLessEqual(abs(p - t), 3 * s, anchor)
        else:
            self.assertIsNone(anchor.position)

    def test_reported_sounding_case(self):
        readings = [c.Reading("aa", i, c.SOUNDING, dist_ft=d)
                    for i, d in enumerate((5.7, 3.8, 7.2, 6.1))]
        self.assert_honest(c.solve_anchors(readings, W, H)["aa"], self.CS_TRUTH)

    def test_ok_answers_are_rarely_beyond_three_std(self):
        for tier in (c.UWB, c.SOUNDING, c.RTT, c.RSSI):
            with self.subTest(tier=tier):
                ok, beyond = monte_carlo(tier, 150)
                self.assertLessEqual(beyond, 0.05 * ok, f"{beyond} of {ok}")
                if tier == c.UWB:
                    self.assertGreater(ok, 30)   # not honest merely by saying nothing

    def test_lower_tier_cannot_rescue_or_replace_the_best(self):
        uwb = [c.Reading("aa", i, c.UWB, dist_ft=d)
               for i, d in enumerate((2.96, 5.13, 8.54, 3.63))]   # TR reads 3 ft long
        alone = c.solve_anchors(uwb, W, H)["aa"]
        self.assertEqual(alone.status, "ambiguous")
        extra = c.Reading("aa", 1, c.RSSI, rssi=-62.9)
        self.assertEqual(c.solve_anchors(uwb + [extra], W, H)["aa"], alone)
        # A corner the best tier missed is not filled from a lower one.
        partial = [r for r in measured() if r.corner != 2] + signal(address="aa")
        self.assertIsNone(c.solve_anchors(partial, W, H)["aa"].position)


def monte_carlo(tier, count, seed=13):
    """(ok answers, ok answers beyond 3 std on any axis) for made-up noisy targets."""
    rng = random.Random(seed * 10 + tier)
    ok = beyond = 0
    for _ in range(count):
        truth = (rng.uniform(-4, W + 4), rng.uniform(-2, H + 3), rng.uniform(0.5, 10))
        readings = []
        for i, p in enumerate(CORNERS):
            d = math.dist(truth, p)
            if tier == c.RSSI:
                rssi = -59 - 20 * math.log10(d / c.FT_PER_M) + rng.gauss(0, c.SIGMA_DB)
                readings.append(c.Reading("aa", i, tier, rssi=rssi))
            else:
                dist = max(d + rng.gauss(0, c.TIER_STD[tier]), 0.0)
                readings.append(c.Reading("aa", i, tier, dist_ft=dist))
        anchor = c.solve_anchors(readings, W, H, tx_power={"aa": -59.0})["aa"]
        if anchor.status == "ok":
            ok += 1
            beyond += any(abs(p - t) > 3 * s
                          for p, s, t in zip(anchor.position, anchor.std, truth))
    return ok, beyond


if __name__ == "__main__":
    unittest.main()
