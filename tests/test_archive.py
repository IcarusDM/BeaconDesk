"""Synthetic readings only. The check runner supplies the offline HTTP boundary."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from library import Library


class Archive(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        self.lib = Library(self.db, self.root)

    def point(self, seq, stamp, trip="a"*32):
        return [trip,seq,stamp,1.25,-2.5,4.75,-1,-1]

    def test_retry_late_page_clock_rollback_and_sessions(self):
        early = self.point(1,3000)
        late = self.point(3,1000)+[3000]
        self.lib.ingest([late])
        self.lib = Library(self.db,self.root)
        self.assertEqual(3,self.lib.ingest([early,late]))
        self.lib.ingest([self.point(4,9000,"b"*32)])
        self.assertEqual([tuple(early[1:]+[None]),tuple(late[1:])],
                         self.lib.query({"trip":early[0]}))
        self.assertEqual((3000,1000,2,3),self.lib.query({"library":True})["routes"][-1][2:])
        self.assertEqual([],self.lib.query({"trip":early[0],"after":1,"until":2}))

    def test_conflict_and_malformed_batch_do_not_destroy_original(self):
        one=self.point(1,1000)
        self.lib.ingest([one])
        changed=self.point(1,4000)
        with self.assertRaises(web.HTTPConflict):
            self.lib.ingest([changed])
        two=self.point(2,2000)
        with self.assertRaises(web.HTTPBadRequest):
            self.lib.ingest([two,one])
        self.assertEqual(1,len(self.lib.query({"trip":one[0]})))
        held=[]
        self.assertEqual(2,self.lib.ingest([changed,two],conflicts=held))
        self.assertEqual([1],held)
        self.assertEqual([1000,2000],[r[1] for r in self.lib.query({"trip":one[0]})])

    def test_an_invalid_point_is_held_and_the_rest_sync(self):
        bad=[self.point(2,0), self.point(3,1000)[:3]+[91,0,4,-1,-1], self.point(4,1000,"short"),
             self.point(5,1000)[:5]+[float("nan"),-1,-1], self.point(6,1000)[:5]+[10**30,-1,-1],
             self.point(7,1000)+[-5]]
        batch=[self.point(1,1000),*bad,self.point(8,2000)]
        for _ in range(2):
            held=[]
            self.assertEqual(8,self.lib.ingest(batch,conflicts=held))
            self.assertEqual([2,3,4,5,6,7],held)
        self.assertEqual([1,8],[r[0] for r in self.lib.query({"trip":"a"*32})])
        self.assertEqual(2,self.lib.query({"library":True})["routes"][0][4])
        # The PC keeps what it could not use, so it travels with the history.
        kept=self.db.execute("SELECT point FROM rejected_fixes").fetchall()
        self.assertEqual(sorted(json.dumps(p) for p in bad),sorted(r[0] for r in kept))

    def test_a_batch_that_cannot_be_held_is_still_refused(self):
        with self.assertRaises(web.HTTPBadRequest):
            self.lib.ingest([self.point(1,0)])
        for unusable in ("point", [1,2], self.point("2",1000), self.point(0,1000)):
            with self.assertRaises(web.HTTPBadRequest):
                self.lib.ingest([self.point(1,0),unusable],conflicts=[])
        self.assertEqual(0,self.db.execute("SELECT count(*) FROM rejected_fixes").fetchone()[0])

    def test_device_snapshot_and_repeated_samples(self):
        self.lib.record("a",observed=5,sample_id="s1",source="PC Wi-Fi",signal=-70)
        first=self.lib.run
        self.lib=Library(self.db,self.root)
        self.lib.record("a",observed=5,sample_id="s1",source="PC Wi-Fi",signal=-70)
        self.lib.record("b",observed=5,sample_id="s1",source="PC Wi-Fi",signal=-70)
        self.lib.record("a",observed=4,sample_id="s2",source="PC Wi-Fi",signal=-70)
        history=self.lib.query({"historyFor":"a"})
        self.assertEqual([1,1],[r[3] for r in history])
        self.assertEqual([5,4],[r[1] for r in self.lib.query({"observations":"a"})])
        self.assertEqual(1,len(self.lib.query({"observations":"a","session":first})))
        self.assertEqual(1,len(self.lib.query({"observations":"a","until":history[-1][4]})))

    def test_equal_placement_times_retain_order(self):
        with patch("library.time.time",return_value=12):
            self.lib.position("a",10,1,2,5)
            self.lib.position("a",10,3,2,5)
        query={"geometry":"a","anchor":10,"placementRun":self.lib.run}
        rows=self.lib.query(query)
        self.assertEqual([1,3],[r[1] for r in rows])
        self.assertEqual(rows[1:],self.lib.query(dict(query,after=rows[0][4])))

    def test_old_archive_upgrades_twice(self):
        db=sqlite3.connect(":memory:",isolation_level=None)
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE measurements(seq INTEGER PRIMARY KEY,device TEXT,stamp REAL,reading TEXT);
            INSERT INTO measurements VALUES(7,'d',2.5,'{}');
            CREATE TABLE positions(device TEXT,anchor REAL,stamp REAL,x REAL,abs_y REAL,gap REAL,
                                   PRIMARY KEY(device,anchor,stamp)) WITHOUT ROWID;
            INSERT INTO positions VALUES('d',10,11,4,3,5);
            CREATE TABLE fixes(trip TEXT,seq INTEGER,stamp INTEGER,lat REAL,lon REAL,
                               accuracy REAL,speed REAL,heading REAL,PRIMARY KEY(trip,seq)) WITHOUT ROWID;
            INSERT INTO fixes VALUES('old',4,99,1,2,3,-1,-1);
            INSERT INTO fixes VALUES('old',5,77,1,2,3,-1,-1);
            CREATE TABLE routes(trip TEXT PRIMARY KEY,device TEXT,started INTEGER,ended INTEGER,count INTEGER);
            INSERT INTO routes VALUES('old','pixel',77,99,2);
        """)
        for _ in range(2):
            archive=Library(db,self.root)
            self.assertEqual((99,77,2,5),archive.query({"library":True})["routes"][0][2:])
            self.assertEqual([(7,2.5,"{}",None,None)],archive.query({"observations":"d","session":None}))
            self.assertEqual([(11,4,3,5,1)],archive.query({"geometry":"d","anchor":10}))


