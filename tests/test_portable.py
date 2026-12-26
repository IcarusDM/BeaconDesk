"""Synthetic data copy and restore tests, in the check's scratch folder only."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import portable
import serve

SECRET = b"SYNTHETIC-KEY-MATERIAL"
ITEMS = {"history.db", "history.before-upgrade.db", "history.before-upgrade.retry.db",
         "backups/history-0.db", "imagery/10-1-2.jpg", "manuf"}
opened = []
watching = [False]


def watch(event, args):
    if watching[0] and event == "open":
        opened.append(str(args[0]))


sys.addaudithook(watch)


def make_db(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE t(v)")
        db.execute("INSERT INTO t VALUES(?)", (value,))
        db.commit()


def values(path):
    with closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)) as db:
        return [row[0] for row in db.execute("SELECT v FROM t ORDER BY rowid")]


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class Portable(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.data = self.root / "old-pc" / "BeaconDesk"
        self.data.mkdir(parents=True)
        # A live writer in WAL mode: the second row exists only in the -wal file.
        self.writer = sqlite3.connect(self.data / "history.db", isolation_level=None)
        self.addCleanup(self.writer.close)
        self.writer.execute("PRAGMA journal_mode=WAL")
        self.writer.execute("PRAGMA wal_autocheckpoint=0")
        self.writer.execute("CREATE TABLE t(v)")
        self.writer.execute("INSERT INTO t VALUES('first')")
        self.writer.execute("INSERT INTO t VALUES('latest')")
        make_db(self.data / "history.before-upgrade.db", "before")
        make_db(self.data / "history.before-upgrade.retry.db", "retry")
        make_db(self.data / "backups" / "history-0.db", "snapshot")
        (self.data / "imagery").mkdir()
        (self.data / "imagery" / "10-1-2.jpg").write_bytes(b"\xff\xd8synthetic")
        (self.data / "imagery" / "10-1-3.part").write_bytes(b"partial")
        (self.data / "manuf").write_bytes(b"00:00:01 Synthetic")
        for name in ("pixel.key", "receiver-debug.jks", "notes.txt"):
            (self.data / name).write_bytes(SECRET)
        self.new = self.root / "new-pc" / "BeaconDesk"
        idle = patch.object(portable, "running", lambda: False)
        idle.start()
        self.addCleanup(idle.stop)

    def export(self, name="copy.zip"):
        return portable.export(self.root / name, data=self.data)

    def test_scratch_databases_only(self):
        with self.assertRaises(RuntimeError):
            sqlite3.connect((Path.cwd().parent / "outside.db").as_uri() + "?mode=ro", uri=True)

    def test_copy_is_complete_consistent_and_never_opens_keys(self):
        opened.clear()
        watching[0] = True
        try:
            folder = self.export("copy")
            archive = self.export()
        finally:
            watching[0] = False
        self.assertFalse([p for p in opened if p.endswith((".key", ".jks", "notes.txt"))])
        found = files(folder)
        self.assertEqual(ITEMS | {"manifest.json"}, set(found))
        self.assertFalse([name for name, body in found.items() if SECRET in body])
        self.assertEqual(["first", "latest"], values(folder / "history.db"))
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(ITEMS | {"manifest.json"}, set(z.namelist()))
        self.assertEqual([], list(self.root.glob("*.part")))

    def test_restore_on_a_new_pc_from_folder_and_zip(self):
        for name in ("copy", "copy.zip"):
            target = self.root / ("pc-" + name) / "BeaconDesk"
            self.assertIsNone(portable.restore(self.export(name), data=target))
            self.assertEqual(ITEMS, set(files(target)))
            self.assertEqual(["first", "latest"], values(target / "history.db"))
            self.assertEqual(["snapshot"], values(target / "backups" / "history-0.db"))

    def test_an_existing_folder_gets_a_new_entry_and_nothing_is_overwritten(self):
        chosen = self.root / "usb"
        chosen.mkdir()
        (chosen / "holiday.txt").write_bytes(b"mine")
        made = portable.export(chosen, data=self.data)
        self.assertEqual(chosen, made.parent)
        self.assertEqual(b"mine", (chosen / "holiday.txt").read_bytes())
        archive = self.export()
        before = archive.read_bytes()
        with self.assertRaises(portable.Refused):
            self.export()
        self.assertEqual(before, archive.read_bytes())
        with self.assertRaises(portable.Refused):
            portable.export(self.data / "imagery" / "inside.zip", data=self.data)

    def test_default_copy_goes_to_the_ignored_backups_folder(self):
        out = io.StringIO()
        with patch.object(portable, "ROOT", self.root), patch.object(serve, "DATA", self.data), redirect_stdout(out):
            self.assertEqual(0, portable.main(["export"]))
        made = list((self.root / "backups").iterdir())
        self.assertEqual([".zip"], [p.suffix for p in made])
        self.assertIn("private", out.getvalue())

    def test_names_crafted_to_leave_the_scratch_folder_are_blocked(self):
        # The folder does not exist, so nothing can be created if the guard fails.
        outside = Path.cwd().resolve().parent / "no-such-folder" / "x.db"
        back = "/.." * 40
        inside = (Path.cwd().resolve() / "x").as_uri()
        for name, uri in ((outside.as_uri() + "%00" + back + "/" + (Path.cwd().resolve() / "x").as_posix()[3:], True),
                          ("file:/" + inside.split("///", 1)[1] + "?" + back + "/" + outside.as_posix()[3:], False)):
            with self.assertRaises(RuntimeError):
                sqlite3.connect(name, uri=uri)

    def test_snapshot_ages_survive_the_move(self):
        os.utime(self.data / "backups" / "history-0.db", (1_000_000_000, 1_000_000_000))
        portable.restore(self.export(), data=self.new)
        self.assertEqual(1_000_000_000, (self.new / "backups" / "history-0.db").stat().st_mtime)

    def test_a_damaged_database_is_named(self):
        (self.data / "backups" / "history-1.db").write_bytes(b"not a database" * 100)
        with self.assertRaisesRegex(portable.Refused, "history-1.db"):
            self.export()
        self.assertEqual([], list(self.root.glob("copy.zip*")))

    def existing(self):
        make_db(self.new / "history.db", "new pc")
        (self.new / "history.db-wal").write_bytes(b"stale")
        (self.new / "pixel.key").write_bytes(b"new pc key")
        return files(self.new)

    def test_restore_refuses_to_replace_history_unasked(self):
        archive, before = self.export(), self.existing()
        with self.assertRaises(portable.Refused):
            portable.restore(archive, data=self.new)
        self.assertEqual(before, files(self.new))
        self.assertEqual([self.new], list(self.new.parent.iterdir()))

    def test_set_aside_keeps_the_old_history_and_the_key(self):
        archive, before = self.export(), self.existing()
        aside = portable.restore(archive, data=self.new, set_aside=True)
        self.assertEqual({k: v for k, v in before.items() if k != "pixel.key"}, files(aside))
        self.assertEqual(b"new pc key", (self.new / "pixel.key").read_bytes())
        self.assertEqual(["first", "latest"], values(self.new / "history.db"))
        # A stale write-ahead log must never sit beside the restored database.
        self.assertFalse((self.new / "history.db-wal").exists())

    def test_a_failed_restore_puts_the_old_history_back(self):
        archive, before = self.export(), self.existing()
        real, moves = portable.move, []

        def failing(source, target):
            moves.append(source)
            if len(moves) == 4:
                raise OSError("synthetic")
            real(source, target)

        with patch.object(portable, "move", failing), self.assertRaises(OSError):
            portable.restore(archive, data=self.new, set_aside=True)
        self.assertEqual(before, files(self.new))

    def test_the_write_ahead_log_leaves_before_its_database(self):
        # A log left without its database is deleted by the next monitor start.
        archive, moved = self.export(), []
        self.existing()
        real = portable.move

        def record(source, target):
            moved.append(source.name)
            real(source, target)

        with patch.object(portable, "move", record):
            portable.restore(archive, data=self.new, set_aside=True)
        self.assertEqual(["history.db-wal", "history.db"], moved[:2])

    def test_a_failed_rollback_says_where_the_old_history_is(self):
        archive = self.export()
        self.existing()
        real, moves = portable.move, []

        def failing(source, target):
            moves.append(source)
            if len(moves) >= 3:
                raise OSError("synthetic")
            real(source, target)

        with patch.object(portable, "move", failing), self.assertRaisesRegex(portable.Refused, "replaced-"):
            portable.restore(archive, data=self.new, set_aside=True)
        self.assertEqual(1, len(list(self.new.glob("replaced-*/history.db"))))

    def test_refused_while_the_monitor_or_keeper_runs(self):
        archive = self.export()
        with patch.object(portable, "running", lambda: True), self.assertRaises(portable.Refused):
            portable.restore(archive, data=self.new)
        self.assertFalse(self.new.exists())

    def test_running_means_any_of_the_three_ports(self):
        patch.stopall()
        for port in (18869, 18870, 18899):
            with patch.object(serve, "port_busy", lambda p: p == port):
                self.assertTrue(portable.running(), port)
        with patch.object(serve, "port_busy", lambda p: False):
            self.assertFalse(portable.running())

    def test_damaged_or_unexpected_copies_change_nothing(self):
        folder, before = self.export("copy"), self.existing()
        image = folder / "imagery" / "10-1-2.jpg"
        good, listing = image.read_bytes(), (folder / "manifest.json").read_text()

        def refused():
            with self.assertRaises(portable.Refused):
                portable.restore(folder, data=self.new, set_aside=True)
            self.assertEqual(before, files(self.new))
            self.assertEqual([self.new], list(self.new.parent.iterdir()))

        image.write_bytes(good + b"!")
        refused()
        image.unlink()
        refused()
        image.write_bytes(good)
        (folder / "manifest.json").write_text(json.dumps(dict(json.loads(listing), files=["history.db"])))
        refused()
        for name in ("../escape", "pixel.key", "imagery/../pixel.key"):
            manifest = json.loads(listing)
            manifest["files"][name] = manifest["files"]["manuf"]
            (folder / "manifest.json").write_text(json.dumps(manifest))
            refused()
        manifest = json.loads(listing)
        del manifest["files"]["history.db"]
        (folder / "manifest.json").write_text(json.dumps(manifest))
        refused()
        (folder / "manifest.json").unlink()
        refused()
        self.assertFalse((self.root / "new-pc" / "escape").exists())
