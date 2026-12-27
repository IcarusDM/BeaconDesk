"""3D position from anchor ranges: a weighted solver, a tracker and a simulation.

Units are feet and seconds. TV plane frame: origin at the screen centre, x right,
y up, z out into the room, so z >= 0 (behind the wall is impossible).
Ranges estimated from radio signal strength are noisy estimates, so every result
carries its uncertainty. Pure: no files, network or threads.

    python locate.py --simulate
"""
import argparse
import itertools
import math
import random
import time
from collections import deque
from dataclasses import dataclass

MAX_COORD = 1000.0   # feet; anything larger is not a room
MAX_RANGE = 500.0    # feet
MIN_STD = 0.01       # feet; keeps a claimed-exact range from taking all the weight
DISAGREE = "the ranges disagree"
MAX_STD = 25.0       # feet; a position less certain than this is not a position
SAME_ANCHOR = 0.05   # feet
OUTLIER = 3.0        # standard deviations
START_SPEED = 20.0   # ft/s a target may be doing while the first readings are gathered
DRIFT = 5.0          # ft/s of range error allowed per second of age when starting
WITHIN = 3.0         # feet; the simulation's usable-position bound
RETRY = 0.25         # seconds between attempts to start a track; a failed solve is costly
VAGUE = "direction is not known well enough from these anchors and this noise"
ACCEL = 40.0         # ft/s^2 the tracker expects; higher follows turns, lower smooths more


@dataclass(frozen=True)
class Range:
    """One distance estimate from a fixed anchor to the target, with its 1-sigma."""
    anchor: tuple
    dist: float
    std: float
    t: float = 0.0


@dataclass(frozen=True)
class Fix:
    """Solver result. position is None unless status is "ok"."""
    status: str               # "ok" or "ambiguous"
    reason: str = ""
    position: tuple = None
    std: tuple = None         # 1-sigma per axis
    cov: tuple = None         # 3x3
    chi2: float = None
    used: int = 0
    rejected: tuple = ()      # indices of ranges dropped as outliers
    dropped: tuple = ()       # mirror positions behind the wall
    fits: tuple = ()          # separate positions that fit, when that is why


@dataclass(frozen=True)
class Estimate:
    """Tracker result. position is None when there is no position worth stating."""
    status: str               # "tracking", "searching", "rejected", "uncertain" or "lost"
    t: float
    position: tuple = None
    velocity: tuple = None
    std: tuple = None
    velocity_std: tuple = None
    reason: str = ""


def screen_size(diagonal_in):
    """Width and height in feet of a 16:9 screen with the given diagonal in inches."""
    if not (math.isfinite(diagonal_in) and 0 < diagonal_in <= 1000):
        raise ValueError("diagonal must be between 0 and 1000 inches")
    unit = diagonal_in / math.sqrt(337) / 12
    return 16 * unit, 9 * unit


def tv_anchors(diagonal_in):
    w, h = screen_size(diagonal_in)
    return tuple((sx * w / 2, sy * h / 2, 0.0) for sy in (1, -1) for sx in (-1, 1))


def valid_range(r):
    try:
        return (len(r.anchor) == 3
                and all(math.isfinite(c) and abs(c) <= MAX_COORD for c in r.anchor)
                and math.isfinite(r.dist) and 0 <= r.dist <= MAX_RANGE
                and math.isfinite(r.std) and 0 < r.std <= MAX_RANGE
                and math.isfinite(r.t))
    except (TypeError, AttributeError):
        return False


# Small matrix helpers.