# The schema `git show 26cb0fb:library.py` creates, verbatim.
LEGACY_SCHEMA = """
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
"""

T1, T2, T3, EMPTY, NEW = ("1"*32, "2"*32, "3"*32, "4"*32, "5"*32)
READING = '{"signal":-70}'
MEASUREMENTS = [(3,"dev-a",10.0,READING), (4,"dev-b",11.0,READING), (8,"dev-a",9.0,READING),
                (9,"dev-a",9.0,READING), (12,"dev-c",12.5,'{"signal":-55}')]
POSITIONS = [("dev-a",100.0,21.0,1.0,2.0,5.0), ("dev-a",100.0,20.0,3.0,4.0,5.0),
             ("dev-a",200.0,30.0,5.0,6.0,7.0), ("dev-b",100.0,20.0,7.0,8.0,9.0)]
# One phone sequence spans all trips. Trip 1 has a clock rollback.
FIXES = [(T1,1,5000,1.25,-2.5,4.75,-1.0,-1.0), (T2,2,7000,2.25,-3.5,5.75,1.0,90.0),
         (T1,3,4000,1.5,-2.75,4.0,2.0,180.0), (T3,4,8000,3.25,-4.5,6.75,-1.0,-1.0),
         (T2,5,6500,2.5,-3.75,5.0,0.0,0.0), (T1,6,4500,1.75,-3.0,3.5,3.0,270.0)]
# Legacy endpoints were the earliest and latest wall-clock times.
ROUTES = [(T1,"pixel",4000,5000,3), (T2,"pixel",6500,7000,2),
          (T3,"pixel",8000,8000,1), (EMPTY,"pixel",100,200,0)]
TRIALS = [("dev-a",40.5,'[{"gap":10}]'), ("dev-b",41.5,'[{"gap":12}]')]

# Every table after upgrade, each ordered by its columns from left to right.
UPGRADED = {
    "measurements": [row+(None,None) for row in MEASUREMENTS],
    "device_counts": [("dev-a",3,10.0), ("dev-b",1,11.0), ("dev-c",1,12.5)],
    "positions": [(1,"dev-a",100.0,20.0,3.0,4.0,5.0,None), (2,"dev-a",100.0,21.0,1.0,2.0,5.0,None),
                  (3,"dev-a",200.0,30.0,5.0,6.0,7.0,None), (4,"dev-b",100.0,20.0,7.0,8.0,9.0,None)],
    "legacy_positions": sorted(POSITIONS),
    "fixes": sorted(row+(None,) for row in FIXES),
    # Upgraded endpoints follow phone sequence, not wall-clock extrema.
    "routes": [(T1,"pixel",5000,4500,3), (T2,"pixel",7000,6500,2),
               (T3,"pixel",8000,8000,1), (EMPTY,"pixel",100,200,0)],
    "trials": TRIALS,
    "rejected_fixes": [],
}


