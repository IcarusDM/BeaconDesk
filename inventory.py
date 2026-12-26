"""One write path for radio observations. Group edits only change membership."""

import hashlib
import hmac
import json
import re
import secrets
import time

from library import Library

# The PC hears many advertisements a second. History keeps one per device in this long.
PC_BLE_SECONDS = 2
# Some phone readings carry only an age in whole seconds. Their computed time shifts
# by a second with rounding, and by another when a report arrives late.
AGE_SLACK_SECONDS = 2


def endpoint(salt, protocol, address):
    digits = re.sub("[:-]", "", address).lower()
    if not re.fullmatch("[0-9a-f]{12}", digits) or digits in ("0" * 12, "f" * 12, "020000000000"):
        raise ValueError("Invalid radio address")
    return hmac.new(salt, f"{protocol}/{digits}".encode(), hashlib.sha256).hexdigest()[:24]


class Inventory(Library):
    def __init__(self, db, root):
        super().__init__(db, root)
        self.kept = {}  # device -> monotonic time of its last stored PC BLE reading
        db.executescript("""
            CREATE TABLE IF NOT EXISTS inventory_settings(salt BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS endpoints(
                id TEXT PRIMARY KEY, cluster TEXT NOT NULL, protocol TEXT NOT NULL,
                first REAL, last REAL, name TEXT, kind TEXT, reason TEXT, evidence TEXT);
            CREATE INDEX IF NOT EXISTS membership ON endpoints(cluster);
            CREATE TABLE IF NOT EXISTS labels(cluster TEXT PRIMARY KEY, label TEXT);
            CREATE TABLE IF NOT EXISTS radio_details(
                id TEXT, source TEXT, stamp REAL, metadata TEXT,
                PRIMARY KEY(id,source));
            CREATE TABLE IF NOT EXISTS receivers(
                id TEXT, source TEXT, last REAL, signal INTEGER, mhz INTEGER, samples INTEGER,
                PRIMARY KEY(id,source));
            CREATE INDEX IF NOT EXISTS endpoint_time ON measurements(device,stamp DESC);
        """)
        db.execute(
            "INSERT INTO inventory_settings SELECT ? WHERE NOT EXISTS (SELECT 1 FROM inventory_settings)",
            (secrets.token_bytes(32),),
        )
        self.salt = db.execute("SELECT salt FROM inventory_settings").fetchone()[0]

    def observe(self, protocol, address, source, signal, **fields):
        key = endpoint(self.salt, protocol, address)
        meta = fields.setdefault("details", {})
        meta["mac"] = ":".join(re.findall("..", re.sub("[:-]", "", address).upper()))
        self.record(key, protocol=protocol, source=source, signal=signal, **fields)
        return key

    def record(self, device, *, observed=None, sample_id=None, **fields):
        # The receiver passes the already selected PC endpoint back for Pixel BLE.
        if fields["source"] == "Pixel BLE":
            fields["protocol"] = "BLE"
            if "details" not in fields:
                row = self.db.execute(
                    """
                    SELECT json_extract(metadata,'$.mac') FROM radio_details
                    WHERE id=? AND source='PC BLE'
                """,
                    (device,),
                ).fetchone()
                if row and row[0]:
                    fields["details"] = {"mac": row[0], "focused": True}
        if "protocol" not in fields:
            return super().record(device, observed=observed, sample_id=sample_id, **fields)
        stamp = time.time() if observed is None else observed
        value = fields["signal"]
        limit = 20 if fields["protocol"] == "BLE" else -1
        if value is not None and (type(value) is not int or value == 0 or not -160 <= value <= limit):
            return False
        if not 0 < stamp <= time.time() + 5:
            return False
        fields.setdefault("received", time.time())
        evidence = json.dumps(fields.get("evidence", []))
        details = fields.pop("details", None)
        # A PC BLE reading that is not due for history still updates everything current.
        limited = fields["source"] == "PC BLE"
        tick = time.monotonic() if limited else None
        keep = not (limited and device in self.kept and tick - self.kept[device] < PC_BLE_SECONDS)
        aged = fields["source"] == "Pixel cell" or str(sample_id).startswith("pixel/legacy/")
        with self.transaction():
            # Compared with the stored time, which never moves, so later repeats match too.
            if aged and self.db.execute(
                """
                SELECT 1 FROM measurements
                WHERE device=? AND stamp BETWEEN ? AND ?
                  AND (sample_id LIKE 'pixel/legacy/%' OR json_extract(reading,'$.source')='Pixel cell')
                  AND json_extract(reading,'$.source')=? AND json_extract(reading,'$.signal') IS ?
                  AND json_extract(reading,'$.serving') IS ? AND json_extract(reading,'$.mhz') IS ?
            """,
                (
                    device,
                    stamp - AGE_SLACK_SECONDS,
                    stamp + AGE_SLACK_SECONDS,
                    fields["source"],
                    value,
                    fields.get("serving"),
                    fields.get("mhz"),
                ),
            ).fetchone():
                return False
            if keep and not super().record(device, observed=stamp, sample_id=sample_id, **fields):
                # The first repeated scan after an upgrade can fill in missing metadata.
                if details and sample_id:
                    self.db.execute(
                        """
                        INSERT OR IGNORE INTO radio_details
                        SELECT id,source,last,? FROM receivers
                        WHERE id=? AND source=? AND last BETWEEN ? AND ?
                    """,
                        (json.dumps(details), device, fields["source"], stamp - 0.002, stamp + 0.002),
                    )
                return False
            self.db.execute(
                """
                INSERT INTO endpoints VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    first=min(first,excluded.first), last=max(last,excluded.last),
                    name=CASE WHEN excluded.name!='' AND (name='' OR excluded.last>=last)
                              THEN excluded.name ELSE name END,
                    kind=CASE WHEN excluded.kind IS NOT NULL AND (kind IS NULL OR excluded.last>=last)
                              THEN excluded.kind ELSE kind END,
                    reason=CASE WHEN excluded.kind IS NOT NULL AND (kind IS NULL OR excluded.last>=last)
                                THEN excluded.reason ELSE reason END,
                    evidence=CASE WHEN excluded.evidence!='[]' AND (evidence='[]' OR excluded.last>=last)
                                  THEN excluded.evidence ELSE evidence END
            """,
                (
                    device,
                    device,
                    fields["protocol"],
                    stamp,
                    stamp,
                    fields.get("name", "")[:100],
                    fields.get("kind"),
                    fields.get("reason"),
                    evidence,
                ),
            )
            self.db.execute(
                """
                INSERT INTO receivers VALUES(?,?,?,?,?,1)
                ON CONFLICT(id,source) DO UPDATE SET
                    samples=samples+?, last=max(last,excluded.last),
                    signal=CASE WHEN excluded.last>=last THEN excluded.signal ELSE signal END,
                    mhz=CASE WHEN excluded.last>=last THEN excluded.mhz ELSE mhz END
            """,
                (device, fields["source"], stamp, value, fields.get("mhz"), int(keep)),
            )
            if details:
                self.db.execute(
                    """
                    INSERT INTO radio_details VALUES(?,?,?,?)
                    ON CONFLICT(id,source) DO UPDATE SET stamp=excluded.stamp,metadata=excluded.metadata
                    WHERE excluded.stamp>=stamp
                """,
                    (device, fields["source"], stamp, json.dumps(details)),
                )
        if limited and keep:
            self.kept[device] = tick  # only once the write has committed
        return keep

    def edit(self, action, key, value):
        def group(ref):
            row = self.db.execute("SELECT cluster,protocol FROM endpoints WHERE id=?", (ref,)).fetchone()
            if not row or row[1] == "Cell":
                raise ValueError("Select a radio endpoint")
            return row[0]

        with self.transaction():
            current = group(key)
            if action == "label":
                self.db.execute(
                    "INSERT OR REPLACE INTO labels VALUES(?,?)", (current, value.strip()[:60])
                )
            elif action == "link":
                destination = group(value)
                self.db.execute("UPDATE endpoints SET cluster=? WHERE id=?", (destination, key))
            elif action == "split":
                self.db.execute(
                    "UPDATE endpoints SET cluster=? WHERE id=?", (secrets.token_hex(12), key)
                )
            else:
                raise ValueError("Unknown edit")
            self.db.execute("DELETE FROM labels WHERE cluster NOT IN (SELECT cluster FROM endpoints)")

    def inventory(self):
        rows = self.db.execute("""
            SELECT e.id,cluster,protocol,first,e.last,name,kind,reason,evidence,label,
                   r.source,r.last,signal,mhz,samples,d.metadata
            FROM endpoints e JOIN receivers r ON r.id=e.id LEFT JOIN labels USING(cluster)
            LEFT JOIN radio_details d ON d.id=e.id AND d.source=r.source
            ORDER BY e.last DESC,e.id,r.last DESC
        """)
        groups = {}
        for (
            key,
            group,
            protocol,
            first,
            last,
            name,
            kind,
            reason,
            evidence,
            label,
            source,
            stamp,
            signal,
            mhz,
            count,
            metadata,
        ) in rows:
            item = groups.setdefault(group, dict(id=group, label=label, last=last, members={}))
            member = item["members"].setdefault(
                key,
                dict(
                    id=key,
                    protocol=protocol,
                    first=first,
                    last=last,
                    name=name,
                    kind=kind,
                    reason=reason,
                    evidence=json.loads(evidence),
                    sources=[],
                ),
            )
            member["sources"].append(
                dict(
                    source=source,
                    last=stamp,
                    signal=signal,
                    mhz=mhz,
                    count=count,
                    details=json.loads(metadata or "{}"),
                )
            )
        for item in groups.values():
            item["members"] = list(item["members"].values())
        return list(groups.values())

    def history(self, key, source, before):
        rows = self.db.execute(
            """
            SELECT seq,stamp,reading FROM measurements
            WHERE device=? AND json_extract(reading,'$.source')=? AND seq<?
            ORDER BY seq DESC LIMIT 60
        """,
            (key, source, before),
        )
        return [dict(seq=seq, time=stamp, **json.loads(reading)) for seq, stamp, reading in rows]
