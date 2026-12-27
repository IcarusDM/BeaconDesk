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


class ReviewSolveTest(unittest.TestCase):
    def outlier_trials(self, anchors, bad, trials=80):
        rng, fixes = random.Random(11), []
        for _ in range(trials):
            point = (rng.uniform(-10, 10), rng.uniform(-2, 4), rng.uniform(3, 22))
            ranges = [Range(a, max(0.0, math.dist(a, point) + rng.gauss(0, 0.3)), 0.3)
                      for a in anchors]
            for i in rng.sample(range(len(anchors)), bad):
                ranges[i] = Range(anchors[i], ranges[i].dist + rng.uniform(8, 30), 0.3)
            fixes.append((solve(ranges), point))
        return fixes

    def overconfident(self, fixes):
        ok = [(f, p) for f, p in fixes if f.status == "ok"]
        wrong = sum(any(abs(a - b) > 4 * s for a, b, s in zip(f.position, p, f.std))
                    for f, p in ok)
        return len(ok), wrong / max(len(ok), 1)

    def test_doubtful_outlier_choice_is_not_claimed_as_certain(self):
        for count, bad in ((5, 1), (6, 2)):
            answered, share = self.overconfident(self.outlier_trials(ROOM[:count], bad))
            self.assertGreater(answered, 40, (count, bad))
            self.assertLess(share, 0.05, (count, bad))

    def test_one_outlier_does_not_block_its_own_rejection(self):
        fixes = self.outlier_trials(ROOM, 1)
        self.assertEqual(sum("behind" in f.reason for f, _ in fixes), 0)
        self.assertGreater(sum(f.status == "ok" for f, _ in fixes), 76)

    def test_target_on_the_anchor_plane_has_a_wide_but_finite_height(self):
        fix = solve(exact(TV, (1, 0.5, 0.0), 0.2))
        self.assertEqual(fix.status, "ok", fix.reason)
        self.assertTrue(0.5 < fix.std[2] < 3, fix.std)

    def test_height_uncertainty_matches_the_scatter_away_from_the_plane(self):
        rng, errors, stated = random.Random(4), [], []
        for _ in range(150):
            ranges = [Range(a, math.dist(a, (1, 0.5, 8)) + rng.gauss(0, 0.05), 0.05) for a in TV]
            fix = solve(ranges)
            if fix.status != "ok":   # four ranges that misfit are withheld
                continue
            errors.append((fix.position[2] - 8) ** 2)
            stated.append(fix.std[2] ** 2)
        self.assertGreater(len(errors), 135)
        # Never overconfident; one spare range makes it a little wide.
        self.assertTrue(0.9 < math.sqrt(sum(stated) / sum(errors)) < 1.4)

    def test_collinear_anchors_are_named(self):
        line = [(float(x), 0.0, 0.0) for x in range(4)]
        self.assertEqual(solve(exact(line, (1, 2, 6))).reason, "anchors are on one line")


def still(tracker, point, start, end, rng, anchors=None, rate=60, noise=0.3):
    anchors = anchors or ROOM
    out = []
    for k in range(int(start * rate), int(end * rate)):
        a = anchors[k % len(anchors)]
        dist = max(0.0, math.dist(point, a) + rng.gauss(0, noise))
        out.append(tracker.update(Range(a, dist, noise, k / rate)))
    return out


class ReviewTrackerTest(unittest.TestCase):
    def test_jump_is_noticed_and_recovered_from(self):
        first, second = (-6.3, 2.2, 18.7), (9.7, 1.7, 4.8)
        for seed in range(5):
            rng, tracker = random.Random(seed), Tracker()
            still(tracker, first, 0, 5, rng)
            after = still(tracker, second, 5, 12, rng)
            self.assertGreaterEqual(tracker.losses, 1, seed)
            self.assertLess(math.dist(after[-1].position, second), 2.0, seed)

    def test_dash_then_dead_stop_recovers(self):
        wrong = []
        for seed in range(10):
            rng, tracker = random.Random(seed), Tracker()
            for k in range(int((3 + 28 / 30 + 5.5) * 60)):
                t, a = k / 60, ROOM[k % 6]
                where = (min(14.0, max(-14.0, -14 + 30 * (t - 3))), 0, 14)
                dist = max(0.0, math.dist(where, a) + rng.gauss(0, 1.0))
                end = tracker.update(Range(a, dist, 1.0, t))
            if end.position is None or any(abs(p - q) > 4 * d for p, q, d in
                                           zip(end.position, where, end.std)):
                wrong.append(seed)
        self.assertEqual(wrong, [])

    def test_refused_readings_widen_the_stated_uncertainty(self):
        rng, tracker = random.Random(2), Tracker()
        before = still(tracker, (2, 1, 9), 0, 3, rng)[-1]
        for k, a in enumerate(ROOM[:3]):
            after = tracker.update(Range(a, math.dist((2, 1, 9), a) + 12, 0.3, 3 + k / 60))
        self.assertGreater(math.hypot(*after.std), 2 * math.hypot(*before.std))

    def test_slow_scans_still_start_a_track(self):
        point = (1, 0.5, 8)
        for anchors, rate in ((TV, 4), (TV, 2), (ROOM, 3)):   # readings a second in all
            results = still(Tracker(), point, 0, 30, random.Random(1), anchors, rate)
            found = [e for e in results if e.position]
            self.assertGreater(len(found), len(results) / 4, (len(anchors), rate))
            inside = sum(all(abs(p - q) <= 3 * d for p, q, d in zip(e.position, point, e.std))
                         for e in found)
            self.assertGreater(inside / len(found), 0.95, (len(anchors), rate))

    def test_too_slow_to_start_says_why(self):
        end = still(Tracker(), (1, 0.5, 8), 0, 30, random.Random(1), TV, 0.5)[-1]
        self.assertIsNone(end.position)
        self.assertIn("in the last", end.reason)

    def test_short_reading_does_not_count_as_extra_precise(self):
        def pull(share, claimed):
            tracker = Tracker()
            b = still(tracker, (2, 1, 9), 0, 1, random.Random(3), noise=2.0)[-1]
            ahead = tuple(p + v / 60 for p, v in zip(b.position, b.velocity))
            true = math.dist(ahead, ROOM[2])
            reading = Range(ROOM[2], share * true, claimed * true, b.t + 1 / 60)
            return math.dist(tracker.update(reading).position, ahead)
        # 30% short and claiming 10% of itself must pull as hard as 30% long with
        # 10% of the real distance: the same error with the same doubt.
        self.assertAlmostEqual(pull(0.7, 0.07), pull(1.3, 0.1), places=6)


