"""Made-up old databases: a copy is saved before any of them is upgraded."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import atlas
import serve
from inventory import Inventory
from library import CURRENT

COPY = "history.before-upgrade.db"

# The first prototype: none of today's tables.
PROTOTYPE = """
    CREATE TABLE events(t INTEGER,id TEXT,event TEXT,rssi INTEGER);
    CREATE TABLE config(data TEXT);
    INSERT INTO events VALUES(1,'made-up','seen',-50);
"""
# The first archive: no sessions, no phone clock, placements keyed by wall time.
FIRST = """
    CREATE TABLE measurements(seq INTEGER PRIMARY KEY, device TEXT, stamp REAL, reading TEXT);
    CREATE TABLE device_counts(device TEXT PRIMARY KEY, samples INTEGER, latest REAL);
    CREATE TABLE positions(device TEXT, anchor REAL, stamp REAL, x REAL, abs_y REAL, gap REAL,
                           PRIMARY KEY(device,anchor,stamp)) WITHOUT ROWID;
    CREATE TABLE routes(trip TEXT PRIMARY KEY, device TEXT, started INTEGER, ended INTEGER, count INTEGER);
    CREATE TABLE fixes(trip TEXT, seq INTEGER, stamp INTEGER, lat REAL, lon REAL,
                       accuracy REAL, speed REAL, heading REAL, PRIMARY KEY(trip,seq)) WITHOUT ROWID;
    CREATE TABLE trials(device TEXT PRIMARY KEY, stamp REAL, results TEXT);
    INSERT INTO measurements VALUES(1,'made-up',5.0,'{}');
    INSERT INTO positions VALUES('made-up',0,5.0,1,2,3);
    INSERT INTO routes VALUES('t','pixel',99,1,7);
    INSERT INTO fixes VALUES('t',1,10,0,0,5,0,0);
"""
# Recording order kept: sessions, phone clock and numbered placements.
ORDERED = FIRST + """
    ALTER TABLE measurements ADD COLUMN session TEXT;
    ALTER TABLE measurements ADD COLUMN sample_id TEXT;
    ALTER TABLE fixes ADD COLUMN elapsed INTEGER;
    DROP TABLE positions;
    CREATE TABLE positions(seq INTEGER PRIMARY KEY, device TEXT, anchor REAL, stamp REAL,
                           x REAL, abs_y REAL, gap REAL, session TEXT);
    INSERT INTO positions VALUES(1,'made-up',0,5.0,1,2,3,'run');
"""
HELD = ORDERED + "CREATE TABLE rejected_fixes(point TEXT PRIMARY KEY, received REAL);"
INVENTORY = HELD + """
    CREATE TABLE inventory_settings(salt BLOB NOT NULL);
    CREATE TABLE endpoints(id TEXT PRIMARY KEY, cluster TEXT NOT NULL, protocol TEXT NOT NULL,
                           first REAL, last REAL, name TEXT, kind TEXT, reason TEXT, evidence TEXT);
    CREATE TABLE labels(cluster TEXT PRIMARY KEY, label TEXT);
    CREATE TABLE receivers(id TEXT, source TEXT, last REAL, signal INTEGER, mhz INTEGER,
                           samples INTEGER, PRIMARY KEY(id,source));
    INSERT INTO inventory_settings VALUES(x'00');
    INSERT INTO labels VALUES('made-up','Desk speaker');
