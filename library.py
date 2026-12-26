"""Local history, GPS journal and rotating SQLite snapshots."""
import asyncio
import uuid
from contextlib import closing, contextmanager, suppress
import json
import logging
import math
import os
import re
import sqlite3
import time
import zlib

from aiohttp import ClientSession, ClientError, web


# Every table and column of an up-to-date history database, Inventory's included.
# A database with tables but without all of these is copied before it changes.
CURRENT = {
    "measurements": "seq device stamp reading session sample_id",
    "device_counts": "device samples latest",
    "positions": "seq device anchor stamp x abs_y gap session",
    "routes": "trip device started ended count",
    "fixes": "trip seq stamp lat lon accuracy speed heading elapsed",
    "trials": "device stamp results",
    "rejected_fixes": "point received",
    "inventory_settings": "salt",
    "endpoints": "id cluster protocol first last name kind reason evidence",
    "labels": "cluster label",
    "radio_details": "id source stamp metadata",
    "receivers": "id source last signal mhz samples",
}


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


def save_before_upgrade(db, root):
    """Copy an older history database before any of its schema changes.

    Raises if the copy cannot be saved, so that the upgrade does not happen.
    A new or up-to-date database is left alone, and so are earlier copies.

    Once saved, the database is marked (user_version) with the shape it is being
    upgraded to, until a later start finds that shape complete. A mark found on
    an incomplete database means an upgrade was cut off, or was not seen to
    finish: the copy of the original is kept, and the database as it is now,
    which may hold newer rows, goes to a second file that each retry replaces.

    The keeper (serve.py) takes the pending file's time as the sign of progress.
    """
    tables = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()
    if not tables:
        return
    shape = zlib.crc32(repr(sorted(CURRENT.items())).encode()) & 0x7FFFFFFF  # fits user_version
    mark = db.execute("PRAGMA user_version").fetchone()[0]
    if all(set(columns.split()) <= {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
           for table, columns in CURRENT.items()):
        if mark == shape:  # finished. Another shape's mark is not ours to clear.
            db.execute("PRAGMA user_version=0")
        return
    target = root / "history.before-upgrade.db"
    if mark and target.is_file():
        target = root / "history.before-upgrade.retry.db"
    pending = root / "history.before-upgrade.pending"
    pending.unlink(missing_ok=True)  # cut off last time
    copied = 0

    def advanced(status, remaining, total):
        nonlocal copied
        if total - remaining > copied:  # also called, without new pages, while SQLite is busy
            copied = total - remaining
            with suppress(OSError):
                os.utime(pending)

    try:
        with closing(sqlite3.connect(pending)) as copy:
            db.backup(copy, pages=256, progress=advanced)
            copy.execute("PRAGMA journal_mode=DELETE")  # a single file, no -wal beside it
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    db.execute(f"PRAGMA user_version={shape}")  # only after the copy is in place
    logging.warning("Saved a copy of the history database before upgrading it: %s", target.name)


def tile_url(z,x,y):
    """USGS tiles stop at level 16. Closer views use Esri World Imagery."""
    if z<=16:
        return f"https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"
    return f"https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"


def imagery_allowed(headers, dashboard):
    """Refuse other web pages, which could learn which tiles are saved or force downloads."""
    site = headers.get("Sec-Fetch-Site")
    if site is not None:
        return site in ("same-origin", "none")
    # Older browsers: a page can strip its own referrer, but cannot send ours.
    return headers.get("Referer", "").startswith(dashboard)


class Library:
    def __init__(self, db, root):
        self.tiles = root/"imagery"
        self.tiles.mkdir(exist_ok=True)
        self.downloads = asyncio.Semaphore(4)
        self.tile_locks = [asyncio.Lock() for _ in range(64)]
        # Index ancestor cells so saved detail survives changes in zoom after a restart.
        self.cached_children = {}
        for image in self.tiles.glob("*.jpg"):
            match=re.fullmatch(r"([0-9]{1,2})-([0-9]{1,6})-([0-9]{1,6})",image.stem)
            if match:
                self.index_tile(*map(int,match.groups()))
        self.db = db
        self.root = root
        self.last_backup = max((p.stat().st_mtime for p in (root/"backups").glob("history-*.db")), default=0)
        self.failed = False
        save_before_upgrade(db, root)  # before the first schema statement, here or in a subclass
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
            CREATE TABLE IF NOT EXISTS rejected_fixes(point TEXT PRIMARY KEY, received REAL);
        """)

        self.run = uuid.uuid4().hex
        self.db.create_function("archive_run", 0, lambda: self.run)
        with self.transaction():
            if "session" not in {r[1] for r in db.execute("PRAGMA table_info(measurements)")}:
                db.execute("ALTER TABLE measurements ADD COLUMN session TEXT")
                db.execute("ALTER TABLE measurements ADD COLUMN sample_id TEXT")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS sample_identity
                          ON measurements(device,sample_id) WHERE sample_id IS NOT NULL""")
            db.execute("CREATE INDEX IF NOT EXISTS device_session ON measurements(device,session,seq)")
            if "elapsed" not in {r[1] for r in db.execute("PRAGMA table_info(fixes)")}:
                db.execute("ALTER TABLE fixes ADD COLUMN elapsed INTEGER")
                # Legacy endpoints were wall-clock extrema. Use the first and last phone sequence.
                db.execute("""UPDATE routes SET
                    started=(SELECT stamp FROM fixes WHERE trip=routes.trip ORDER BY seq LIMIT 1),
                    ended=(SELECT stamp FROM fixes WHERE trip=routes.trip ORDER BY seq DESC),
                    count=(SELECT count(*) FROM fixes WHERE trip=routes.trip)
                    WHERE EXISTS(SELECT 1 FROM fixes WHERE trip=routes.trip)""")
            if "seq" not in {r[1] for r in db.execute("PRAGMA table_info(positions)")}:
                # Old placements had only wall time. Preserve every row in the old playback order.
                db.execute("ALTER TABLE positions RENAME TO legacy_positions")
                db.execute("""CREATE TABLE positions(seq INTEGER PRIMARY KEY, device TEXT,
                              anchor REAL, stamp REAL, x REAL, abs_y REAL, gap REAL)""")
                db.execute("""INSERT INTO positions(device,anchor,stamp,x,abs_y,gap)
                              SELECT device,anchor,stamp,x,abs_y,gap FROM legacy_positions
                              ORDER BY device,anchor,stamp""")
                db.execute("CREATE INDEX placement_order ON positions(device,anchor,seq)")
            if "session" not in {r[1] for r in db.execute("PRAGMA table_info(positions)")}:
                db.execute("ALTER TABLE positions ADD COLUMN session TEXT")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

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

    def record(self, device, *, observed=None, session=None, sample_id=None, **fields):
        stamp = time.time() if observed is None else observed
        return self.db.execute("""
            INSERT INTO measurements(device,stamp,reading,session,sample_id) VALUES(?,?,?,?,?)
            ON CONFLICT(device,sample_id) WHERE sample_id IS NOT NULL DO NOTHING
        """, (device,stamp,json.dumps(fields,separators=(',',':')),session or self.run,sample_id)).rowcount

    def position(self, device, anchor, x, y, gap, **fields):
        stamp=time.time()
        with self.transaction():
            self.db.execute("INSERT INTO positions(device,anchor,stamp,x,abs_y,gap,session) VALUES(?,?,?,?,?,?,?)",
                            (device,anchor,stamp,x,y,gap,self.run))
            self.record(device,observed=stamp,source="BLE estimate",anchor=anchor,
                        xFeet=x,absYFeet=y,gapFeet=gap,**fields)

    def ingest(self, points, *, conflicts=None):
        if not isinstance(points,list) or len(points)>100:
            raise web.HTTPBadRequest()
        if not points:
            return 0
        ack=0
        invalid=0
        try:
            with self.transaction():
                for point in points:
                    if not isinstance(point,list) or len(point) not in (8,9):
                        raise ValueError
                    trip,seq,stamp,lat,lon,accuracy,speed,heading=point[:8]
                    elapsed=point[8] if len(point)==9 else None
                    # Without its place in the phone's queue a point cannot be held.
                    if not (type(seq) is int and ack<seq<2**63):
                        raise ValueError
                    if not (isinstance(trip,str) and re.fullmatch("[a-f0-9]{32}",trip)
                            and type(stamp) is int and 0<stamp<2**53
                            and (elapsed is None or type(elapsed) is int and 0<elapsed<2**63)
                            # Numbers SQLite can store.
                            and all(type(v) is float and math.isfinite(v) or type(v) is int and -2**63<=v<2**63
                                    for v in (lat,lon,accuracy,speed,heading))
                            and -90<=lat<=90 and -180<=lon<=180 and accuracy>0):
                        if conflicts is None:
                            raise ValueError
                        # Held on the phone, and kept here as received so it travels with the history.
                        self.db.execute("INSERT OR IGNORE INTO rejected_fixes VALUES(?,?)",
                                        (json.dumps(point),time.time()))
                        conflicts.append(seq)
                        invalid+=1
                        ack=seq
                        continue
                    values=(stamp,lat,lon,accuracy,speed,heading,elapsed)
                    added=self.db.execute("INSERT INTO fixes VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(trip,seq) DO NOTHING",
                                          (trip,seq,*values))
                    if not added.rowcount:
                        saved=self.db.execute("""SELECT stamp,lat,lon,accuracy,speed,heading,elapsed
                            FROM fixes WHERE trip=? AND seq=?""",(trip,seq)).fetchone()
                        if saved!=values:
                            if conflicts is None:
                                raise web.HTTPConflict(text="GPS conflict. Batch retained on phone.")
                            conflicts.append(seq)
                    else:
                        self.db.execute("""
                            INSERT INTO routes VALUES(?, 'pixel', ?, ?, 1)
                            ON CONFLICT(trip) DO UPDATE SET
                                started=(SELECT stamp FROM fixes WHERE trip=excluded.trip ORDER BY seq LIMIT 1),
                                ended=(SELECT stamp FROM fixes WHERE trip=excluded.trip ORDER BY seq DESC),
                                count=count+1
                        """,(trip,stamp,stamp))
                    ack=seq
        except (TypeError,ValueError,OverflowError):
            raise web.HTTPBadRequest(text="Invalid GPS batch")
        if invalid:
            logging.warning("Held %d unreadable GPS points; the other points were saved", invalid)
        return ack

    def index_tile(self,z,x,y):
        for level in range(z-1,1,-1):
            ancestor=(level,x>>(z-level),y>>(z-level))
            self.cached_children.setdefault(ancestor,set()).add((z,x,y))

    async def imagery(self, tile, saved_only=False):
        if not isinstance(tile,list) or len(tile)!=3 or any(type(v) is not int for v in tile):
            raise web.HTTPBadRequest()
        z,x,y=tile
        if not 2<=z<=19 or not 0<=x<2**z or not 0<=y<2**z:
            raise web.HTTPBadRequest()
        path=self.tiles/f"{z}-{x}-{y}.jpg"
        async with self.tile_locks[hash(path)%len(self.tile_locks)], self.downloads:
            if not path.exists():
                if saved_only:
                    raise web.HTTPNotFound()
                url=tile_url(z,x,y)
                try:
                    async with ClientSession() as client:
                        async with client.get(url,timeout=12) as response:
                            data=await response.read()
                            if response.status!=200 or not data.startswith((b"\xff\xd8",b"\x89PNG")):
                                raise web.HTTPNotFound()
                    temporary=path.with_suffix(".part")
                    temporary.write_bytes(data)
                    temporary.replace(path)
                    self.index_tile(z,x,y)
                except (ClientError,asyncio.TimeoutError,OSError):
                    raise web.HTTPBadGateway()
        return web.FileResponse(path,headers={"Cache-Control":"private, max-age=86400"})

    def query(self, payload):
        if payload.get("library"):
            return dict(routes=self.db.execute(
                "SELECT trip,device,started,ended,count,(SELECT max(seq) FROM fixes WHERE trip=routes.trip) FROM routes ORDER BY ended DESC,trip").fetchall(),
                sessions=self.db.execute("""
                    SELECT device,anchor,count(*),session FROM positions GROUP BY device,anchor,session ORDER BY max(seq) DESC
                """).fetchall(),
                backup=self.last_backup,failed=self.failed,
                devices=self.db.execute(
                    "SELECT device,samples,latest FROM device_counts ORDER BY latest DESC,device").fetchall())
        if "savedTiles" in payload:
            # Only look up cached tiles. Never expand the external request area.
            found=set()
            tiles=payload["savedTiles"]
            if not isinstance(tiles,list) or len(tiles)>256:
                raise web.HTTPBadRequest()
            for tile in tiles:
                if not isinstance(tile,list) or len(tile)!=3 or any(type(n) is not int for n in tile):
                    raise web.HTTPBadRequest()
                z,x,y=tile
                if not 2<=z<=16 or not 0<=x<2**z or not 0<=y<2**z:
                    raise web.HTTPBadRequest()
                # A growing route can also zoom out past the original cached resolution.
                # Prefer broad coverage, then fill in with the next available detail.
                children=self.cached_children.get((z,x,y))
                if children:
                    nearest=min(t[0] for t in children)
                    found.update(t for t in children if t[0]==nearest and nearest-z<=4)
                for level in range(z-1,1,-1):
                    x//=2
                    y//=2
                    if (self.tiles/f"{level}-{x}-{y}.jpg").exists():
                        found.add((level,x,y))
                        break
            return sorted(found)[:256]
        if "trip" in payload:
            return self.db.execute("""SELECT seq,stamp,lat,lon,accuracy,speed,heading,elapsed FROM fixes
                WHERE trip=? AND seq>? AND seq<=? ORDER BY seq LIMIT 5000""",
                (payload["trip"],int(payload.get("after",0)),int(payload.get("until",2**63-1)))).fetchall()
        if "geometry" in payload:
            return self.db.execute("""SELECT stamp,x,abs_y,gap,seq FROM positions
                WHERE device=? AND anchor=? AND session IS ? AND seq>? ORDER BY seq LIMIT 5000""",
                (payload["geometry"],payload["anchor"],payload.get("placementRun"),payload.get("after",0))).fetchall()
        if "historyFor" in payload:
            return self.db.execute("""
                SELECT session,min(stamp),max(stamp),count(*),max(seq)
                FROM measurements WHERE device=? GROUP BY session ORDER BY max(seq) DESC
            """,(payload["historyFor"],)).fetchall()
        if "observations" in payload:
            sql="""SELECT seq,stamp,reading,session,sample_id FROM measurements
                   WHERE device=? AND seq>? AND seq<=?"""
            args=[payload["observations"],int(payload.get("after",0)),int(payload.get("until",2**63-1))]
            if "session" in payload:
                sql+=" AND session IS ?"
                args.append(payload["session"])
            if "readingIndex" in payload:
                args.append(max(0,int(payload["readingIndex"])))
                return self.db.execute(sql+" ORDER BY seq LIMIT 1 OFFSET ?",args).fetchall()
            return self.db.execute(sql+" ORDER BY seq LIMIT 5000",args).fetchall()