class ReviewHonestyTest(unittest.TestCase):
    def test_coverage_is_per_axis(self):
        self.assertFalse(locate.covered((0, 0, 0), (1, 10, 10), (3, 0, 0)))
        self.assertTrue(locate.covered((0, 0, 0), (1, 10, 10), (1.9, 19, 0)))

    def test_within_bound_share_and_lag_dash(self):
        rows = locate.simulate(seconds=10, speeds=(20.0,))
        for row in rows:
            self.assertLessEqual(row["within_pct"], row["tracked_pct"])
            if row["median_ft"] is not None and row["median_ft"] > 3:
                self.assertIsNone(row["lag_ms"], row)
        self.assertIn("within3ft%", locate.table(rows))


class SecondReviewTest(unittest.TestCase):
    def test_four_disagreeing_ranges_are_not_a_position(self):
        ranges = [Range(a, d, 0.3) for a, d in zip(ROOM[:4], (39.45, 18.99, 25.93, 28.51))]
        fix = solve(ranges)
        self.assertEqual(fix.status, "ambiguous", fix.position)
        self.assertIsNone(fix.position)

    def test_bad_first_reading_does_not_start_a_wrong_track(self):
        point = (2, 1, 9)
        for rate in (40, 20, 10):
            tracker = Tracker()
            for k in range(40):
                a = ROOM[k % 6]
                dist = math.dist(point, a) + (12 if k == 1 else 0)
                e = tracker.update(Range(a, dist, 0.3, k / rate))
                if e.position:
                    self.assertLess(math.dist(e.position, point), 3.0, (rate, k))
            self.assertIsNotNone(e.position, rate)

    def test_outlier_path_keeps_the_uncertainty_limit(self):
        for anchors, dists in ((TV + ((0, 3, 3),), (3.41, 4.71, 7.37, 4.08, 4.17)),
                               (ROOM[:5], (19.76, 21.71, 30.14, 22.26, 3.48))):
            fix = solve([Range(a, d, 0.3) for a, d in zip(anchors, dists)])
            if fix.status == "ok":
                limit = locate._limit(sum(math.dist(fix.position, a) for a in anchors)
                                      / len(anchors))
                self.assertLessEqual(max(fix.std), limit, anchors)


class StatedUncertaintyTest(unittest.TestCase):
    def test_noisy_positions_are_honest_or_withheld(self):
        for name, anchors, speed in (("tv", TV, 0.0), ("tv", TV, 10.0), ("room", ROOM, 30.0)):
            for seed in (1, 2, 3):
                row = locate.run_scenario(anchors, speed, "rssi", seed, 8)
                if row["covered_pct"] is not None and row["tracked_pct"] > 5:
                    self.assertGreater(row["covered_pct"], 70, (name, speed, seed, row))
                if name == "room":   # withholding everything would be no answer
                    self.assertGreater(row["tracked_pct"], 60, row)

    def test_still_target_off_the_simulated_loop(self):
        point, rng = (3.0, 0.0, 6.0), random.Random(6)
        tracker, found, inside = Tracker(), 0, 0
        bias = [rng.gauss(0, 0.08) for _ in ROOM]
        for k in range(600):
            i = k % len(ROOM)
            true = math.dist(point, ROOM[i])
            dist = max(0.1, true * (1 + bias[i]) + rng.gauss(0, 1 + 0.25 * true))
            e = tracker.update(Range(ROOM[i], dist, 1 + 0.25 * dist, k / 60))
            if e.position:
                found += 1
                inside += locate.covered(e.position, e.std, point)
        self.assertGreater(found, 500)
        self.assertGreater(inside / found, 0.85)

    def test_noisy_tv_corners_say_why_there_is_no_position(self):
        tracker = Tracker()
        results = [tracker.update(r) for r in locate.readings(TV, 0.0, "rssi", 1, 8, 10)]
        self.assertTrue(any("direction is not known" in e.reason for e in results))
        self.assertTrue(all(e.position is None for e in results if e.reason.startswith("direction")))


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
