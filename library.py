"""Local history, GPS journal and rotating SQLite snapshots."""
import asyncio
from contextlib import closing
import json
import logging
import math
import re
import sqlite3
import time

from aiohttp import ClientSession, ClientError, web


def backup(root):
    folder = root / "backups"
    folder.mkdir(exist_ok=True)
    slots = [folder / f"history-{n}.db" for n in range(2)]
    dest = min(slots, key=lambda p: p.stat().st_mtime if p.exists() else 0)
    pending = dest.with_suffix(".pending")
    with closing(sqlite3.connect((root / "history.db").as_uri()+"?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(pending)) as copy:
            source.backup(copy, pages=256)
    pending.replace(dest)
    return dest.stat().st_mtime


class Library:
    def __init__(self, db, root):
        self.tiles = root/"imagery"
        self.tiles.mkdir(exist_ok=True)
        self.downloads = asyncio.Semaphore(4)
        self.db = db
        self.root = root
        self.last_backup = max((p.stat().st_mtime for p in (root/"backups").glob("history-*.db")), default=0)
        self.failed = False
        db.executescript("""
            CREATE TABLE IF NOT EXISTS measurements(
                seq INTEGER PRIMARY KEY, device TEXT, stamp REAL, reading TEXT);
            CREATE INDEX IF NOT EXISTS by_device ON measurements(device,seq);
            CREATE TABLE IF NOT EXISTS device_counts(
                device TEXT PRIMARY KEY, samples INTEGER, latest REAL);
            CREATE TRIGGER IF NOT EXISTS count_measurements AFTER INSERT ON measurements
            BEGIN
                INSERT INTO device_counts VALUES(NEW.device,1,NEW.stamp)
                ON CONFLICT(device) DO UPDATE SET samples=samples+1,latest=max(latest,excluded.latest);
            END;
            CREATE TABLE IF NOT EXISTS positions(
                device TEXT, anchor REAL, stamp REAL, x REAL, abs_y REAL, gap REAL,
                PRIMARY KEY(device,anchor,stamp)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS routes(
                trip TEXT PRIMARY KEY, device TEXT, started INTEGER, ended INTEGER, count INTEGER);
            CREATE TABLE IF NOT EXISTS fixes(
                trip TEXT, seq INTEGER, stamp INTEGER, lat REAL, lon REAL,
                accuracy REAL, speed REAL, heading REAL, PRIMARY KEY(trip,seq)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS trials(
                device TEXT PRIMARY KEY, stamp REAL, results TEXT);
        """)

    async def snapshots(self):
        while True:
            if time.time()-self.last_backup >= 21600:
                try:
                    self.last_backup = await asyncio.to_thread(backup, self.root)
                    self.failed = False
                except (OSError, sqlite3.Error):
                    self.failed = True
                    logging.exception("Could not save BeaconDesk backup")
            await asyncio.sleep(300)

    def record(self, device, **fields):
        self.db.execute("INSERT INTO measurements(device,stamp,reading) VALUES(?,?,?)",
                        (device,time.time(),json.dumps(fields,separators=(',',':'))))

    def position(self, device, anchor, x, y, gap, **fields):
        stamp=time.time()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT INTO positions VALUES(?,?,?,?,?,?)",(device,anchor,stamp,x,y,gap))
            self.record(device,source="BLE estimate",anchor=anchor,xFeet=x,absYFeet=y,gapFeet=gap,**fields)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def ingest(self, points):
        if not isinstance(points,list) or len(points)>100:
            raise web.HTTPBadRequest()
        if not points:
            return 0
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for trip,seq,stamp,lat,lon,accuracy,speed,heading in points:
                if not (isinstance(trip,str) and re.fullmatch("[a-f0-9]{32}",trip)
                        and type(seq) is int and 0<seq<2**63 and type(stamp) is int and 0<stamp<2**53
                        and all(type(v) in (int,float) and math.isfinite(v)
                                for v in (lat,lon,accuracy,speed,heading))
                        and -90<=lat<=90 and -180<=lon<=180 and accuracy>0):
                    raise ValueError
                added = self.db.execute("INSERT OR IGNORE INTO fixes VALUES(?,?,?,?,?,?,?,?)",
                                        (trip,seq,stamp,lat,lon,accuracy,speed,heading))
                if added.rowcount:
                    self.db.execute("""
                        INSERT INTO routes VALUES(?, 'pixel', ?, ?, 1)
                        ON CONFLICT(trip) DO UPDATE SET started=min(started,excluded.started),
                            ended=max(ended,excluded.ended),count=count+1
                    """,(trip,stamp,stamp))
            self.db.execute("COMMIT")
        except (TypeError,ValueError,OverflowError):
            self.db.execute("ROLLBACK")
            raise web.HTTPBadRequest(text="Invalid GPS batch")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return points[-1][1]

    async def imagery(self, tile):
        if not isinstance(tile,list) or len(tile)!=3 or any(type(v) is not int for v in tile):
            raise web.HTTPBadRequest()
        z,x,y=tile
        if not 2<=z<=16 or not 0<=x<2**z or not 0<=y<2**z:
            raise web.HTTPBadRequest()
        path=self.tiles/f"{z}-{x}-{y}.jpg"
        async with self.downloads:
            if not path.exists():
                url=f"https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"
                try:
                    async with ClientSession() as client:
                        async with client.get(url,timeout=12) as response:
                            data=await response.read()
                            if response.status!=200 or not data.startswith((b"\xff\xd8",b"\x89PNG")):
                                raise web.HTTPNotFound()
                    temporary=path.with_suffix(".part")
                    temporary.write_bytes(data)
                    temporary.replace(path)
                except (ClientError,asyncio.TimeoutError,OSError):
                    raise web.HTTPBadGateway()
        return web.FileResponse(path,headers={"Cache-Control":"private, max-age=86400"})

    def query(self, payload):
        if payload.get("library"):
            return dict(routes=self.db.execute(
                "SELECT trip,device,started,ended,count FROM routes ORDER BY ended DESC").fetchall(),
                sessions=self.db.execute("""
                    SELECT device,anchor,count(*) FROM positions GROUP BY device,anchor ORDER BY anchor DESC
                """).fetchall(),
                backup=self.last_backup,failed=self.failed,
                devices=self.db.execute(
                    "SELECT device,samples,latest FROM device_counts ORDER BY latest DESC").fetchall())
        if "trip" in payload:
            return self.db.execute("""SELECT seq,stamp,lat,lon,accuracy,speed,heading FROM fixes
                WHERE trip=? AND seq>? ORDER BY seq LIMIT 5000""",
                (payload["trip"],int(payload.get("after",0)))).fetchall()
        if "geometry" in payload:
            return self.db.execute("""SELECT stamp,x,abs_y,gap FROM positions
                WHERE device=? AND anchor=? AND stamp>? ORDER BY stamp LIMIT 5000""",
                (payload["geometry"],payload["anchor"],payload.get("after",0))).fetchall()
        if "observations" in payload:
            return self.db.execute("""SELECT seq,stamp,reading FROM measurements
                WHERE device=? AND seq>? ORDER BY seq LIMIT 5000""",
                (payload["observations"],int(payload.get("after",0)))).fetchall()
