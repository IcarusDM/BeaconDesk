"""TV four-corner calibration: screen size, a still gate and anchor positions.

Units are feet and seconds unless a name says otherwise. Frame: bottom-left
corner of the screen (0, 0, 0), x right, y up, z out into the room. Corners are
ordered bottom-left, bottom-right, top-right, top-left. Pure: no files, network
or threads. See docs/CALIBRATE.md.
"""
import itertools
import math
import statistics
from dataclasses import dataclass

import locate

FT_PER_M = 3.28084
PHONE_Z = 1.5 / 12      # feet; the scanning phone is held 1.5 in forward of the bezel

STILL_SECONDS, DWELL_SECONDS = 0.8, 6.0
STILL_ACCEL, STILL_RATE = 0.25, 0.12     # m/s^2, rad/s: below both is still
ABORT_ACCEL, ABORT_RATE = 0.45, 0.25     # above either aborts a capture
ABORT_METRES = 0.05
MAX_SAMPLE_GAP = 0.25   # seconds; stillness cannot be claimed across a longer silence
MIN_PACKETS = 10

UWB, SOUNDING, RTT, RSSI = 1, 2, 3, 4
TIER_STD = {UWB: 0.5, SOUNDING: 1.5, RTT: 4.0}   # feet, when a reading states none
PATH_LOSS_N = 2.0
TX_POWER = -59.0        # dBm at 1 m; assumed when the device is not calibrated
SIGMA_DB, SIGMA_DB_UNCALIBRATED = 6.0, 10.0
RSSI_FLOOR = 1.0        # feet
MOVING_DB = 8.0         # RSSI standard deviation across repeats at one corner
MOVING_FEET = 1.5       # or 3 stated std, if larger, for measured distances
REGION_CHI2 = 9.0       # positions this much worse than the best fit still count as possible
REGION_CELLS = 2000     # stop refining the region beyond this; coarser is only wider


def screen_size(diagonal_in=None, aspect="16:9", width_ft=None, height_ft=None):
    """(width, height) in feet: a diagonal in inches, or custom width and height."""
    if width_ft is not None or height_ft is not None:
        if diagonal_in is not None:
            raise ValueError("give a diagonal or a width and height, not both")
        if not all(v is not None and math.isfinite(v) and 0 < v <= 100
                   for v in (width_ft, height_ft)):
            raise ValueError("width and height must both be between 0 and 100 feet")
        return float(width_ft), float(height_ft)
    ratios = {"16:9": (16, 9), "21:9": (21, 9)}
    if aspect not in ratios or diagonal_in is None:
        raise ValueError("need a diagonal with aspect 16:9 or 21:9, or a width and height")
    wide, high = locate.screen_size(diagonal_in)   # validates the diagonal
    a, b = ratios[aspect]
    unit = math.hypot(wide, high) / math.hypot(a, b)
    return a * unit, b * unit


def corner_positions(width_ft, height_ft):
    """Where the phone is at each corner: BL, BR, TR, TL."""
    return tuple((x, y, PHONE_Z) for x, y in
                 ((0.0, 0.0), (width_ft, 0.0), (width_ft, height_ft), (0.0, height_ft)))


