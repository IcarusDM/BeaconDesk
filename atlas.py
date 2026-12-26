"""Survey fusion. Only observations from the receiver carrying the GPS get a fix."""

from bisect import bisect_left
from collections import OrderedDict, defaultdict
from hashlib import blake2b
import json
from statistics import median
import threading
import time
import math

from patterns import analyze, _distance
from positioning import estimate, _hull

MAX_ERROR = 35
WINDOW = 2.0
DAY = 86400
MAX_READINGS = 160000
MAX_FIXES = 60000

# Solved fits, keyed by a digest of the solver's inputs, least recently used first.
# A radio needs at most 28 per load (two for the whole survey, one for the past and
# one for the latest visit, 24 for the usual area), so this holds about 1,100 such
# radios. Past the limit, loading the same radios in order stops finding old entries
# and costs what it did without the cache.
_CACHE_SIZE = 32768
_solved = OrderedDict()
_solved_lock = threading.Lock()


def _timed(point):
    # estimate() drops a point without a usable time but never uses its value.
    try:
        return math.isfinite(float(point["time"]))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def _copy(result):
    return result and dict(result, outline=[list(p) for p in result["outline"]])


def solve(sites, anchor=None):
    """estimate(), remembered. Callers get their own copy of the result."""
    seen = [(p["lat"], p["lon"], p.get("accuracy"), p["signal"], _timed(p)) for p in sites]
    fixed = anchor and tuple(anchor.get(k) for k in ("lat", "lon", "accuracy", "signal", "tolerance"))
    key = blake2b(repr((seen, fixed)).encode()).digest()
    with _solved_lock:
        if key in _solved:
            _solved.move_to_end(key)
            return _copy(_solved[key])
    result = estimate(sites, anchor)
    with _solved_lock:
        _solved[key] = result
        while len(_solved) > _CACHE_SIZE:
            _solved.popitem(last=False)
    return _copy(result)


def prepare(db):
    db.executescript("""
        CREATE INDEX IF NOT EXISTS fixes_by_wall ON fixes(stamp);
        CREATE INDEX IF NOT EXISTS radio_by_wall ON measurements(stamp);
    """)


def nearest(fixes, times, stamp):
    i = bisect_left(times, stamp)
    choices = fixes[max(0, i - 1) : i + 1]
    if not choices:
        return None
    chosen = min(choices, key=lambda p: abs(stamp - p[0]))
    delta = abs(stamp - chosen[0])
    if delta > WINDOW or not 0 < chosen[4] <= MAX_ERROR:
        return None
    # A moving receiver adds uncertainty even with a good GPS fix.
    accuracy = chosen[4] + delta * max(1, chosen[5] or 0)
    if accuracy > MAX_ERROR:
        return None
    return dict(time=stamp, trip=chosen[1], lat=chosen[2], lon=chosen[3], accuracy=accuracy)


def track_points(fixes, readings):
    times = [r[0] for r in fixes]
    tracks = defaultdict(list)
    for device, stamp, level in readings:
        if type(level) not in (int, float) or not -127 < level < 0:
            continue
        fix = nearest(fixes, times, stamp)
        if fix:
            tracks[device].append(dict(fix, signal=level))
    return tracks


def thin(rows, limit):
    if len(rows) <= limit:
        return rows
    # Uniform time-order subsampling includes both ends of the survey.
    return [rows[round(i * (len(rows) - 1) / (limit - 1))] for i in range(limit)]


