import contextlib
import io
import math
import random
import unittest

import locate
from locate import Range, Tracker, solve

TV = locate.tv_anchors(65)
ROOM = locate.ROOM_ANCHORS
TIMING = ("solve_us", "solve_max_us")


def exact(anchors, point, std=0.1, t=0.0):
    return [Range(a, math.dist(a, point), std, t) for a in anchors]


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = locate.main(argv)
    return code, out.getvalue()


class GeometryTest(unittest.TestCase):
    def test_screen_size(self):
        w, h = locate.screen_size(65)
        self.assertAlmostEqual(math.hypot(w, h), 65 / 12)
        self.assertAlmostEqual(w / h, 16 / 9)
        self.assertEqual({a[2] for a in TV}, {0.0})
        for bad in (0, -5, math.nan, math.inf):
            with self.assertRaises(ValueError):
                locate.screen_size(bad)


class SolveTest(unittest.TestCase):
    def assertNear(self, got, want, places=3):
        self.assertIsNotNone(got)
        for a, b in zip(got, want):
            self.assertAlmostEqual(a, b, places=places)

    def assertAmbiguous(self, fix):
        self.assertEqual(fix.status, "ambiguous")
        self.assertIsNone(fix.position)
        self.assertTrue(fix.reason)

    def test_exact_ranges_recover_a_point(self):
        rng = random.Random(3)
        for anchors in (ROOM, TV):
            for _ in range(40):
                point = (rng.uniform(-8, 8), rng.uniform(-2, 4), rng.uniform(2, 20))
                fix = solve(exact(anchors, point, 0.01))
                self.assertEqual(fix.status, "ok", fix.reason)
                self.assertNear(fix.position, point)
                self.assertTrue(all(s > 0 for s in fix.std))

    def test_uncertainty_follows_range_noise(self):
        tight = solve(exact(ROOM, (2, 1, 9), 0.1))
        loose = solve(exact(ROOM, (2, 1, 9), 2.0))
        self.assertTrue(all(b > 5 * a for a, b in zip(tight.std, loose.std)))

    def test_weights_favour_the_precise_ranges(self):
        ranges = exact(ROOM, (2, 1, 9), 0.1)
        bad = Range(ROOM[0], ranges[0].dist + 4, 20.0)
        fix = solve([bad, *ranges[1:]])
        self.assertNear(fix.position, (2, 1, 9), places=1)

    def test_fewer_than_four_anchors_is_ambiguous(self):
        for count in range(4):
            self.assertAmbiguous(solve(exact(TV[:count], (1, 1, 6))))
        repeated = exact(TV[:3], (1, 1, 6))
        self.assertAmbiguous(solve(repeated + repeated))

    def test_coplanar_without_side_constraint_is_ambiguous(self):
        self.assertAmbiguous(solve(exact(TV, (1, 1, 6)), z_min=None))

    def test_coplanar_plane_inside_the_room_keeps_both_roots_ambiguous(self):
        shelf = [(x, y, 5.0) for x in (-3, 3) for y in (-2, 2)]
        self.assertAmbiguous(solve(exact(shelf, (1, 1, 8))))

    def test_collinear_anchors_are_ambiguous(self):
        line = [(float(x), 0.0, 0.0) for x in range(4)]
        self.assertAmbiguous(solve(exact(line, (1, 2, 6))))

    def test_mirror_root_behind_the_wall_is_dropped(self):
        point = (1.5, 0.5, 6.0)
        fix = solve(exact(TV, point, 0.05))
        self.assertEqual(fix.status, "ok", fix.reason)
        self.assertNear(fix.position, point)
        self.assertTrue(any(math.dist(m, (1.5, 0.5, -6.0)) < 0.01 for m in fix.dropped))

    def test_target_on_the_anchor_plane_is_not_claimed_as_precise(self):
        near = solve(exact(TV, (1, 0.5, 0.0), 0.2))
        far = solve(exact(TV, (1, 0.5, 6.0), 0.2))
        if near.status == "ok":
            self.assertGreater(near.std[2], 2 * far.std[2])
            self.assertGreater(near.std[2], 0.5)

    def test_noisy_near_plane_errors_stay_within_stated_uncertainty(self):
        rng, inside, total = random.Random(8), 0, 0
        for _ in range(200):
            point = (rng.uniform(-3, 3), rng.uniform(-2, 2), rng.uniform(0, 1))
            ranges = [Range(a, max(0.0, math.dist(a, point) + rng.gauss(0, 0.2)), 0.2) for a in TV]
            fix = solve(ranges)
            if fix.status == "ok":
                total += 1
                self.assertGreaterEqual(fix.position[2], 0)
                inside += abs(fix.position[2] - point[2]) <= 2 * fix.std[2]
        self.assertGreater(total, 100)
        self.assertGreater(inside / total, 0.9)

    def test_outlier_is_rejected(self):
        point = (2, 1, 9)
        ranges = exact(ROOM, point, 0.3)
        ranges[2] = Range(ROOM[2], ranges[2].dist + 15, 0.3)
        fix = solve(ranges)
        self.assertEqual(fix.rejected, (2,))
        self.assertNear(fix.position, point, places=1)

    def test_bad_input_is_rejected(self):
        good = exact(ROOM, (2, 1, 9))
        for dist, std in ((math.nan, 1), (math.inf, 1), (-1, 1), (1e9, 1), (5, 0), (5, -1),
                          (5, math.nan)):
            with self.assertRaises(ValueError):
                solve([*good, Range(ROOM[0], dist, std)])
        for anchor in ((math.nan, 0, 0), (1e9, 0, 0), (0, 0)):
            with self.assertRaises(ValueError):
                solve([*good, Range(anchor, 5, 1)])
        tracker = Tracker()
        self.assertEqual(tracker.update(Range(ROOM[0], -1, 1)).status, "rejected")
        self.assertEqual(tracker.update(Range(ROOM[0], 5, 1, math.nan)).status, "rejected")


