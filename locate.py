"""Estimate the AREA a fixed Wi-Fi access point is in, from the Pixel's own walks.

    python locate.py PATH/TO/history.db     prints JSON and changes nothing

Signal strength never gives an exact position or a direction. A result is a
rough centre with an uncertainty radius, or a refusal with its reason. The
output shows where the owner has walked and what is nearby: keep it private.

Only Pixel Wi-Fi readings are placed, against the Pixel GPS fix taken at the
same time since boot. The PC does not move, so its readings place nothing.
Only access points with a manufacturer-assigned address that agree across
separate visits are estimated. Nothing that moves, and nobody's movements.
"""
from bisect import bisect_left
from contextlib import closing
from pathlib import Path
from statistics import median
import json
import math
import re
import sqlite3
import sys

LABEL = "Rough area estimate from signal strength, not an exact position"
JOIN_MS = 3000          # reading to fix, on the phone's time since boot
WALL_MS = 30000         # phone clock to GPS time; rejects a match from another boot
MAX_ACCURACY = 25       # metres
VISIT_GAP_MS = 600000
CELL = 5                # metres: standing still must not count many times
MIN_CELLS = 8           # per emitter
MIN_VISIT_CELLS = 4
MIN_EXTENT = 25         # metres between the farthest positions
MIN_WIDTH = 8           # metres of spread across the walk's narrow axis
MARGIN = 80             # metres searched around the walk
MAX_RMS = 8.5           # dB
MAX_VISIT_BIAS = 5      # dB
MIN_RADIUS, MAX_RADIUS = 15, 75
# Names that usually travel with someone, whatever their address says.
MOBILE = re.compile(r"iphone|ipad|pixel|galaxy|android|phone|hotspot|mi-?fi|jetpack|\bcar\b|^direct-|dashcam|gopro|drone", re.I)


class Refused(Exception):
    pass


def join(fixes, readings):
    """Pair each Pixel Wi-Fi reading with the nearest fix in time, or leave it out.

    fixes: (elapsed ms, GPS time ms, lat, lon, accuracy m, speed m/s or -1).
    """
    usable = sorted((f for f in fixes if f[0] is not None and 0 < f[4] <= MAX_ACCURACY), key=lambda f: f[0])
    ticks = [f[0] for f in usable]
    pairs = []
    for reading in readings:
        micros, wall = reading.get("elapsedMicros"), reading.get("phoneTimeMs")
        if reading.get("source") != "Pixel Wi-Fi" or micros is None or wall is None:
            continue
        tick = micros / 1000
        best = None
        for fix in usable[bisect_left(ticks, tick - JOIN_MS):]:
            if fix[0] > tick + JOIN_MS:
                break
            if abs(fix[1] - wall) <= WALL_MS and (best is None or abs(fix[0] - tick) < abs(best[0] - tick)):
                best = fix
        if best is not None:
            pairs.append((reading, best))
    return pairs


def eligible(readings):
    if any(r["source"] == "Pixel BLE" for r in readings):
        raise Refused("Bluetooth address type is not recorded, so it could be randomized or moving.")
    if any(r.get("localAddress") is True for r in readings):
        raise Refused("It uses a randomized or locally assigned address.")
    if not any(r.get("localAddress") is False for r in readings):
        raise Refused("Its address type was not recorded, so a randomized address cannot be ruled out.")
    if any(MOBILE.search(r.get("name") or "") for r in readings):
        raise Refused("Its name suggests a hotspot or a device that moves.")
    if not any(r["source"] == "Pixel Wi-Fi" for r in readings):
        raise Refused("Only the fixed receiver heard it, and one place gives no area.")