class StillGate:
    """One corner capture. state: "settling", "capturing", "passed", "failed" or "aborted".

    The last three are final; use a new gate to try again. The samples have no
    direction, so quiet after a burst may be rest or a steady glide. Every burst
    during a capture is therefore counted as speed that may last the whole dwell.
    Acceleration below the still threshold is not seen: this cannot prove the
    phone stayed within 0.05 m.
    """

    def __init__(self, min_packets=MIN_PACKETS):
        self.min_packets = min_packets
        self.state, self.reason = "settling", ""
        self.packets = 0
        self.glide = 0.0          # metres the bursts so far could carry the phone in a dwell
        self._t = self._since = self._start = None

    def packet(self, count=1):
        """Count radio packets; only those heard during the capture matter."""
        if self.state == "capturing":
            self.packets += count

    def sample(self, t, accel, rate):
        """Feed |linear acceleration| (m/s^2) and |angular rate| (rad/s). Returns state."""
        if not all(math.isfinite(v) for v in (t, accel, rate)) or accel < 0 or rate < 0:
            raise ValueError("motion samples must be finite and magnitudes non-negative")
        if self._t is not None and t < self._t:
            raise ValueError("motion samples must be in time order")
        if self.state not in ("settling", "capturing"):
            return self.state
        dt = 0.0 if self._t is None else t - self._t
        self._t = t
        still = accel < STILL_ACCEL and rate < STILL_RATE
        if self.state == "settling":
            if not still:
                self._since = None
            elif self._since is None or dt > MAX_SAMPLE_GAP:
                self._since = t
            elif t - self._since >= STILL_SECONDS - 1e-9:
                self.state, self._start = "capturing", t
            return self.state
        if accel >= STILL_ACCEL:
            self.glide += accel * dt * DWELL_SECONDS
        if dt > MAX_SAMPLE_GAP:
            return self._end("aborted", "motion samples stopped")
        if accel > ABORT_ACCEL or rate > ABORT_RATE or self.glide > ABORT_METRES:
            return self._end("aborted", "the phone moved")
        if t - self._start >= DWELL_SECONDS - 1e-9:
            if self.packets < self.min_packets:
                return self._end("failed", "too few packets")
            return self._end("passed", "")
        return self.state

    def _end(self, state, reason):
        self.state, self.reason = state, reason
        return state


@dataclass(frozen=True)
class Reading:
    """One packet from `address` heard while the phone was at `corner` (0 to 3)."""
    address: str
    corner: int
    tier: int
    rssi: float = None
    dist_ft: float = None     # measured distance, tiers 1 to 3
    std_ft: float = None


@dataclass(frozen=True)
class Anchor:
    """position and std are None unless status is "ok" ("ambiguous" or "moving" otherwise)."""
    address: str
    status: str
    reason: str = ""
    position: tuple = None
    std: tuple = None         # 1-sigma per axis, feet
    tier: int = None          # the tier that was solved
    note: str = ""


def tx_power_from_truth(rssi, distance_ft, n=PATH_LOSS_N):
    """TxPower (dBm at 1 m) from an RSSI heard at a typed, known distance."""
    if not (math.isfinite(rssi) and math.isfinite(distance_ft) and distance_ft > 0 and n > 0):
        raise ValueError("need a finite RSSI, a positive distance and a positive exponent")
    return rssi + 10 * n * math.log10(distance_ft / FT_PER_M)


def rssi_distance(rssi, tx_power=TX_POWER, n=PATH_LOSS_N):
    """Log-distance model, feet. A rough estimate, not a measurement."""
    return FT_PER_M * 10 ** ((tx_power - rssi) / (10 * n))


def _value(r):
    """The number a reading contributes, or None if it has none."""
    v = r.rssi if r.tier == RSSI else r.dist_ft
    if v is None or not math.isfinite(v) or (r.tier != RSSI and v < 0):
        return None
    return v


def _stated(group):
    given = [r.std_ft for r in group
             if r.std_ft is not None and math.isfinite(r.std_ft) and r.std_ft > 0]
    return statistics.median(given) if given else TIER_STD[group[0].tier]


def _moving(group):
    values = [_value(r) for r in group]
    if len(values) < 2:
        return False
    limit = MOVING_DB if group[0].tier == RSSI else max(MOVING_FEET, 3 * _stated(group))
    return statistics.stdev(values) > limit


def _range(anchor, group, tx_power, n):
    """One locate.Range from the repeats of one tier at one corner, or None."""
    values = [_value(r) for r in group]
    middle = statistics.median(values)
    spread = statistics.stdev(values) if len(values) > 1 else 0.0
    # Errors repeat from packet to packet, so more packets do not shrink the std.
    if group[0].tier == RSSI:
        sigma = SIGMA_DB_UNCALIBRATED if tx_power is None else SIGMA_DB
        try:
            dist = rssi_distance(middle, TX_POWER if tx_power is None else tx_power, n)
        except OverflowError:
            return None
        std = RSSI_FLOOR + dist * math.log(10) * max(sigma, spread) / (10 * n)
    else:
        dist, std = middle, max(_stated(group), spread)
    found = locate.Range(anchor, dist, std)
    return found if locate.valid_range(found) else None