def feed(tracker, speed, start, end, noise=0.3, seed=5, offset=(0, 0, 0)):
    """Round robin over the room anchors at 60 readings a second."""
    rng, results = random.Random(seed), []
    for k in range(int(start * 60), int(end * 60)):
        t, a = k / 60, ROOM[k % len(ROOM)]
        where = tuple(c + o for c, o in zip(locate.truth(speed, t), offset))
        dist = max(0.0, math.dist(where, a) + rng.gauss(0, noise))
        results.append((tracker.update(Range(a, dist, noise, t)), where))
    return results


class TrackerTest(unittest.TestCase):
    def test_fast_target_stays_tracked(self):
        tracker = Tracker()
        results = feed(tracker, 30.0, 0, 20)[120:]
        self.assertEqual(tracker.losses, 0)
        self.assertTrue(all(e.position for e, _ in results))
        errors = sorted(math.dist(e.position, w) for e, w in results)
        self.assertLess(errors[len(errors) // 2], 1.0)
        self.assertLess(errors[-1], 3.0)
        last = results[-1][0]
        self.assertAlmostEqual(math.hypot(*last.velocity), 30, delta=8)
        self.assertTrue(all(s > 0 for s in (*last.std, *last.velocity_std)))

    def test_lost_track_is_counted_and_recovers(self):
        tracker = Tracker()
        feed(tracker, 0.0, 0, 3)
        moved = feed(tracker, 0.0, 3, 8, offset=(-12, 0, 8))
        self.assertGreaterEqual(tracker.losses, 1)
        estimate, where = moved[-1]
        self.assertLess(math.dist(estimate.position, where), 1.0)

    def test_gap_loses_the_track_then_recovers(self):
        tracker = Tracker()
        feed(tracker, 4.0, 0, 3)
        resumed = feed(tracker, 4.0, 10, 13)
        self.assertEqual(resumed[0][0].status, "lost")
        self.assertEqual(tracker.losses, 1)
        self.assertLess(math.dist(resumed[-1][0].position, resumed[-1][1]), 1.0)

    def test_single_outlier_and_old_reading_do_not_move_the_track(self):
        tracker = Tracker()
        estimate, where = feed(tracker, 0.0, 0, 3)[-1]
        wild = tracker.update(Range(ROOM[0], 200, 0.3, 3.0))
        self.assertEqual(wild.status, "rejected")
        self.assertLess(math.dist(wild.position, estimate.position), 0.5)
        self.assertEqual(tracker.update(Range(ROOM[0], 5, 0.3, 1.0)).reason, "out of order")
        self.assertEqual(tracker.losses, 0)

    def test_no_track_from_three_anchors(self):
        tracker = Tracker()
        for k in range(30):
            estimate = tracker.update(Range(ROOM[k % 3], 10, 1, k / 30))
            self.assertIsNone(estimate.position)
        self.assertEqual(estimate.status, "searching")

    def test_tv_anchors_never_put_the_target_behind_the_wall(self):
        tracker = Tracker()
        for r in locate.readings(TV, 10.0, "rssi", 2, 10, 10):
            estimate = tracker.update(r)
            if estimate.position:
                self.assertGreaterEqual(estimate.position[2], 0)


class SimulateTest(unittest.TestCase):
    def test_print_table(self):
        code, output = run(["--simulate"])
        self.assertEqual(code, 0)
        self.assertIn("SIMULATED", output)
        print("\n" + output, flush=True)

    def test_seed_makes_results_repeatable(self):
        def rows(seed):
            return [{k: v for k, v in row.items() if k not in TIMING}
                    for row in locate.simulate(seed, seconds=5, speeds=(0.0, 20.0))]
        first = rows(4)
        self.assertEqual(first, rows(4))
        self.assertNotEqual(first, rows(5))

    def test_low_noise_room_keeps_every_speed(self):
        for row in locate.simulate(seconds=15):
            if row["layout"] == "room" and row["noise"] == "low":
                self.assertEqual(row["losses"], 0, row)
                self.assertGreater(row["tracked_pct"], 99, row)
                self.assertLess(row["p95_ft"], 2.0, row)

    def test_bad_arguments(self):
        self.assertEqual(run([])[0], 2)
        for argv in (["--simulate", "--seconds", "nan"], ["--simulate", "--rate", "0"],
                     ["--simulate", "--speeds", "fast"], ["--simulate", "--speeds", "-1"]):
            with self.assertRaises(SystemExit):
                run(argv)


if __name__ == "__main__":
    unittest.main()
