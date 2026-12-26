"""The dashboard's radar reply: estimated areas, and everything else without a position.

History is read in a background thread on a read-only connection and cached, so
a request never waits. A signal without a position gets no point and no angle.
"""
from contextlib import closing
from pathlib import Path
import json
import logging
import math
import sqlite3
import threading
import time

import locate

ESTIMATE = True         # False lists every signal as unplaced; reported positions stay
LIVE_S = 90
REFRESH_S, ESTIMATE_S = 60, 300
BUDGET_S = 20           # per estimating pass; the rest wait for the next
WINDOW_S = 30 * 86400
MAX_READINGS, MAX_OLD = 50000, 500
WAITING = "No area has been estimated: it needs Pixel Wi-Fi readings with GPS from more than one walk."
REASONS = dict(
    ble="Bluetooth address type is not recorded, so it could be randomized or moving.",
    lan="The router hears it from one fixed place, which gives no area.",
    cell="A cellular reading does not identify one transmitter.",
    remoteid="No current position was broadcast.",
    other="This source gives no position.")


def home_value(value):
    """The owner-chosen PC location, or None."""
    if value is None:
        return None
    if isinstance(value, dict) and set(value) == {"lat", "lon"}:
        lat, lon = value["lat"], value["lon"]
        if all(type(v) in (int, float) for v in (lat, lon)) and -85 <= lat <= 85 and -180 <= lon <= 180:
            return dict(lat=lat, lon=lon)
    raise ValueError("Home needs a latitude from -85 to 85 and a longitude from -180 to 180.")


def entry(key, kind, label, rssi, seen):
    level = round(rssi) if isinstance(rssi, (int, float)) and math.isfinite(rssi) and -200 < rssi < 0 else None
    return dict(id=key, kind=kind, label=str(label or "")[:80], rssi=level, lastSeen=int(seen))


def live_entries(wall, mono, devices, lan, tracks, radios, remote_id):
    """What the monitor holds in memory right now."""
    found = []
    for key, row in devices.items():
        found.append(entry(key, "ble", row.get("name"), row.get("r"), wall - (mono - row["last"])))
    for key, row in lan.items():
        if key in tracks and row.get("state") in ("Connected", "Wired"):
            signal = str(row.get("signal", ""))
            level = int(signal) if signal[:1] == "-" and signal[1:].isdigit() else None
            found.append(entry(key, "lan", row.get("name"), level, tracks[key].last))
    for store in (radios.phone, radios.pc):  # the PC's row has the network name
        for key, row in store.items():
            found.append(entry(key, "wifi", row.get("label"), row.get("dbm"), row["stamp"]))
    for i, cell in enumerate(radios.cells):
        name = f"{cell['mode']} band {cell['band']} channel {cell['channel']} #{i}"
        found.append(entry(name, "cell", name, cell["dbm"], cell["stamp"]))
    if remote_id.get("last") and not radios.air:
        found.append(entry("remoteid", "remoteid", "Drone Remote ID", remote_id.get("strength"), remote_id["last"]))
    return found