def read_anchor(path):
    """The fixed PC position the owner placed on the map, or None."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        spot = valid_anchor(saved["lat"], saved["lon"])
        # Clicked on the map: as accurate as the zoom allowed, however rough.
        if saved.get("clicked"):
            return clicked_anchor(saved)
        # Placed by the phone: carries the phone's own error. Older clicks: none.
        if spot and "accuracy" in saved:
            return measured_anchor(saved)
        return spot
    except (OSError, ValueError, KeyError, TypeError):
        return None


def valid_anchor(lat, lon):
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (lat, lon)):
        return None
    if abs(lat) >= 85 or abs(lon) > 180:
        return None
    return dict(lat=float(lat), lon=float(lon))


def clicked_anchor(payload):
    """A point placed by hand on the map, with the accuracy in metres of that click.

    A rough one is kept and shown; load() leaves it out of the fits.
    """
    try:
        spot = valid_anchor(payload["lat"], payload["lon"])
        accuracy = payload.get("accuracy")
    except (AttributeError, KeyError, TypeError):
        return None
    if not spot or accuracy is None:  # a page loaded before clicks carried accuracy
        return spot
    if type(accuracy) not in (int, float) or not math.isfinite(accuracy) or accuracy <= 0:
        return None
    return dict(spot, accuracy=float(accuracy), clicked=True)


def measured_anchor(payload):
    """A position the phone measured, if it is good enough to use."""
    try:
        spot = valid_anchor(payload["lat"], payload["lon"])
        accuracy = payload["accuracy"]
    except (KeyError, TypeError):
        return None
    if not spot or type(accuracy) not in (int, float) or not 0 < accuracy <= MAX_ERROR:
        return None
    return dict(spot, accuracy=float(accuracy))


def anchor_readings(db, tracks, anchor):
    """What the PC at its fixed spot heard for each surveyed radio.

    The two antennas differ. Walking the Pixel close to the PC measures that
    difference; until three radios have been compared the tolerance stays wide.
    """
    home = (anchor["lat"], anchor["lon"])
    near = {
        (key, int(p["time"] // 10)): p["signal"]
        for key, points in tracks.items()
        for p in points
        if p["accuracy"] <= 20 and _distance(home, (p["lat"], p["lon"])) <= 15
    }
    times = [p["time"] for points in tracks.values() for p in points]
    if not times:
        return {}, 0
    levels = defaultdict(list)
    gaps = defaultdict(list)
    for key, bucket, level in db.execute(
        """
        SELECT device,CAST(stamp/10 AS INTEGER),avg(json_extract(reading,'$.signal'))
        FROM measurements WHERE stamp BETWEEN ? AND ?
          AND json_extract(reading,'$.source') IN ('PC Wi-Fi','PC BLE')
        GROUP BY device,CAST(stamp/10 AS INTEGER)
    """,
        (min(times) - 30, max(times) + 30),
    ):
        if key in tracks and level is not None and -127 < level < 0:
            levels[key].append(level)
            if (key, bucket) in near:
                gaps[key].append(level - near[key, bucket])
    calibrated = len(gaps) >= 3
    error = anchor.get("accuracy", 4)
    slack = max(0, error - 10) / 4  # a rougher PC position gets more room
    offset = median(median(v) for v in gaps.values()) if calibrated else 0
    rows = {
        key: dict(
            anchor,
            accuracy=max(4, error),
            signal=median(values) - offset,
            tolerance=(5 if calibrated else 10) + slack,
        )
        for key, values in levels.items()
    }
    return rows, len(gaps)


def fit_radio(points, anchor=None):
    # Do not let a drive down the highway become a single giant footprint.
    # Keep the densest local patch, with receiver position and radio RSSI separate.
    if len(points) < 5:
        return None
    sites = {}
    for row in points:
        cell = (round(row["lat"] * 10000), round(row["lon"] * 10000))
        sites.setdefault(cell, row)
    if len(sites) < 4:
        return None
    candidates = thin(list(sites.values()), 120)
    positions = [(p["lat"], p["lon"]) for p in candidates]
    focus = max(positions, key=lambda v: sum(_distance(v, p) < 125 for p in positions))
    local = [p for p in points if _distance(focus, (p["lat"], p["lon"])) < 190]
    if len(local) < 5 or len(local) < 0.65 * len(points):
        return None
    # Prevent long stationary bursts from consuming the solver budget.
    grid = defaultdict(list)
    for p in local:
        grid[(round(p["lat"] * 20000), round(p["lon"] * 20000))].append(p)
    reduced = [dict(q[-1], signal=median(p["signal"] for p in q)) for q in grid.values()]
    sites = thin(reduced, 56)
    result = None
    if anchor and _distance(focus, (anchor["lat"], anchor["lon"])) < 250:
        result = solve(sites, anchor)
    # A fixed reading that disagrees with the walk must not erase the walk's fit.
    result = result or solve(sites)
    if result and result["radius"] <= 140:
        return result
    return None


def usual_and_changes(points, anchor=None):
    trips = defaultdict(list)
    for p in points:
        trips[p["trip"]].append(p)
    fit = fit_radio(points, anchor)
    if len(trips) < 2:
        return fit, None
    previous = [p for p in points if p["trip"] != points[-1]["trip"]]
    current = trips[points[-1]["trip"]]
    baseline = fit_radio(previous)
    if not baseline:
        return fit, None
    other = fit_radio(current)
    if other:
        delta = _distance((baseline["lat"], baseline["lon"]), (other["lat"], other["lon"]))
        if delta > max(90, 2 * (baseline["radius"] + other["radius"])):
            return other, dict(
                reason=f"Estimate shifted about {round(delta)} m between surveys", previous=baseline
            )
    return fit or baseline, None


def typical_area(points):
    """Use one independent estimate per visit, not the outer GPS survey track."""
    visits = defaultdict(list)
    for p in points:
        visits[p["trip"]].append(p)
    if len(visits) < 2:
        return None
    estimates = [
        v for rows in list(visits.values())[-24:] if (v := fit_radio(rows)) and v["confidence"] != "low"
    ]
    if len(estimates) < 2:
        return None
    positions = [(v["lat"], v["lon"]) for v in estimates]
    center = min(positions, key=lambda pt: median(_distance(pt, q) for q in positions))
    spread = median(_distance(center, q) for q in positions)
    kept = [
        v for v, q in zip(estimates, positions) if _distance(center, q) <= max(40, min(140, spread * 3))
    ]
    if len(kept) < 2 or len(kept) <= len(estimates) / 2:
        return None
    limits = []
    for v in kept:
        for angle in range(0, 360, 30):
            heading = math.radians(angle)
            r = v["radius"] / 111195
            limits.append(
                (
                    v["lat"] + r * math.sin(heading),
                    v["lon"] + r * math.cos(heading) / math.cos(math.radians(v["lat"])),
                )
            )
    if max(lon for _, lon in limits) - min(lon for _, lon in limits) > 180:
        return None
    outline = _hull(limits)
    return dict(outline=outline, visits=len(kept), excluded=len(estimates) - len(kept))


def movement_groups(links):
    """Connected suggestions. Membership here never updates radio identity."""
    edges = defaultdict(list)
    for link in links:
        if link["score"] >= 60:
            edges[link["a"]].append(link["b"])
            edges[link["b"]].append(link["a"])
    seen = set()
    groups = []
    for root in sorted(edges):
        if root in seen:
            continue
        queue = [root]
        seen.add(root)
        members = []
        while queue:
            key = queue.pop()
            members.append(key)
            for peer in edges[key]:
                if peer not in seen:
                    seen.add(peer)
                    queue.append(peer)
        groups.append(dict(ids=sorted(members)))
    return sorted(groups, key=lambda group: -len(group["ids"]))


def analyze_tracks(tracks, now, anchors={}):
    radios = {}
    for key, points in tracks.items():
        ordered = sorted(points, key=lambda p: p["time"])
        latest = ordered[-1]
        fit, change = usual_and_changes(ordered, anchors.get(key))
        trail = [[p["lat"], p["lon"], p["time"], p["signal"]] for p in thin(ordered, 160)]
        row = dict(
            samples=len(ordered),
            visits=len({p["trip"] for p in ordered}),
            heard=dict(
                lat=latest["lat"],
                lon=latest["lon"],
                time=latest["time"],
                signal=latest["signal"],
                accuracy=latest["accuracy"],
            ),
            path=trail,
            estimate=fit,
            change=change,
            usual=typical_area(ordered),
            flags=[],
            peers=[],
        )
        if change:
            row["flags"].append(change["reason"])
        radios[key] = row
        if not fit and row["visits"] >= 2:
            # Repeated route exposure is worth reviewing even if the radio has
            # no companion. How far the RECEIVER travelled is the only known distance.
            trips = defaultdict(list)
            for p in ordered:
                if p["signal"] >= -82:
                    trips[p["trip"]].append(p)
            repeated = 0
            for walk in trips.values():
                if len(walk) < 5 or walk[-1]["time"] - walk[0]["time"] < 60:
                    continue
                sites = []
                for point in walk:
                    xy = (point["lat"], point["lon"])
                    if all(_distance(xy, site) > 150 for site in sites):
                        sites.append(xy)
                    if len(sites) >= 4:
                        repeated += 1
                        break
            if repeated >= 2:
                row["flags"].append(f"Heard at four separated stops on {repeated} surveys")
    # Stable fixed installations are poor evidence for shared movement.
    mobile = {key: points for key, points in tracks.items() if not radios[key]["estimate"]}
    matches = analyze(mobile, now)
    for link in matches["links"]:
        for key, other in ((link["a"], link["b"]), (link["b"], link["a"])):
            radios[key]["peers"].append(dict(id=other, score=link["score"], reasons=link["reasons"]))
            radios[key]["flags"] = list(
                dict.fromkeys(radios[key]["flags"] + matches["flags"].get(key, []))
            )
    return dict(
        radios=radios,
        links=matches["links"],
        zones=matches["zones"],
        companions=movement_groups(matches["links"]),
    )


def load(db, days, now=None, anchor=None):
    now = time.time() if now is None else now
    since = now - days * DAY
    fixes = list(
        db.execute(
            """
        SELECT stamp/1000.0,trip,lat,lon,accuracy,speed FROM fixes
        WHERE stamp BETWEEN ? AND ? AND abs(lat)<85 AND abs(lon)<=180
        ORDER BY stamp DESC LIMIT ?
    """,
            (int(since * 1000), int(now * 1000), MAX_FIXES + 1),
        )
    )
    clipped = len(fixes) > MAX_FIXES
    fixes = fixes[:MAX_FIXES][::-1]
    usable = [p for p in fixes if 0 < p[4] <= MAX_ERROR]
    snapshot = dict(
        now=now,
        fixes=len(fixes),
        usable=len(usable),
        trips=len({p[1] for p in usable}),
        latest=fixes[-1][0] if fixes else None,
        receiver=None,
        route=[],
        limited=clipped,
        radios={},
        links=[],
        zones=[],
        anchor=anchor,
        compared=0,
    )
    # Inaccurate GPS can still put a receiver on the map. Never pass those
    # points to the position, proximity or movement solvers.
    coverage = [p for p in fixes if 0 < p[4] <= 250]
    snapshot["coarse"] = {}
    snapshot["companions"] = []
    if not coverage:
        return snapshot
    last = coverage[-1]
    snapshot["receiver"] = dict(time=last[0], lat=last[2], lon=last[3], accuracy=last[4])
    snapshot["route"] = [[p[2], p[3], p[0], p[1]] for p in thin(usable, 1800)]
    raw = db.execute(
        """
        SELECT m.device,m.stamp,json_extract(m.reading,'$.signal')
        FROM measurements m JOIN endpoints e ON e.id=m.device
        WHERE m.stamp BETWEEN ? AND ? AND e.protocol IN ('Wi-Fi','BLE')
          AND json_extract(m.reading,'$.source') IN ('Pixel Wi-Fi','Pixel BLE')
          AND m.sample_id IS NOT NULL AND m.sample_id NOT LIKE 'pixel/legacy/%'
        ORDER BY m.stamp DESC LIMIT ?
    """,
        (coverage[0][0] - WINDOW, coverage[-1][0] + WINDOW, MAX_READINGS + 1),
    ).fetchall()
    snapshot["limited"] |= len(raw) > MAX_READINGS
    times = [p[0] for p in fixes]
    coarse = snapshot["coarse"]
    for key, stamp, level in raw[:MAX_READINGS]:
        i = bisect_left(times, stamp)
        f = min(fixes[max(i - 1, 0) : i + 1], key=lambda f: abs(f[0] - stamp))
        if abs(f[0] - stamp) <= WINDOW and MAX_ERROR < f[4] <= 250:
            item = coarse.setdefault(
                key, dict(count=0, time=stamp, lat=f[2], lon=f[3], accuracy=f[4], signal=level)
            )
            item["count"] += 1
            if f[4] < item["accuracy"]:
                item.update(lat=f[2], lon=f[3], accuracy=f[4], time=stamp, signal=level)
    tracks = track_points(fixes, reversed(raw[:MAX_READINGS]))
    anchors = {}
    if anchor and anchor.get("accuracy", 0) <= MAX_ERROR:
        anchors, snapshot["compared"] = anchor_readings(db, tracks, anchor)
    snapshot.update(analyze_tracks(tracks, now, anchors))
    return snapshot
