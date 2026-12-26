# positioning.py
import math
from statistics import median

_EARTH = 6371000.0


def _distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _hull(points):
    def half(seq):
        result = []
        for p in seq:
            while len(result) >= 2:
                a, b = result[-2:]
                if (b[0] - a[0]) * (p[1] - a[1]) > (b[1] - a[1]) * (p[0] - a[0]):
                    break
                result.pop()
            result.append(p)
        return result[:-1]

    ordered = sorted(set(points))
    return half(ordered) + half(reversed(ordered))


def _loss(errors):
    # Huber loss limits the influence of unusually strong or weak readings.
    return sum(e * e if e <= 6 else 12 * e - 36 for e in errors) / len(errors)


def estimate(points, anchor=None):
    """Estimate a stationary source and its sampled area. Radius is heuristic.

    anchor is one fixed receiver with a different antenna: its level may differ
    from the walking receiver's model by up to anchor["tolerance"] dB for free.
    """
    rows = []
    for p in points:
        try:
            row = tuple(float(p[k]) for k in ("lat", "lon", "accuracy", "signal", "time"))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        lat, lon, acc, signal, _ = row
        if (
            all(map(math.isfinite, row))
            and abs(lat) < 89.9
            and abs(lon) <= 180
            and 0 < acc <= 50
            and -130 <= signal < 0
        ):
            rows.append(row)
    if len(rows) < 5:
        return None

    lat0 = median(r[0] for r in rows)
    lon0 = rows[0][1]
    dy = math.radians(1) * _EARTH
    dx = dy * math.cos(math.radians(lat0))

    def coordinates(x, y):
        return [lat0 + y / dy, (lon0 + x / dx + 180) % 360 - 180]

    fixes = [
        (((lon - lon0 + 180) % 360 - 180) * dx, (lat - lat0) * dy, acc, s)
        for lat, lon, acc, s, _ in rows
    ]
    # Reduce long stops BEFORE computing the center. A majority of samples at
    # one stop otherwise collapses the median spatial spread to zero.
    spacing = max(5.0, median(p[2] for p in fixes))
    cells = {}
    for x, y, acc, signal in fixes:
        if acc <= 3 * spacing:
            key = (round(x / spacing), round(y / spacing))
            cells.setdefault(key, []).append((x, y, acc, signal))
    samples = [tuple(map(median, zip(*group))) for group in cells.values()]
    samples.sort(key=lambda p: (p[2], p[0], p[1]))
    if not samples:
        return None
    center = tuple(median(p[i] for p in samples) for i in (0, 1))
    scale = median(_distance(p, center) for p in samples)
    if scale < spacing:
        return None
    selected = []
    for p in samples:
        if _distance(p, center) <= 3.5 * scale and all(_distance(p, q) >= spacing for q in selected):
            selected.append(p)
    if len(selected) < 5:
        return None

    home = None
    if anchor:
        home = (
            ((anchor["lon"] - lon0 + 180) % 360 - 180) * dx,
            (anchor["lat"] - lat0) * dy,
        )

    def geometry(data):
        hull = _hull([p[:2] for p in data])
        if len(hull) < 3:
            return None
        edges = list(zip(hull, hull[1:] + hull[:1]))
        area = abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in edges)) / 2
        width = max(p[0] for p in hull) - min(p[0] for p in hull)
        height = max(p[1] for p in hull) - min(p[1] for p in hull)
        span = math.hypot(width, height)
        if area < max(0.075 * span**2, 4 * spacing**2):
            return None
        return hull, span

    def fit(data):
        shape = geometry(data)
        if not shape:
            return None
        hull, span = shape
        x, y = (median(p[i] for p in data) for i in (0, 1))
        step = span / 8
        trials = []
        for size in (8, 3, 3, 3):
            candidates = []
            for i in range(-size, size + 1):
                for j in range(-size, size + 1):
                    pos = (x + i * step, y + j * step)
                    logs = [math.log10(max(_distance(pos, p), p[2], 1)) for p in data]
                    for slope in (15, 20, 25, 30, 35, 40):
                        levels = [p[3] + slope * d for p, d in zip(data, logs)]
                        level = median(levels)
                        errors = [abs(v - level) for v in levels]
                        weighted = errors
                        if home:
                            d = math.log10(max(_distance(pos, home), anchor["accuracy"], 1))
                            miss = abs(anchor["signal"] + slope * d - level) - anchor["tolerance"]
                            # One long fixed listen counts like a few walking sites.
                            weighted = errors + [max(0.0, miss)] * 3
                        candidates.append((_loss(weighted), pos, errors))
            best = min(candidates)
            trials.extend(candidates)
            x, y = best[1]
            step /= 3
        return best, trials, hull, span

    result = fit(selected)
    if not result:
        return None
    errors = result[0][2]
    cutoff = max(9, 3 * median(errors))
    clean = [p for p, e in zip(selected, errors) if e <= cutoff]
    if len(clean) < max(5, 0.7 * len(selected)):
        return None
    if len(clean) != len(selected):
        result = fit(clean)
        if not result:
            return None

    (score, pos, errors), trials, hull, span = result
    signals = [p[3] for p in clean]
    baseline = median(signals)
    flat = _loss([abs(s - baseline) for s in signals])
    if flat < 4 or score > 0.65 * flat or median(errors) > 6:
        return None
    viewpoints = [p[:2] for p in clean] + ([home] if home else [])
    angles = sorted(
        math.atan2(p[1] - pos[1], p[0] - pos[0]) for p in viewpoints if _distance(pos, p) >= spacing / 2
    )
    if len(angles) < 3 or max(
        b - a for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi])
    ) > math.radians(200):
        return None

    ambiguity = max(
        (_distance(pos, q) for loss, q, _ in trials if loss <= score + max(2, score * 0.25)), default=0
    )
    radius = max(spacing, ambiguity, span * 0.08, median(p[2] for p in clean))
    confidence = "low"
    if len(clean) >= 8 and radius <= 0.35 * span and median(errors) <= 4:
        confidence = "medium"
    if len(clean) >= 16 and radius <= 0.18 * span and median(errors) <= 2.5:
        confidence = "high"
    lat, lon = coordinates(*pos)
    return dict(
        lat=lat,
        lon=lon,
        radius=radius,
        outline=[coordinates(*p) for p in hull],
        confidence=confidence,
        count=len(clean),
        method="robust log-distance RSSI fit",
        pc=bool(home),
    )