def _region_std(data, best, chi2):
    """A third of how far, per axis, any position that still fits lies from best.

    locate's std is a straight-line estimate at one point; with four nearly
    coplanar corners the set of positions that fit curves far beyond it. Boxes
    are split while they could hold such a position, so none is missed.
    """
    limit = chi2 + REGION_CHI2
    terms = [(r.anchor, r.dist, max(r.std, locate.MIN_STD)) for r in data]
    low, high = [-math.inf, -math.inf, 0.0], [math.inf] * 3
    for anchor, dist, std in terms:
        reach = dist + std * math.sqrt(limit)
        low = [max(v, a - reach) for v, a in zip(low, anchor)]
        high = [min(v, a + reach) for v, a in zip(high, anchor)]
    half = [max(h - v, 0.0) / 2 for v, h in zip(low, high)]
    cells = [tuple(v + h for v, h in zip(low, half))]
    fine = max(0.1, 0.5 * min(std for _, _, std in terms))
    while math.hypot(*half) > fine and len(cells) <= REGION_CELLS:
        half = [h / 2 for h in half]
        radius = math.hypot(*half)
        kept = []
        for cell in cells:
            for child in itertools.product(*((c - h, c + h) for c, h in zip(cell, half))):
                if sum((max(abs(math.dist(child, a) - d) - radius, 0.0) / s) ** 2
                       for a, d, s in terms) <= limit:
                    kept.append(child)
        cells = kept
    return tuple(max((abs(c[i] - best[i]) + half[i] for c in cells), default=0.0) / 3
                 for i in range(3))


def _solve(data):
    """locate.solve, with the std widened to what four corners really support."""
    fix = locate.solve(data, z_min=0.0)
    if fix.status != "ok":
        return fix.status, fix.reason, None, None
    std = tuple(map(max, fix.std, _region_std(data, fix.position, fix.chi2)))
    mean = sum(math.dist(fix.position, r.anchor) for r in data) / len(data)
    if max(std) > min(locate.MAX_STD, mean / 2):     # locate's own limit
        return "ambiguous", locate.VAGUE, None, None
    return "ok", "", fix.position, std


def solve_anchors(readings, width_ft, height_ft, tx_power=None, n=PATH_LOSS_N):
    """{address: Anchor} from readings at the four corners.

    tx_power maps an address to its calibrated TxPower; others use the default
    with a wider std. Readings without a usable value are ignored. Only the best
    tier heard from an address is used: a lower one never fills in or outvotes it.
    """
    if not (math.isfinite(n) and n > 0):
        raise ValueError("path loss exponent must be positive")
    corners = corner_positions(*screen_size(width_ft=width_ft, height_ft=height_ft))
    tx_power = tx_power or {}
    heard = {}
    for r in readings:
        if not (type(r.corner) is int and type(r.tier) is int
                and r.corner in (0, 1, 2, 3) and r.tier in (UWB, SOUNDING, RTT, RSSI)):
            raise ValueError("corner must be 0 to 3 and tier 1 to 4")
        groups = heard.setdefault(r.address, {})
        if _value(r) is not None:
            groups.setdefault((r.corner, r.tier), []).append(r)
    result = {}
    for address, groups in heard.items():
        tier = min((t for _, t in groups), default=RSSI)
        groups = {corner: g for (corner, t), g in groups.items() if t == tier}
        if any(_moving(g) for g in groups.values()):
            result[address] = Anchor(address, "moving", "readings vary too much between repeats")
            continue
        used = []
        for corner, group in sorted(groups.items()):
            found = _range(corners[corner], group, tx_power.get(address), n)
            if found:
                used.append(found)
        if len(used) < 4:
            result[address] = Anchor(address, "ambiguous", "not heard usably at all four corners")
            continue
        note = ("signal strength only: corners this close and nearly in one plane give a very "
                "poor fix" if tier == RSSI else "")
        result[address] = Anchor(address, *_solve(used), tier, note)
    return result
