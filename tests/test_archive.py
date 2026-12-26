"""Synthetic readings only. The check runner supplies the offline HTTP boundary."""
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
