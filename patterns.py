"""Co-travel evidence from shared receiver observations, never transmitter locations."""

from collections import Counter, defaultdict
from itertools import combinations, groupby
from math import asin, cos, isfinite, radians, sin, sqrt

EARTH = 6_371_000
MAX_GROUP = 12
MAX_GAP = 180
MAX_ACCURACY = 35


def _distance(p, q):
    lat, lon = map(radians, p)
    other_lat, other_lon = map(radians, q)
    h = sin((other_lat - lat) / 2) ** 2
    h += cos(lat) * cos(other_lat) * sin((other_lon - lon) / 2) ** 2
    return 2 * EARTH * asin(sqrt(min(1, h)))


def _frames(tracks, now):
    rows = []
    for radio, sightings in tracks.items():
        for row in sightings:
            try:
                t, lat, lon, acc = (float(row[k]) for k in ("time", "lat", "lon", "accuracy"))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not (isfinite(t) and t <= now and -90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            if 0 < acc <= MAX_ACCURACY:
                rows.append((str(row.get("trip") or ""), t, radio, (lat, lon), acc))
    rows.sort(key=lambda r: (r[0], r[1]))
    for trip, run in groupby(rows, key=lambda r: r[0]):
        frame = {}
        start = 0.0
        for _, t, radio, point, acc in run:
            if frame and t - start > 3:
                yield trip, start, frame
                frame = {}
            if not frame:
                start = t
            if radio not in frame or acc < frame[radio][1]:
                frame[radio] = (point, acc)
        if frame:
            yield trip, start, frame


def _movement(samples):
    """Keep spatially distinct fixes within each continuous stretch of a run."""
    accepted = []
    stretch = []
    previous = None
    for sample in samples:
        trip, t, point, acc, _ = sample
        if previous:
            gap = t - previous[1]
            if (
                trip != previous[0]
                or gap > MAX_GAP
                or _distance(point, previous[2]) > 65 * gap + acc + previous[3]
            ):
                stretch = []
        previous = sample
        if not stretch:
            stretch.append(sample)
            continue
        last = stretch[-1]
        if _distance(point, last[2]) < max(120, 2 * (acc + last[3])):
            continue
        stretch.append(sample)
        if len(stretch) == 2:
            accepted.append(last)
        accepted.append(sample)
    return accepted


def analyze(tracks, now):
    order = {radio: i for i, radio in enumerate(tracks)}
    seen = Counter()
    pairs = defaultdict(list)
    total = 0
    for trip, t, frame in _frames(tracks, now):
        total += 1
        seen.update(frame.keys())
        if len(frame) > MAX_GROUP:
            continue
        for a, b in combinations(sorted(frame, key=order.get), 2):
            p, acc = frame[a]
            q, other = frame[b]
            if _distance(p, q) <= 30 + acc + other:
                pairs[a, b].append((trip, t, p, max(acc, other), len(frame)))

    links, flags = [], defaultdict(set)
    zones = {}
    for (a, b), samples in pairs.items():
        moving = _movement(samples)
        if len(moving) < 3:
            continue
        runs = {s[0] for s in moving if s[0]}
        # A return to the starting site alone adds no new place.
        places = []
        for _, _, point, acc, _ in moving:
            if all(_distance(point, p) >= max(120, 2 * (acc + err)) for p, err in places):
                places.append((point, acc))
                if len(places) == 3:
                    break
        if len(places) < 3 and len(runs) < 2:
            continue
        if max(s[1] for s in moving) - min(s[1] for s in moving) < 20:
            continue

        count = len(moving)
        score = 40 + min(30, 5 * count) + (15 if len(runs) >= 2 else 0)
        reasons = [
            f"{count} shared receiver fixes during movement",
            f"At least {len(places)} distinct receiver locations",
        ]
        if len(runs) >= 2:
            reasons.append(f"Movement repeated on {len(runs)} runs")
        crowd = sum(max(0, s[4] - 2) for s in moving) / count
        if crowd:
            score -= round(5 * crowd)
            reasons.append("Other radios were present during movement")
        if total >= 10 and max(seen[a], seen[b]) >= 0.8 * total:
            score -= 15
            reasons.append("A radio appeared in most receiver scans")
        if len(samples) < 0.4 * max(seen[a], seen[b]):
            score -= 10
            reasons.append("Many sightings occurred separately")
        if score < 30:
            continue
        # Store only positions where BOTH radios were heard. Never join
        # their independent last sightings as if that were a shared route.
        paths = []
        last_trip = last_time = None
        for trip, t, point, _, _ in moving:
            if trip != last_trip or last_time is None or t - last_time > MAX_GAP:
                paths.append([])
            paths[-1].append(list(point))
            last_trip, last_time = trip, t
        links.append(dict(a=a, b=b, score=min(100, score), reasons=reasons, paths=paths))
        for radio in (a, b):
            flags[radio].add("Repeated proximity beyond one site")

        # Fixed cells bound lookup cost. Report a measured radius around a real fix.
        for trip, t, point, acc, _ in moving:
            lat, lon = point
            cell = (round(lat * 1000), round(lon * 1000))
            zone = zones.setdefault(cell, dict(center=point, radius=0, ids=set(), visits=set()))
            zone["radius"] = max(zone["radius"], _distance(point, zone["center"]) + acc)
            zone["ids"].update((a, b))
            zone["visits"].add((trip, t))

    result = []
    for zone in zones.values():
        visits = zone["visits"]
        times = [t for _, t in visits]
        if len({trip for trip, _ in visits}) < 2 and max(times) - min(times) < 600:
            continue
        lat, lon = zone["center"]
        result.append(
            dict(
                lat=lat,
                lon=lon,
                radius=max(1, round(zone["radius"] + 0.5)),
                ids=sorted(zone["ids"], key=order.get),
                title="Recurring receiver location",
                reason="Linked radios were observed here on separate visits",
            )
        )
    links.sort(key=lambda link: -link["score"])
    return dict(links=links, zones=result, flags={k: sorted(v) for k, v in flags.items()})