class LegacyHistory(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)

    def connect(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        return db

    def legacy(self):
        db = self.connect()
        db.executescript(LEGACY_SCHEMA)
        for table, rows in (("measurements",MEASUREMENTS), ("positions",POSITIONS),
                            ("fixes",FIXES), ("routes",ROUTES), ("trials",TRIALS)):
            marks = ",".join("?"*len(rows[0]))
            db.executemany(f"INSERT INTO {table} VALUES({marks})", rows)
        return db

    def reopen(self, db):
        """Carry the stored pages to a new connection and a new Library."""
        copy = self.connect()
        db.backup(copy)
        db.close()
        return copy, Library(copy,self.root)

    def openings(self):
        """The first upgrade of a legacy history, then two reopens."""
        db = self.legacy()
        lib = Library(db,self.root)
        for opening in ("upgrade", "first reopen", "second reopen"):
            if opening != "upgrade":
                db, lib = self.reopen(db)
            yield opening, db, lib

    def tables(self, db):
        found = {}
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            columns = len(db.execute(f"PRAGMA table_info({name})").fetchall())
            order = ",".join(str(n+1) for n in range(columns))
            found[name] = db.execute(f"SELECT * FROM {name} ORDER BY {order}").fetchall()
        return found

    def test_legacy_history_keeps_every_row_through_upgrade_and_two_reopens(self):
        for opening, db, lib in self.openings():
            self.assertEqual(UPGRADED,self.tables(db),opening)
            library = lib.query({"library":True})
            self.assertEqual([(T3,"pixel",8000,8000,1,4), (T2,"pixel",7000,6500,2,5),
                              (T1,"pixel",5000,4500,3,6), (EMPTY,"pixel",100,200,0,None)],
                             library["routes"])
            self.assertEqual([("dev-b",100.0,1,None), ("dev-a",200.0,1,None), ("dev-a",100.0,2,None)],
                             library["sessions"])
            self.assertEqual([("dev-c",1,12.5), ("dev-b",1,11.0), ("dev-a",3,10.0)],
                             library["devices"])
            for trip in (T1,T2,T3,EMPTY):
                self.assertEqual([row[1:]+(None,) for row in FIXES if row[0]==trip],
                                 lib.query({"trip":trip}))
            self.assertEqual([FIXES[2][1:]+(None,)], lib.query({"trip":T1,"after":1,"until":3}))
            for device in ("dev-a","dev-b","dev-c"):
                rows = [(seq,stamp,reading,None,None)
                        for seq,owner,stamp,reading in MEASUREMENTS if owner==device]
                self.assertEqual(rows,lib.query({"observations":device}))
                self.assertEqual(rows,lib.query({"observations":device,"session":None}))
                self.assertEqual([(None,min(r[1] for r in rows),max(r[1] for r in rows),
                                   len(rows),rows[-1][0])], lib.query({"historyFor":device}))
            self.assertEqual([(8,9.0,READING,None,None)],
                             lib.query({"observations":"dev-a","readingIndex":1}))
            self.assertEqual([(8,9.0,READING,None,None)],
                             lib.query({"observations":"dev-a","after":3,"until":8}))
            self.assertEqual([(20.0,3.0,4.0,5.0,1), (21.0,1.0,2.0,5.0,2)],
                             lib.query({"geometry":"dev-a","anchor":100.0}))
            self.assertEqual([(30.0,5.0,6.0,7.0,3)],
                             lib.query({"geometry":"dev-a","anchor":200.0}))
            self.assertEqual([(20.0,7.0,8.0,9.0,4)],
                             lib.query({"geometry":"dev-b","anchor":100.0}))

    def test_rows_added_after_upgrade_survive_two_reopens_beside_legacy_rows(self):
        db = self.legacy()
        lib = Library(db,self.root)
        self.assertEqual(1,lib.record("dev-a",observed=50,sample_id="s1",source="PC Wi-Fi",signal=-60))
        with patch("library.time.time",return_value=60):
            lib.position("dev-a",100.0,9,9,5)
        self.assertEqual(7,lib.ingest([[NEW,7,9000,1,2,3,-1,-1,111]]))
        estimate = '{"source":"BLE estimate","anchor":100.0,"xFeet":9,"absYFeet":9,"gapFeet":5}'
        written = dict(UPGRADED,
            measurements=UPGRADED["measurements"]+[
                (13,"dev-a",50.0,'{"source":"PC Wi-Fi","signal":-60}',lib.run,"s1"),
                (14,"dev-a",60.0,estimate,lib.run,None)],
            device_counts=[("dev-a",5,60.0), ("dev-b",1,11.0), ("dev-c",1,12.5)],
            positions=UPGRADED["positions"]+[(5,"dev-a",100.0,60.0,9.0,9.0,5.0,lib.run)],
            fixes=UPGRADED["fixes"]+[(NEW,7,9000,1.0,2.0,3.0,-1.0,-1.0,111)],
            routes=UPGRADED["routes"]+[(NEW,"pixel",9000,9000,1)])
        self.assertEqual(written,self.tables(db))
        for _ in range(2):
            db, lib = self.reopen(db)
            self.assertEqual(written,self.tables(db))
            self.assertEqual(("dev-a",5,60.0),lib.query({"library":True})["devices"][0])

    def test_conflicting_retries_never_replace_upgraded_legacy_fixes(self):
        for opening, db, lib in self.openings():
            self.assertEqual(6,lib.ingest([list(row) for row in FIXES]))
            self.assertEqual(UPGRADED,self.tables(db),opening)
            saved = list(FIXES[0])
            changes = {name: saved[:n]+[saved[n]+1]+saved[n+1:] for n, name in
                       enumerate(("stamp","lat","lon","accuracy","speed","heading"),start=2)}
            changes["elapsed"] = saved+[1]
            for name, changed in changes.items():
                with self.subTest(opening=opening,changed=name):
                    with self.assertRaises(web.HTTPConflict):
                        lib.ingest([changed])
                    held = []
                    self.assertEqual(1,lib.ingest([changed],conflicts=held))
                    self.assertEqual([1],held)
                    self.assertEqual(UPGRADED,self.tables(db))

    def test_conflicting_retry_after_reopen_keeps_elapsed_fix(self):
        db = self.connect()
        original = [NEW,1,9000,1,2,3,-1,-1,111]
        Library(db,self.root).ingest([original])
        for _ in range(2):
            db, lib = self.reopen(db)
            before = self.tables(db)
            self.assertEqual(1,lib.ingest([original]))
            for changed in (original[:8], original[:8]+[112], original[:3]+[9]+original[4:]):
                with self.assertRaises(web.HTTPConflict):
                    lib.ingest([changed])
                held = []
                lib.ingest([changed],conflicts=held)
                self.assertEqual([1],held)
            self.assertEqual(before,self.tables(db))

    def mixed_batch(self):
        """A conflicting retry between new fixes for two unrelated trips."""
        stored = [T1,8,5500,1.0,2.0,3.0,-1,-1]
        return stored, [[T2,7,7500,1.0,2.0,3.0,-1,-1],
                        stored[:2]+[5600]+stored[3:],
                        [NEW,9,9500,1.0,2.0,3.0,-1,-1]]

    def test_held_conflict_lets_unrelated_trips_continue_across_reopen(self):
        db = self.legacy()
        lib = Library(db,self.root)
        stored, batch = self.mixed_batch()
        lib.ingest([stored])
        held = []
        self.assertEqual(9,lib.ingest(batch,conflicts=held))
        self.assertEqual([8],held)
        for _ in range(2):
            db, lib = self.reopen(db)
            self.assertEqual((8,5500,1.0,2.0,3.0,-1.0,-1.0,None),lib.query({"trip":T1})[-1])
            self.assertEqual((T2,"pixel",7000,7500,3,7),
                             [r for r in lib.query({"library":True})["routes"] if r[0]==T2][0])
            self.assertEqual([9],[r[0] for r in lib.query({"trip":NEW})])
        self.assertEqual(10,lib.ingest([[NEW,10,9600,1.0,2.0,3.0,-1,-1]]))
        self.assertEqual([9,10],[r[0] for r in lib.query({"trip":NEW})])

    def test_unheld_conflict_rejects_whole_batch_including_unrelated_trips(self):
        # A sender that does not ask to hold conflicts stays blocked on the same batch.
        db = self.legacy()
        lib = Library(db,self.root)
        stored, batch = self.mixed_batch()
        lib.ingest([stored])
        before = self.tables(db)
        for _ in range(2):
            with self.assertRaises(web.HTTPConflict):
                lib.ingest(batch)
            self.assertEqual(before,self.tables(db))
            db, lib = self.reopen(db)
        # Unrelated fixes move only when sent without the conflicting one.
        self.assertEqual(9,lib.ingest([batch[0],batch[2]]))
        self.assertEqual([2,5,7],[r[0] for r in lib.query({"trip":T2})])
        self.assertEqual([9],[r[0] for r in lib.query({"trip":NEW})])