"""
OLD = {
    "prototype": PROTOTYPE,
    "first archive": FIRST,
    "no phone clock": ORDERED + "ALTER TABLE fixes DROP COLUMN elapsed;",
    "no placement run": ORDERED + "ALTER TABLE positions DROP COLUMN session;",
    "no held points": ORDERED,
    "no inventory": HELD,
    "no radio details": INVENTORY,
}


def open_as_monitor(root, factory=sqlite3.Connection):
    """The statements monitor.create_app runs on the history database."""
    with closing(sqlite3.connect(root / "history.db", isolation_level=None, factory=factory)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        Inventory(db, root)
        atlas.prepare(db)


def contents(path):
    with closing(sqlite3.connect(path)) as db:
        return list(db.iterdump())


class FullDisk(sqlite3.Connection):
    def backup(self, *args, **kwargs):
        raise sqlite3.OperationalError("database or disk is full")


class UpgradeTests(unittest.TestCase):
    def folder(self, script=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        if script:
            with closing(sqlite3.connect(root / "history.db")) as db:
                db.executescript(script)
        return root

    def test_each_old_shape_is_copied_before_it_changes(self):
        for name, script in OLD.items():
            with self.subTest(name):
                root = self.folder(script)
                before = contents(root / "history.db")
                open_as_monitor(root)
                self.assertNotEqual(before, contents(root / "history.db"))
                self.assertTrue((root / COPY).is_file())
                self.assertEqual(before, contents(root / COPY))
                with closing(sqlite3.connect(root / COPY)) as db:
                    self.assertEqual("delete", db.execute("PRAGMA journal_mode").fetchone()[0])
                self.assertEqual([], list(root.glob("*.pending*")))
                saved = (root / COPY).read_bytes()
                open_as_monitor(root)
                self.assertEqual(saved, (root / COPY).read_bytes())

    def test_no_upgrade_without_a_copy(self):
        for blocked in ("backup", COPY, "history.before-upgrade.pending"):
            for name, script in OLD.items():
                with self.subTest(blocked=blocked, shape=name):
                    root = self.folder(script)
                    before = contents(root / "history.db")
                    factory = FullDisk
                    if blocked != "backup":
                        (root / blocked / "in-the-way").mkdir(parents=True)
                        factory = sqlite3.Connection
                    with self.assertRaises((OSError, sqlite3.Error)):
                        open_as_monitor(root, factory)
                    self.assertEqual(before, contents(root / "history.db"))
                    if blocked == "backup":
                        self.assertFalse((root / COPY).exists())
                        self.assertEqual([], list(root.glob("*.pending*")))

    def test_a_failed_copy_keeps_the_earlier_one(self):
        root = self.folder(FIRST)
        (root / COPY).write_bytes(b"earlier copy")
        with self.assertRaises(sqlite3.Error):
            open_as_monitor(root, FullDisk)
        self.assertEqual(b"earlier copy", (root / COPY).read_bytes())

    def test_a_cut_off_copy_does_not_block_the_next_start(self):
        root = self.folder(FIRST)
        (root / "history.before-upgrade.pending").write_bytes(b"cut off" * 100)
        before = contents(root / "history.db")
        open_as_monitor(root)
        self.assertEqual(before, contents(root / COPY))

    def test_new_empty_and_current_databases_are_not_copied(self):
        new, empty = self.folder(), self.folder()
        (empty / "history.db").touch()
        for root in (new, empty):
            open_as_monitor(root)
            open_as_monitor(root)
            self.assertFalse((root / COPY).exists())
        # Tables an older version left behind do not make a database old.
        with closing(sqlite3.connect(new / "history.db")) as db:
            db.executescript(PROTOTYPE)
        (new / COPY).write_bytes(b"earlier copy")
        open_as_monitor(new)
        self.assertEqual(b"earlier copy", (new / COPY).read_bytes())

    def test_the_current_shape_matches_what_the_code_creates(self):
        root = self.folder()
        open_as_monitor(root)
        with closing(sqlite3.connect(root / "history.db")) as db:
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            made = {t: {r[1] for r in db.execute(f"PRAGMA table_info({t})")}
                    for t in tables if t != "legacy_positions"}
        self.assertEqual({t: set(columns.split()) for t, columns in CURRENT.items()}, made)

    def test_the_keeper_leaves_the_copy_to_the_monitor_it_starts(self):
        root = self.folder(FIRST)
        before = contents(root / "history.db")
        with patch.object(serve, "DATA", root), patch.object(serve, "LOGS", root), \
                patch.object(serve.subprocess, "Popen") as popen, patch.object(serve, "say"):
            serve.start()
        self.assertEqual(str(serve.ROOT / "monitor.py"), popen.call_args.args[0][2])
        self.assertFalse((root / COPY).exists())
        self.assertEqual(before, contents(root / "history.db"))


if __name__ == "__main__":
    unittest.main()