class Radar:
    def __init__(self, path):
        self.path = Path(path)
        self.recorded, self.areas, self.reasons, self.cache = [], {}, {}, {}
        self.read_at = self.estimated_at = None
        self.thread = None

    def refresh(self):
        try:
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                self.recorded = self.inventory(db)
                if ESTIMATE and (self.estimated_at is None or time.monotonic() - self.estimated_at >= ESTIMATE_S):
                    self.estimate(db)
                    self.estimated_at = time.monotonic()
        except Exception:
            logging.exception("Radar history could not be read")

    def inventory(self, db):
        found = {}
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "visits" in tables:
            for key, last, name, source in db.execute("SELECT id,last,name,source FROM visits"):
                found[key] = entry(key, "ble" if source == "BLE" else "lan", name, None, last)
        if "radio_observations" in tables:
            for source, key, stamp, dbm in db.execute(
                    "SELECT source,ref,max(stamp),dbm FROM radio_observations GROUP BY source,ref"):
                kind = ("wifi" if source.endswith("Wi-Fi") else "ble" if source.endswith("BLE")
                        else "cell" if source == "Cell" else "other")
                old = found.get(key)
                if not old or stamp >= old["lastSeen"]:
                    found[key] = entry(key, kind, old["label"] if old else key if kind == "cell" else "", dbm, stamp)
        newest = sorted(found.values(), key=lambda row: -row["lastSeen"])[:MAX_OLD]
        for row in newest:
            if row["kind"] == "wifi":
                saved = self.pc_reading(db, row["id"])
                row["label"] = str(saved.get("name") or "")[:80] if saved else ""
        return newest

    def pc_reading(self, db, key):
        saved = db.execute("""SELECT reading FROM measurements WHERE device=?
            AND json_extract(reading,'$.source')='PC Wi-Fi' ORDER BY seq DESC LIMIT 1""", (key,)).fetchone()
        return json.loads(saved[0]) if saved else None

    def estimate(self, db):
        since, deadline = time.time() - WINDOW_S, time.monotonic() + BUDGET_S
        heard = {}
        for key, stamp, reading in db.execute(
                """SELECT device,stamp,reading FROM measurements WHERE stamp>=?
                   AND json_extract(reading,'$.source')='Pixel Wi-Fi' ORDER BY seq DESC LIMIT ?""",
                (since, MAX_READINGS)):
            heard.setdefault(key, []).append((stamp, dict(json.loads(reading), ref=key)))
        fixes = db.execute("""SELECT elapsed,stamp,lat,lon,accuracy,speed FROM fixes
            WHERE elapsed IS NOT NULL AND stamp>=?""", (since * 1000,)).fetchall()
        areas, reasons = {}, {}
        for key, rows in heard.items():
            mark = len(rows), max(stamp for stamp, _ in rows)
            if self.cache.get(key, (None,))[0] != mark:
                if time.monotonic() > deadline:
                    continue
                readings = [reading for _, reading in rows]
                saved = self.pc_reading(db, key)
                if saved:
                    readings.append(dict(saved, ref=key))
                self.cache[key] = mark, locate.estimate(fixes, readings)[0], saved
                time.sleep(0)
            _, result, saved = self.cache[key]
            if result["status"] == "estimate":
                areas[key] = dict(id=key, kind="wifi", label=str((saved or {}).get("name") or "")[:80],
                                  lat=result["lat"], lon=result["lon"], radiusM=result["radiusMetres"],
                                  samples=result["readings"], lastSeen=int(mark[1]))
            else:
                reasons[key] = result["reason"]
        self.cache = {key: value for key, value in self.cache.items() if key in heard}
        self.areas, self.reasons = areas, reasons

    def reply(self, home, live, air, known, aliases):
        now = time.time()
        if ((self.read_at is None or time.monotonic() - self.read_at >= REFRESH_S)
                and not (self.thread and self.thread.is_alive())):
            self.read_at = time.monotonic()
            self.thread = threading.Thread(target=self.refresh, daemon=True)
            self.thread.start()
        signals = {row["id"]: row for row in self.recorded}
        for row in live:
            old = signals.get(row["id"])
            signals[row["id"]] = dict(row, label=row["label"] or (old or {}).get("label", ""))

        def marks(key, label, seen):
            return dict(label=aliases.get(key) or known.get(key) or label or "Unnamed",
                        live=now - seen <= LIVE_S, own=key in known)

        areas, unplaced = [], []
        if ESTIMATE:
            for key, area in list(self.areas.items()):
                current = signals.pop(key, None)
                seen = max(area["lastSeen"], current["lastSeen"] if current else 0)
                name = (current and current["label"]) or area["label"]
                areas.append(dict(area, lastSeen=seen, **marks(key, name, seen)))
        if air:
            signals.pop("remoteid", None)
            if now - air["stamp"] <= LIVE_S:
                # Broadcast by the aircraft itself. The radius is the smallest drawn, not its accuracy.
                areas.append(dict(id="remoteid", kind="remoteid", label="Drone (reported position)",
                                  lat=air["lat"], lon=air["lon"], radiusM=10, samples=1,
                                  lastSeen=int(air["stamp"]), live=True, own=False, source="reported"))
            else:
                signals["remoteid"] = entry("remoteid", "remoteid", "Drone Remote ID", None, air["stamp"])
        for key, row in signals.items():
            reason = self.reasons.get(key, WAITING) if row["kind"] == "wifi" else REASONS[row["kind"]]
            unplaced.append(dict(row, reason=reason, **marks(key, row["label"], row["lastSeen"])))
        return dict(generated=int(now), home=home, areas=areas, unplaced=unplaced)