def cells_of(pairs, origin):
    """Median position and signal per visit and map cell."""
    lat0, lon0 = origin
    scale = 111320 * math.cos(math.radians(lat0))
    bins, visit, last = {}, 0, None
    for reading, fix in sorted(pairs, key=lambda p: p[0]["phoneTimeMs"]):
        wall = reading["phoneTimeMs"]
        if last is not None and wall - last > VISIT_GAP_MS:
            visit += 1
        last = wall
        x, y = (fix[3] - lon0) * scale, (fix[2] - lat0) * 111320
        # A moving phone adds the distance covered between the reading and the fix.
        speed = fix[5] if fix[5] >= 0 else 1.5
        error = fix[4] + speed * abs(fix[0] - reading["elapsedMicros"] / 1000) / 1000
        bins.setdefault((visit, int(x // CELL), int(y // CELL)), []).append((x, y, reading["signal"], error))
    return [(key[0], *(median(column) for column in zip(*rows))) for key, rows in bins.items()]


def fit(cells, x, y):
    """Best log-distance fit for a source at x, y: (squared error, strength at 1 m, exponent)."""
    logs = [-10 * math.log10(max(1.0, math.hypot(c[1] - x, c[2] - y))) for c in cells]
    n = len(cells)
    mean_log = sum(logs) / n
    mean = sum(c[3] for c in cells) / n
    spread = sum((v - mean_log) ** 2 for v in logs)
    slope = sum((v - mean_log) * (c[3] - mean) for v, c in zip(logs, cells)) / spread if spread else 2
    slope = min(4.5, max(1.8, slope))
    power = mean - slope * mean_log
    return sum((c[3] - power - slope * v) ** 2 for v, c in zip(logs, cells)), power, slope


def geometry(cells):
    """Refuse walks that cannot tell one area from another."""
    xs, ys = [c[1] for c in cells], [c[2] for c in cells]
    if math.hypot(max(xs) - min(xs), max(ys) - min(ys)) < MIN_EXTENT:
        raise Refused("The positions are too close together.")
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    a = sum((x - mx) ** 2 for x in xs) / len(xs)
    b = sum((y - my) ** 2 for y in ys) / len(ys)
    c = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / len(xs)
    narrow = math.sqrt(max(0, (a + b) / 2 - math.hypot((a - b) / 2, c)))
    wide = math.sqrt((a + b) / 2 + math.hypot((a - b) / 2, c))
    if narrow < max(MIN_WIDTH, wide / 5):
        raise Refused("The positions are nearly one line, so a mirrored area would fit as well.")


def solve(cells):
    """(centre x, centre y, radius) in metres."""
    if len(cells) < MIN_CELLS:
        raise Refused("Too few readings from different places.")
    visits = {}
    for c in cells:
        visits[c[0]] = visits.get(c[0], 0) + 1
    if sum(count >= MIN_VISIT_CELLS for count in visits.values()) < 2:
        raise Refused("A second visit at another time is needed to show that it stays put.")
    geometry(cells)
    left, right = min(c[1] for c in cells) - MARGIN, max(c[1] for c in cells) + MARGIN
    low, high = min(c[2] for c in cells) - MARGIN, max(c[2] for c in cells) + MARGIN
    if max(right - left, high - low) > 1000:
        raise Refused("It was heard over too wide an area to be one fixed access point.")
    step = max(3.0, max(right - left, high - low) / 70)
    columns, rows = int((right - left) / step) + 1, int((high - low) / step) + 1
    grid = [(left + i * step, low + j * step, i in (0, columns - 1) or j in (0, rows - 1))
            for i in range(columns) for j in range(rows)]
    errors = [fit(cells, x, y)[0] for x, y, _ in grid]
    least = min(errors)
    x, y, _ = grid[errors.index(least)]
    _, power, slope = fit(cells, x, y)
    misses = [(c[0], c[3] - power + slope * 10 * math.log10(max(1.0, math.hypot(c[1] - x, c[2] - y))))
              for c in cells]
    rms = math.sqrt(least / len(cells))
    biased = any(abs(sum(m for v, m in misses if v == visit) / count) > MAX_VISIT_BIAS
                 for visit, count in visits.items() if count >= MIN_VISIT_CELLS)
    if rms > MAX_RMS or biased:
        raise Refused("The signals disagree: it may have moved, or walls distort them too much.")
    # Every place weighed by how well it explains the readings, allowing at least 6 dB of noise.
    variance = max(6.0, rms) ** 2
    weights = [math.exp((least - e) / (2 * variance)) for e in errors]
    total = sum(weights)
    if sum(w for w, g in zip(weights, grid) if g[2]) / total > 0.01:
        raise Refused("The walk does not bound it: it could be far beyond the positions.")
    cx = sum(w * g[0] for w, g in zip(weights, grid)) / total
    cy = sum(w * g[1] for w, g in zip(weights, grid)) / total
    covered, reach = 0, 0
    for distance, weight in sorted((math.hypot(g[0] - cx, g[1] - cy), w) for w, g in zip(weights, grid)):
        covered, reach = covered + weight, distance
        if covered >= 0.95 * total:
            break
    radius = max(MIN_RADIUS, 5 * math.ceil(math.hypot(reach, median(c[4] for c in cells)) / 5))
    if radius > MAX_RADIUS:
        raise Refused("The area is too uncertain to be useful.")
    return cx, cy, radius


def estimate(fixes, readings):
    """One row per Wi-Fi or Bluetooth emitter: an estimated area, or why there is none."""
    emitters = {}
    for reading in readings:
        if reading.get("source") in ("PC Wi-Fi", "Pixel Wi-Fi", "Pixel BLE"):
            emitters.setdefault(reading["ref"], []).append(reading)
    result = []
    for ref, heard in sorted(emitters.items()):
        try:
            eligible(heard)
            pairs = join(fixes, heard)
            if not pairs:
                raise Refused("Too few readings: none has a usable GPS fix at the same time.")
            origin = pairs[0][1][2], pairs[0][1][3]
            x, y, radius = solve(cells_of(pairs, origin))
        except Refused as reason:
            result.append(dict(ref=ref, status="refused", reason=str(reason)))
            continue
        result.append(dict(ref=ref, status="estimate", label=LABEL,
                           # Four places, about 11 m: no finer than the estimate.
                           lat=round(origin[0] + y / 111320, 4),
                           lon=round(origin[1] + x / (111320 * math.cos(math.radians(origin[0]))), 4),
                           radiusMetres=radius, readings=len(pairs)))
    return result


def run(path):
    """Estimate from an archive opened read-only."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        readings = [dict(json.loads(reading), ref=ref) for ref, reading in db.execute(
            """SELECT device,reading FROM measurements
               WHERE json_extract(reading,'$.source') IN ('PC Wi-Fi','Pixel Wi-Fi','Pixel BLE')""")]
        fixes = db.execute("SELECT elapsed,stamp,lat,lon,accuracy,speed FROM fixes").fetchall()
    return estimate(fixes, readings)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    print(json.dumps(run(sys.argv[1]), indent=1))