def _eigen(m):
    """Eigenvalues (ascending) and vectors of a symmetric 3x3 matrix (Jacobi)."""
    a = [list(row) for row in m]
    v = [[float(i == j) for j in range(3)] for i in range(3)]
    for _ in range(24):
        p, q = max(((0, 1), (0, 2), (1, 2)), key=lambda ij: abs(a[ij[0]][ij[1]]))
        if abs(a[p][q]) < 1e-12:
            break
        angle = 0.5 * math.atan2(2 * a[p][q], a[q][q] - a[p][p])
        c, s = math.cos(angle), math.sin(angle)
        for row in (*a, *v):
            row[p], row[q] = c * row[p] - s * row[q], s * row[p] + c * row[q]
        a[p], a[q] = ([c * x - s * y for x, y in zip(a[p], a[q])],
                      [s * x + c * y for x, y in zip(a[p], a[q])])
    order = sorted(range(3), key=lambda i: a[i][i])
    return [a[i][i] for i in order], [tuple(v[k][i] for k in range(3)) for i in order]


def _inverse(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    A, B, C = e * i - f * h, f * g - d * i, d * h - e * g
    det = a * A + b * B + c * C
    if not det or not math.isfinite(det):
        return None
    return ((A / det, (c * h - b * i) / det, (b * f - c * e) / det),
            (B / det, (a * i - c * g) / det, (c * d - a * f) / det),
            (C / det, (b * g - a * h) / det, (a * e - b * d) / det))


def _times(m, v):
    return tuple(sum(x * y for x, y in zip(row, v)) for row in m)


# Solver.

def _geometry(data):
    """Distinct anchors, their centre, rank (1 line, 2 plane, 3 volume) and normal."""
    points = []
    for r in data:
        if all(math.dist(r.anchor, p) > SAME_ANCHOR for p in points):
            points.append(tuple(r.anchor))
    n = len(points)
    centre = tuple(sum(p[i] for p in points) / n for i in range(3))
    scatter = [[sum((p[i] - centre[i]) * (p[j] - centre[j]) for p in points) / n
                for j in range(3)] for i in range(3)]
    values, vectors = _eigen(scatter)
    biggest = math.sqrt(max(values[2], 0))
    limit = max(SAME_ANCHOR, 0.02 * biggest)
    rank = sum(math.sqrt(max(x, 0)) > limit for x in values)
    normal = vectors[0]
    if normal[2] < 0 or (normal[2] == 0 and sum(normal) < 0):
        normal = tuple(-x for x in normal)
    return n, centre, rank, normal


def _cost(data, p):
    return sum(((math.dist(p, r.anchor) - r.dist) / max(r.std, MIN_STD)) ** 2 for r in data)


def _normal_equations(data, p):
    a = [[0.0] * 3 for _ in range(3)]
    g = [0.0] * 3
    for r in data:
        d = math.dist(p, r.anchor) or 1e-9
        u = [(p[i] - r.anchor[i]) / d for i in range(3)]
        w = 1 / max(r.std, MIN_STD) ** 2
        for i in range(3):
            g[i] += w * u[i] * (d - r.dist)
            for j in range(3):
                a[i][j] += w * u[i] * u[j]
    return a, g


def _fit(data, start, z_min=None):
    """Levenberg-Marquardt from one start. z_min keeps every step in the room."""
    p = tuple(start)
    if z_min is not None:
        p = (p[0], p[1], max(p[2], z_min))
    cost, damping = _cost(data, p), 1e-3
    for _ in range(40):
        a, g = _normal_equations(data, p)
        floor = (a[0][0] + a[1][1] + a[2][2]) * 1e-3 + 1e-9
        inv = _inverse([[a[i][j] + (damping * (a[i][i] + floor) if i == j else 0)
                         for j in range(3)] for i in range(3)])
        if inv is None:
            break
        step = _times(inv, g)
        new = tuple(x - s for x, s in zip(p, step))
        if z_min is not None:
            new = (new[0], new[1], max(new[2], z_min))
        new_cost = _cost(data, new)
        if new_cost < cost:
            done = math.dist(new, p) < 1e-7
            p, cost, damping = new, new_cost, damping / 5
            if done:
                break
        else:
            damping *= 8
            if damping > 1e8:
                break
    return p, cost


def _starts(data, centre, rank, normal):
    heights = sorted(r.dist ** 2 - math.dist(r.anchor, centre) ** 2 for r in data)
    h = math.sqrt(max(heights[len(heights) // 2], 1.0))
    starts = [tuple(c + s * h * n for c, n in zip(centre, normal)) for s in (1, -1)]
    if rank == 3:
        # Linearised solution: |p - a|^2 = d^2, minus the first equation.
        first = data[0]
        rows = [([2 * (r.anchor[i] - first.anchor[i]) for i in range(3)],
                 sum(x * x for x in r.anchor) - sum(x * x for x in first.anchor)
                 - r.dist ** 2 + first.dist ** 2) for r in data[1:]]
        inv = _inverse([[sum(a[i] * a[j] for a, _ in rows) for j in range(3)] for i in range(3)])
        if inv is not None:
            starts.append(_times(inv, [sum(a[i] * b for a, b in rows) for i in range(3)]))
        starts.append(centre)
    return starts


def _uncertainty(data, p, chi2, centre, rank, normal):
    info, _ = _normal_equations(data, p)
    for i in range(3):
        info[i][i] += 1 / (4 * MAX_STD) ** 2   # keeps a flat direction finite but huge
    cov = _inverse(info)
    if cov is None:
        return None
    cov = [list(row) for row in cov]
    if rank == 2:
        # Near the anchor plane the height is second order and the linear estimate
        # is infinite on the plane. There, cap it with the quadratic form.
        height = sum((p[i] - centre[i]) * normal[i] for i in range(3))
        dist = sum(math.dist(p, r.anchor) for r in data) / len(data)
        spread = 2 * dist / math.sqrt(sum(1 / max(r.std, MIN_STD) ** 2 for r in data))
        along = sum(normal[i] * cov[i][j] * normal[j] for i in range(3) for j in range(3))
        if height * height < spread and along > 0:
            flat = spread / (abs(height) + math.sqrt(height * height + spread))
            more = 1 / (flat * flat) - 1 / along
            if more > 0:
                capped = _inverse([[info[i][j] + more * normal[i] * normal[j]
                                    for j in range(3)] for i in range(3)])
                cov = [list(row) for row in capped or cov]
    scale = max(1.0, chi2 / max(len(data) - 3, 1))   # poor fit, wider answer
    return tuple(tuple(x * scale for x in row) for row in cov)


def _limit(distance):
    """Largest std that is still a position: beyond half the mean distance to the
    anchors, two sigma reaches right round them."""
    return min(MAX_STD, distance / 2)


def _solve(data, z_min):
    count, centre, rank, normal = _geometry(data)
    if count < 4:
        return Fix("ambiguous", "fewer than four anchors")
    if rank < 2:
        return Fix("ambiguous", "anchors are on one line")
    if rank == 2 and z_min is None:
        return Fix("ambiguous", "anchors are in one plane and there is no side constraint")

    roots = [_fit(data, s) for s in _starts(data, centre, rank, normal)]
    if rank == 2:
        for p, _ in list(roots):
            height = sum((p[i] - centre[i]) * normal[i] for i in range(3))
            mirror = tuple(p[i] - 2 * height * normal[i] for i in range(3))
            roots.append((mirror, _cost(data, mirror)))
    dropped = []
    if z_min is not None:
        inside = []
        for p, cost in roots:
            if p[2] >= z_min - 1e-6:
                inside.append(((p[0], p[1], max(p[2], z_min)), cost))
            elif all(math.dist(p, q) > 0.5 for q in dropped):
                dropped.append(p)
        # Also the best point on the room's side of the wall, for noise that pushes a root behind it.
        inside += [_fit(data, (p[0], p[1], 2 * z_min - p[2]), z_min) for p in dropped]
        roots = inside
    best, chi2 = min(roots, key=lambda root: root[1])
    if dropped and chi2 > min(_cost(data, p) for p in dropped) + 9 + len(data):
        return Fix("ambiguous", "the ranges only fit behind the wall", dropped=tuple(dropped))
    cov = _uncertainty(data, best, chi2, centre, rank, normal)
    if cov is None:
        return Fix("ambiguous", "geometry too weak", dropped=tuple(dropped))
    cov = [list(row) for row in cov]
    for p, cost in roots:
        apart = math.dist(p, best)
        if apart <= 0.5 or cost > chi2 + 4:
            continue
        spread = 3 * math.sqrt(max(cov[0][0] + cov[1][1] + cov[2][2], 0))
        if apart > spread:
            return Fix("ambiguous", "two separate positions fit", dropped=tuple(dropped),
                       fits=(best, p))
        for i in range(3):   # close alternatives: widen the answer to cover both
            cov[i][i] = max(cov[i][i], (p[i] - best[i]) ** 2)
    std = tuple(math.sqrt(max(cov[i][i], 0)) for i in range(3))
    limit = _limit(sum(math.dist(best, r.anchor) for r in data) / len(data))
    if not all(math.isfinite(s) and s <= limit for s in std):
        return Fix("ambiguous", VAGUE, dropped=tuple(dropped))
    return Fix("ok", position=best, std=std, cov=tuple(map(tuple, cov)), chi2=chi2,
               used=len(data), dropped=tuple(dropped))


def solve(ranges, z_min=0.0):
    """Best position for ranges taken at (nearly) one instant.

    Weighted least squares with weight 1/std^2. z_min is the side constraint
    (the TV wall); None removes it. Raises ValueError on bad input.
    """
    data = list(ranges)
    if not all(valid_range(r) for r in data):
        raise ValueError("ranges must be finite, non-negative and of plausible size")
    if not data:
        return Fix("ambiguous", "fewer than four anchors")
    fix = _solve(data, z_min)
    spare = len(data) - 3
    # Each residual may look fine while their sum does not: a bad range on an
    # anchor with much leverage drags the fit toward itself.
    if spare < 1 or (_consistent(fix, data) and fix.chi2 <= spare + 2.5 * math.sqrt(2 * spare)):
        return fix
    # Something is off. Try leaving out one range, then two, even if the first
    # fit found no position at all: one bad range can cause that too.
    for count in range(1, min(len(data) - 4, 2 if len(data) <= 10 else 1) + 1):
        found, also = [], []
        for drop in itertools.combinations(range(len(data)), count):
            keep = [r for i, r in enumerate(data) if i not in drop]
            trial = _solve(keep, z_min)
            if _consistent(trial, keep):
                found.append((trial.chi2, drop, trial))
            # A subset torn between two places is still evidence for both.
            also += [p for p in trial.fits
                     if all(abs(math.dist(p, r.anchor) - r.dist) <= OUTLIER * max(r.std, MIN_STD)
                            for r in keep)]
        if found:
            if _consistent(fix, data):
                also.append(fix.position)
            return _covering(found, also, data)
    # With four ranges none can be left out, so a misfit is not a position.
    if fix.status == "ok" and (len(data) == 4 or _worst(fix, data) > 2 * OUTLIER):
        return Fix("ambiguous", DISAGREE, dropped=fix.dropped)
    return fix


def _worst(fix, data):
    return max(abs(math.dist(fix.position, r.anchor) - r.dist) / max(r.std, MIN_STD)
               for r in data)


def _consistent(fix, data):
    return fix.status == "ok" and _worst(fix, data) <= OUTLIER


def _covering(found, also, data):
    """The best subset's answer, widened to cover every other position that also fits."""
    _, drop, best = min(found, key=lambda x: x[0])
    cov = [list(row) for row in best.cov]
    for other in [fix.position for _, _, fix in found] + also:
        for i in range(3):
            cov[i][i] = max(cov[i][i], (other[i] - best.position[i]) ** 2)
    std = tuple(math.sqrt(cov[i][i]) for i in range(3))
    if max(std) > _limit(sum(math.dist(best.position, r.anchor) for r in data) / len(data)):
        return Fix("ambiguous", DISAGREE, dropped=best.dropped)
    return Fix(**{**best.__dict__, "std": std, "cov": tuple(map(tuple, cov)),
                  "rejected": drop})


# Tracker.

class Tracker:
    """Constant-velocity Kalman filter in 3D, updated one range at a time.

    A track starts only from an unambiguous solve() of recent ranges, one per
    anchor. After that each range is a scalar update (no matrix inverse), so a
    moving target is not smeared across a whole scan cycle.
    """

    def __init__(self, z_min=0.0, accel=ACCEL, window=0.4, max_window=3.0, gate=4.0,
                 max_misses=6, max_gap=1.5):
        self.z_min, self.accel = z_min, accel
        self.window, self.max_window = window, max_window
        self.gate, self.max_misses, self.max_gap = gate, max_misses, max_gap
        self._refused = deque(maxlen=3 * max_misses)
        self.losses = 0
        self._recent = {}
        self._x = self._p = self._t = None
        self._surprise = 1.0
        self._heard, self._shape = {}, (None, None)
        self._failed = (-math.inf, "")

    def _floor(self, t):
        """Position variance one reading from each recently heard anchor would give.

        Signal-strength error from one anchor (a body in the way, antenna angle)
        lasts, so it cannot be assumed to average away over many readings.
        """
        where = self._x[:3]
        data = []
        for anchor, (dist, std, heard) in self._heard.items():
            if t - heard <= self.max_window:
                d = math.dist(where, anchor)
                data.append(Range(anchor, d, std * max(1.0, d / max(dist, 1.0))))
        if not data:
            return None, 0.0
        key = tuple(r.anchor for r in data)
        if key != self._shape[0]:
            self._shape = (key, _geometry(data)[1:])
        cov = _uncertainty(data, where, 0.0, *self._shape[1])
        return cov, sum(r.dist for r in data) / len(data)

    def _estimate(self, status, t, reason=""):
        if self._x is None:
            return Estimate(status, t, reason=reason)
        floor, distance = self._floor(t)
        if floor is None:
            return Estimate("uncertain", t, reason="no anchor heard recently")
        std = tuple(math.sqrt(max(self._p[i][i], floor[i][i] if i < 3 else 0.0, 0.0))
                    for i in range(6))
        if max(floor[i][i] for i in range(3)) > _limit(distance) ** 2:
            return Estimate("uncertain", t, reason=VAGUE)
        return Estimate(status, t, tuple(self._x[:3]), tuple(self._x[3:]), std[:3], std[3:], reason)

    def _lose(self, t, reason):
        self.losses += 1
        self._x = self._p = None
        self._recent.clear()
        self._heard.clear()
        return Estimate("lost", t, reason=reason)

    def update(self, r):
        """Feed one range (r.t in seconds, not decreasing). Returns an Estimate."""
        if not valid_range(r):
            return Estimate("rejected", self._t or 0.0, reason="bad input")
        if self._t is not None and r.t < self._t:
            return self._estimate("rejected", self._t, "out of order")
        gap = 0.0 if self._t is None else r.t - self._t
        self._t = r.t
        if self._x is not None and gap > self.max_gap:
            lost = self._lose(r.t, "no ranges for too long")
            self._recent[tuple(r.anchor)] = r
            return lost
        if self._x is None:
            return self._start(r)
        return self._filter(r, gap)

    def _start(self, r):
        self._recent[tuple(r.anchor)] = r
        self._recent = {k: v for k, v in self._recent.items() if r.t - v.t <= self.max_window}
        if len(self._recent) < 4:
            return Estimate("searching", r.t, reason="fewer than four anchors heard in the "
                                                     f"last {self.max_window:g} s")
        if r.t - self._failed[0] < RETRY:
            return Estimate("searching", r.t, reason=self._failed[1])
        newest = sorted(self._recent.values(), key=lambda v: -v.t)
        # Fresh readings first. A slow scan needs longer to hear four anchors.
        cut = max(self.window, r.t - newest[3].t)
        use = [v for v in newest if r.t - v.t <= cut]
        fix = solve(use, self.z_min)
        # Widening must not talk four disagreeing ranges into a position: wait for
        # a fifth anchor, which can show which one is wrong.
        if fix.status != "ok" and (fix.reason != DISAGREE or len(newest) > 4):
            # Perhaps it moved while we listened: older ranges count for less.
            use = newest
            fix = solve([Range(v.anchor, v.dist, math.hypot(v.std, DRIFT * (r.t - v.t)), v.t)
                         for v in use], self.z_min)
        if fix.status != "ok":
            self._failed = (r.t, fix.reason)
            return Estimate("searching", r.t, reason=fix.reason)
        moved = (START_SPEED * (r.t - min(v.t for v in use))) ** 2 / 3
        if max(fix.cov[i][i] for i in range(3)) + moved > MAX_STD ** 2:
            return Estimate("searching", r.t, reason="readings arrive too slowly for a position")
        self._x = [*fix.position, 0.0, 0.0, 0.0]
        self._p = [[0.0] * 6 for _ in range(6)]
        for i in range(3):
            for j in range(3):
                self._p[i][j] = fix.cov[i][j]
            self._p[i][i] += moved
            self._p[i + 3][i + 3] = START_SPEED ** 2
        self._refused.clear()
        self._surprise = 1.0
        self._heard = {tuple(v.anchor): (v.dist, max(v.std, MIN_STD), v.t) for v in use}
        self._recent.clear()
        return self._estimate("tracking", r.t)

    def _predict(self, dt):
        x, p = self._x, self._p
        for i in range(3):
            x[i] += dt * x[i + 3]
        for row in p:
            for i in range(3):
                row[i] += dt * row[i + 3]
        for i in range(3):
            p[i] = [a + dt * b for a, b in zip(p[i], p[i + 3])]
        # White acceleration, raised while readings keep surprising the filter (a manoeuvre).
        q = (self.accel * min(max(self._surprise, 1.0), 4.0)) ** 2 * 0.25
        for i in range(3):
            p[i][i] += q * dt ** 3 / 3
            p[i][i + 3] += q * dt ** 2 / 2
            p[i + 3][i] += q * dt ** 2 / 2
            p[i + 3][i + 3] += q * dt
        # Speed is bounded, so its doubt is too; otherwise slow scans blow up.
        for i in range(3, 6):
            if p[i][i] > START_SPEED ** 2:
                shrink = START_SPEED / math.sqrt(p[i][i])
                p[i] = [v * shrink for v in p[i]]
                for row in p:
                    row[i] *= shrink

    def _filter(self, r, dt):
        self._predict(dt)
        x, p = self._x, self._p
        predicted = math.dist(x[:3], r.anchor) or 1e-9
        h = [(x[i] - r.anchor[i]) / predicted for i in range(3)]
        # Signal-strength error grows with distance. A reading that fell short must
        # not also claim to be more precise, or the track is pulled toward anchors.
        sigma = max(r.std, MIN_STD) * max(1.0, predicted / max(r.dist, 1.0))
        ph = [sum(p[i][j] * h[j] for j in range(3)) for i in range(6)]
        s = sum(h[i] * ph[i] for i in range(3)) + sigma * sigma
        error = r.dist - predicted
        surprise = error * error / s
        self._surprise += 0.15 * (min(surprise, 9.0) - self._surprise)
        refused = surprise > self.gate ** 2
        self._refused.append(refused)
        if refused:
            # A share of recent readings, not a run of them: a wrong track still
            # agrees with some anchors.
            count = sum(self._refused)
            if count >= self.max_misses:
                lost = self._lose(r.t, "readings no longer fit the track")
                self._recent[tuple(r.anchor)] = r
                return lost
            if count > 1:
                for i in range(3):
                    p[i][i] += (error / 10) ** 2
            return self._checked("rejected", r.t, "outlier")
        self._heard[tuple(r.anchor)] = (r.dist, max(r.std, MIN_STD), r.t)
        gain = [v / s for v in ph]
        for i in range(6):
            x[i] += gain[i] * error
            for j in range(i, 6):
                p[i][j] = p[j][i] = p[i][j] - gain[i] * ph[j]
        if self.z_min is not None and x[2] < self.z_min:
            x[2] = 2 * self.z_min - x[2]   # the mirror image, back inside the room
            x[5] = -x[5]
            for k in (2, 5):
                for i in range(6):
                    if i not in (2, 5):
                        p[i][k] = p[k][i] = -p[i][k]
        return self._checked("tracking", r.t)

    def _checked(self, status, t, reason=""):
        worst = max(self._p[i][i] for i in range(3))
        if not (worst <= MAX_STD ** 2 and all(map(math.isfinite, self._x))):
            return self._lose(t, "too uncertain")
        return self._estimate(status, t, reason)


# Simulation. Everything below is made up.

ROOM_ANCHORS = ((-14.0, -3.0, 1.0), (14.0, 5.0, 1.0), (-14.0, 5.0, 28.0),
                (14.0, -3.0, 28.0), (0.0, 6.0, 14.0), (0.0, -3.0, 2.0))
SPEEDS = (0.0, 4.0, 10.0, 20.0, 30.0)
PATH_RADIUS = 10.0   # feet
# (error as a share of distance, floor in feet, fixed per-anchor bias share, outlier chance)
NOISE = {"rssi": (0.25, 1.0, 0.08, 0.03), "low": (0.0, 0.3, 0.0, 0.01)}


def truth(speed, t):
    """A target on a 10 ft radius loop in the room, at a steady ground speed."""
    a = speed * t / PATH_RADIUS + 0.7
    return (PATH_RADIUS * math.cos(a), 0.5 + 2 * math.sin(a / 2), 14 + PATH_RADIUS * math.sin(a))


def readings(anchors, speed, noise, seed, seconds, rate):
    """Asynchronous ranges, one anchor at a time, `rate` per anchor per second."""
    share, floor, bias_share, outliers = NOISE[noise]
    rng = random.Random(f"{seed}/{len(anchors)}/{speed}/{noise}")
    bias = [rng.gauss(0, bias_share) for _ in anchors]
    step = 1 / (rate * len(anchors))
    for k in range(int(seconds / step)):
        t = (k + rng.uniform(0, 0.8)) * step
        i = k % len(anchors)
        true = math.dist(truth(speed, t), anchors[i])
        dist = true * (1 + bias[i]) + rng.gauss(0, floor + share * true)
        if rng.random() < outliers:
            dist += rng.uniform(8, 30)   # a reflection or a blocked path
        dist = min(max(dist, 0.1), MAX_RANGE)
        yield Range(anchors[i], dist, floor + share * dist, t)


def _lag(samples, speed):
    """Delay that best matches the estimates to the true path, in milliseconds."""
    if not speed or not samples:
        return None
    def mismatch(ms):
        return sum(math.dist(p, truth(speed, t - ms / 1000)) ** 2 for t, p in samples)
    # A negative value means the estimate runs ahead of the target.
    best = min(range(-200, 801, 10), key=mismatch)
    return None if best in (-200, 800) else best


def covered(position, std, where):
    """True if every axis is within two of its own stated standard deviations."""
    return all(abs(p - w) <= 2 * s for p, w, s in zip(position, where, std))


def run_scenario(anchors, speed, noise, seed=1, seconds=30.0, rate=10.0, accel=ACCEL):
    tracker = Tracker(accel=accel)
    samples, errors, inside, total, settled, spent = [], [], 0, 0, 0, []
    for r in readings(anchors, speed, noise, seed, seconds, rate):
        before = time.perf_counter()
        est = tracker.update(r)
        spent.append(time.perf_counter() - before)
        if r.t < 2.0:
            continue   # settling time, not scored
        total += 1
        if est.position is None:
            continue
        settled += 1
        where = truth(speed, r.t)
        errors.append(math.dist(est.position, where))
        inside += covered(est.position, est.std, where)
        samples.append((r.t, est.position))
    errors.sort()
    spent.sort()
    median = errors[len(errors) // 2] if errors else None
    return {
        "speed": speed,
        "median_ft": median,
        "p95_ft": errors[int(len(errors) * 0.95)] if errors else None,
        # A delay means little once the errors are large.
        "lag_ms": _lag(samples, speed) if median is not None and median <= WITHIN else None,
        "losses": tracker.losses,
        "tracked_pct": 100 * settled / total if total else 0.0,
        "covered_pct": 100 * inside / settled if settled else None,
        "within_pct": 100 * sum(e <= WITHIN for e in errors) / total if total else 0.0,
        "solve_us": 1e6 * spent[len(spent) // 2] if spent else 0.0,
        "solve_max_us": 1e6 * spent[-1] if spent else 0.0,
    }


def simulate(seed=1, seconds=30.0, rate=10.0, speeds=SPEEDS, diagonal=65.0,
             accel=ACCEL):
    layouts = (("room", ROOM_ANCHORS), ("tv", tv_anchors(diagonal)))
    return [{"layout": name, "noise": noise,
             **run_scenario(anchors, speed, noise, seed, seconds, rate, accel)}
            for name, anchors in layouts for noise in NOISE for speed in speeds]


def table(rows):
    def show(value, width, digits):
        return f"{'-':>{width}}" if value is None else f"{value:>{width}.{digits}f}"
    lines = ["layout noise ft/s  g    median_ft  p95_ft  lag_ms  losses  tracked%  within3ft%  in2sig%"
             "  update_us  worst_us"]
    for r in rows:
        g = r["speed"] ** 2 / PATH_RADIUS / 32.174
        lines.append(
            f"{r['layout']:<6} {r['noise']:<5} {r['speed']:>4.0f} {g:>4.1f}"
            f"{show(r['median_ft'], 10, 2)}{show(r['p95_ft'], 8, 2)}{show(r['lag_ms'], 8, 0)}"
            f"{r['losses']:>8}{r['tracked_pct']:>10.1f}{r['within_pct']:>12.1f}{show(r['covered_pct'], 9, 1)}"
            f"{r['solve_us']:>11.0f}{r['solve_max_us']:>10.0f}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="3D location from anchor ranges.")
    parser.add_argument("--simulate", action="store_true", help="track made-up moving targets")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=30.0, help="per scenario, 3 to 600")
    parser.add_argument("--rate", type=float, default=10.0, help="readings per anchor per second")
    parser.add_argument("--speeds", default=",".join(f"{s:g}" for s in SPEEDS), help="ft/s")
    parser.add_argument("--diagonal", type=float, default=65.0, help="TV diagonal in inches")
    parser.add_argument("--accel", type=float, default=ACCEL, help="tracker tuning, ft/s^2")
    args = parser.parse_args(argv)
    if not args.simulate:
        parser.print_help()
        return 2
    try:
        speeds = tuple(float(s) for s in args.speeds.split(","))
    except ValueError:
        parser.error("--speeds must be numbers separated by commas")
    if not (3 <= args.seconds <= 600 and 0.5 <= args.rate <= 100
            and 0 < len(speeds) <= 20 and all(0 <= s <= 200 for s in speeds)
            and 0 < args.diagonal <= 1000 and 0 < args.accel <= 1000):
        parser.error("value out of range")
    print(f"SIMULATED data only. seed {args.seed}, {args.seconds:g} s per row, "
          f"{args.rate:g} readings per anchor per second, {args.diagonal:g} in TV, "
          f"accel {args.accel:g}.")
    print("noise rssi: 25% of distance + 1 ft, 8% per-anchor bias, 3% outliers. "
          "low: 0.3 ft, 1% outliers.")
    print(table(simulate(args.seed, args.seconds, args.rate, speeds, args.diagonal,
                         args.accel)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
