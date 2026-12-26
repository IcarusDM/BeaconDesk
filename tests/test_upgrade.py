"""Made-up old databases: a copy is saved before any of them is upgraded."""
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import atlas
import serve
from inventory import Inventory
from library import CURRENT

COPY = "history.before-upgrade.db"
RETRY = "history.before-upgrade.retry.db"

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


class FailsAtInventory(sqlite3.Connection):
    """Stops after Library's changes are committed, before Inventory's tables."""

    def executescript(self, script):
        if "inventory_settings" in script:
            raise sqlite3.OperationalError("cut off")
        return super().executescript(script)


def mark(path, value=None):
    with closing(sqlite3.connect(path)) as db:
        if value is not None:
            db.execute(f"PRAGMA user_version={value}")
        return db.execute("PRAGMA user_version").fetchone()[0]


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

    def test_a_retry_keeps_the_copy_of_the_original(self):
        for name, script in OLD.items():
            with self.subTest(name):
                root = self.folder(script)
                before = contents(root / "history.db")
                for _ in range(2):
                    with self.assertRaises(sqlite3.Error):
                        open_as_monitor(root, FailsAtInventory)
                open_as_monitor(root)
                self.assertEqual(before, contents(root / COPY))

    def cut_off(self, root):
        with self.assertRaises(sqlite3.Error):
            open_as_monitor(root, FailsAtInventory)

    def record_as_older_code(self, root, seq):
        with closing(sqlite3.connect(root / "history.db")) as db:
            db.execute("INSERT INTO measurements(seq,device,stamp,reading) VALUES(?,'made-up',6.0,'{}')", (seq,))
            db.commit()

    def test_a_retry_after_new_rows_takes_a_fresh_copy(self):
        for name, script in OLD.items():
            if name == "prototype":
                continue  # it has no measurements to add to
            with self.subTest(name):
                root = self.folder(script)
                before = contents(root / "history.db")
                self.cut_off(root)
                self.record_as_older_code(root, 2)
                newer = contents(root / "history.db")
                open_as_monitor(root)
                self.assertEqual(before, contents(root / COPY))
                self.assertTrue((root / RETRY).is_file())
                self.assertEqual(newer, contents(root / RETRY))

    def test_a_crash_loop_keeps_two_copies_and_the_latest_rows(self):
        root = self.folder(FIRST)
        before = contents(root / "history.db")
        self.cut_off(root)
        for seq in (2, 3, 4):
            self.record_as_older_code(root, seq)
            newer = contents(root / "history.db")
            self.cut_off(root)
            self.assertTrue((root / RETRY).is_file())
            self.assertEqual(newer, contents(root / RETRY))
        self.assertEqual(before, contents(root / COPY))
        self.assertEqual([COPY, RETRY], sorted(p.name for p in root.glob("history.before-upgrade*")))

    def test_no_retry_upgrade_without_a_fresh_copy(self):
        root = self.folder(FIRST)
        self.cut_off(root)
        self.record_as_older_code(root, 2)
        saved, before = (root / COPY).read_bytes(), contents(root / "history.db")
        with self.assertRaises(sqlite3.Error):
            open_as_monitor(root, FullDisk)
        self.assertEqual(before, contents(root / "history.db"))
        self.assertEqual(saved, (root / COPY).read_bytes())

    def test_a_newer_shape_after_a_cut_off_upgrade_keeps_the_first_copy(self):
        root = self.folder(FIRST)
        original = contents(root / "history.db")
        self.cut_off(root)
        mark(root / "history.db", 7)  # the mark of some other shape
        before = contents(root / "history.db")
        open_as_monitor(root)
        self.assertEqual(original, contents(root / COPY))
        self.assertEqual(before, contents(root / RETRY))

    def test_a_lost_copy_is_copied_again(self):
        root = self.folder(FIRST)
        self.cut_off(root)
        self.assertNotEqual(0, mark(root / "history.db"))
        (root / COPY).unlink()
        before = contents(root / "history.db")
        open_as_monitor(root)
        self.assertEqual(before, contents(root / COPY))

    def test_a_finished_upgrade_clears_the_mark_so_the_next_one_replaces_the_copy(self):
        root = self.folder(FIRST)
        open_as_monitor(root)
        open_as_monitor(root)
        self.assertEqual(0, mark(root / "history.db"))
        with closing(sqlite3.connect(root / "history.db")) as db:
            db.execute("DROP TABLE radio_details")  # a later shape adds something
        before = contents(root / "history.db")
        open_as_monitor(root)
        self.assertEqual(before, contents(root / COPY))
        self.assertFalse((root / RETRY).exists())

    def test_another_shapes_mark_is_not_cleared(self):
        # An older version must not forget that a newer upgrade was cut off.
        root = self.folder()
        open_as_monitor(root)
        mark(root / "history.db", 7)
        open_as_monitor(root)
        self.assertEqual(7, mark(root / "history.db"))

    def test_a_failed_copy_leaves_no_mark(self):
        root = self.folder(FIRST)
        with self.assertRaises(sqlite3.Error):
            open_as_monitor(root, FullDisk)
        self.assertEqual(0, mark(root / "history.db"))

    def keep(self, root, during, seconds_run=300):
        """Run the keeper on a fake clock with a monitor that never answers.

        during(second) runs after each wait. Returns when the monitor was killed.
        """
        clock, killed = [time.time()], []
        first = clock[0]
        stop = root / "serve.stop"

        class Monitor:
            returncode = None

            def poll(self):
                return self.returncode

            def kill(self):
                if not stop.exists():
                    killed.append(clock[0] - first)
                self.returncode = 1

            def wait(self):
                pass

        def sleep(seconds):
            clock[0] += seconds
            during(clock[0] - first, clock[0])
            if clock[0] - first >= seconds_run:
                stop.touch()

        lock = SimpleNamespace(settimeout=lambda _: None, accept=lambda: (_ for _ in ()).throw(OSError()))
        with patch.object(serve, "DATA", root), patch.object(serve, "STOP", stop), \
                patch.object(serve, "time", SimpleNamespace(time=lambda: clock[0], sleep=sleep)), \
                patch.object(serve, "start", Monitor), patch.object(serve, "say"), \
                patch.object(serve, "answers", return_value=False), \
                patch.object(serve, "port_busy", return_value=False):
            serve.keep(lock)
        return killed

    def test_the_keeper_waits_while_this_monitor_is_copying(self):
        root = self.folder()
        pending = root / "history.before-upgrade.pending"

        def during(second, now):
            if second <= 150:
                pending.touch()
                os.utime(pending, (now, now))
            else:
                pending.unlink(missing_ok=True)

        killed = self.keep(root, during)
        # A full grace period follows the copy, for the upgrade itself.
        self.assertGreaterEqual(killed[0], 150 + serve.GRACE_S)

    def test_a_stalled_copy_does_not_keep_the_monitor_forever(self):
        root = self.folder()
        pending = root / "history.before-upgrade.pending"

        def during(second, now):
            if second <= 10:  # then the copy stops advancing
                pending.touch()
                os.utime(pending, (now, now))

        killed = self.keep(root, during, 900)
        self.assertTrue(killed)
        self.assertGreaterEqual(killed[0], 120)
        self.assertLessEqual(killed[0], 600)

    def test_a_long_copy_that_still_advances_is_left_alone(self):
        root = self.folder()
        pending = root / "history.before-upgrade.pending"

        def during(second, now):
            if second % 100 == 0 or second == 5:
                pending.touch()
                os.utime(pending, (now, now))

        self.assertEqual([], self.keep(root, during, 1500))

    def test_only_an_advancing_copy_tells_the_keeper_it_is_alive(self):
        root, alive = self.folder(FIRST + "INSERT INTO trials VALUES('big',0,zeroblob(3000000));"), []
        pending, began = root / "history.before-upgrade.pending", time.time() - 7200

        class Slow(sqlite3.Connection):
            def backup(self, target, *, progress=None, **kwargs):
                def step(status, remaining, total):
                    for _ in range(2):  # the second call reports no new pages, as when SQLite is busy
                        os.utime(pending, (time.time() - 3600,) * 2)
                        progress(status, remaining, total)
                        alive.append(time.time() - pending.stat().st_mtime < 60)

                super().backup(target, progress=step if progress else None, **kwargs)

        open_as_monitor(root, Slow)
        self.assertGreater(len(alive), 2)
        self.assertEqual([True, False] * (len(alive) // 2), alive)

    def test_a_copy_left_by_an_earlier_run_does_not_hide_a_hang(self):
        root = self.folder()
        pending = root / "history.before-upgrade.pending"
        pending.touch()
        os.utime(pending, (time.time() - 3600,) * 2)
        killed = self.keep(root, lambda second, now: None)
        self.assertLess(killed[0], serve.GRACE_S + 30)

    def test_the_keeper_sees_the_copy_the_monitor_makes(self):
        root, seen, began = self.folder(FIRST), [], time.time() - 1

        class Watched(sqlite3.Connection):
            def backup(self, *args, **kwargs):
                super().backup(*args, **kwargs)
                seen.append(serve.copying(began))

        with patch.object(serve, "DATA", root):
            open_as_monitor(root, Watched)
            self.assertEqual([True], seen)
            self.assertFalse(serve.copying(began))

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
        self.assertEqual(0, mark(new / "history.db"))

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
