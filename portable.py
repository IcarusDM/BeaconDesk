"""Copy all BeaconDesk data to a folder or zip, and restore it on a PC.

    python portable.py export [WHERE]            a new folder or .zip (default: backups/)
    python portable.py restore COPY [--set-aside]

The copy is private: it holds locations, device names and the alert topic.
Keys (pixel.key, *.jks) are never opened or copied: only the data files named
in ITEM are. Export works while the monitor runs. Restore does not, and never
writes over history: it refuses, or with --set-aside keeps the old files in a
replaced-<time> folder inside the data folder.
"""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import zipfile

import serve

ROOT = serve.ROOT
MANIFEST = "manifest.json"
TOP = ("history.db", "history.before-upgrade.db", "history.before-upgrade.retry.db", "backups", "imagery", "manuf")
# Left beside an old database, these would be applied to the restored one.
SIDE = ("history.db-wal", "history.db-shm", "history.db-journal")
ITEM = re.compile(r"history\.db|history\.before-upgrade(\.retry)?\.db|backups/history-[01]\.db"
                  r"|imagery/[0-9]{1,2}-[0-9]{1,6}-[0-9]{1,6}\.jpg|manuf")
NOTE = "BeaconDesk data copy. Private: locations, device names and the alert topic. No keys."


class Refused(Exception):
    pass


def running():
    """True while the dashboard, the phone receiver or the keeper is listening."""
    return any(serve.port_busy(port) for port in (serve.PORT, 18870, serve.LOCK_PORT))


def move(source, target):
    os.rename(source, target)  # Windows: fails rather than replace an existing target


def fingerprint(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return [path.stat().st_size, digest.hexdigest()]


def check_database(db, name):
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise Refused(f"{name} fails the SQLite integrity check.")


def snapshot(source, target):
    """One consistent copy of a database, even while the monitor is writing it."""
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(target)) as copy:
            db.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")  # a single file, no -wal beside it
            check_database(copy, source.name)


def data_files(data):
    names = ["history.db", "history.before-upgrade.db", "history.before-upgrade.retry.db",
             "backups/history-0.db", "backups/history-1.db", "manuf"]
    names += sorted("imagery/" + image.name for image in data.glob("imagery/*.jpg"))
    found = [name for name in names if ITEM.fullmatch(name) and (data / name).exists()]
    for name in found:
        # A link could point anywhere, including at a key.
        if (data / name).is_symlink():
            raise Refused(f"{name} is a link, not a file. Nothing was copied.")
    return found


def unpack(copy, into):
    """Write a copy's listed files into an empty folder, proving each one."""
    try:
        with closing(zipfile.ZipFile(copy)) if copy.is_file() else closing(Folder(copy)) as source:
            with source.open(MANIFEST) as stream:
                manifest = json.load(stream)
            listed, modified = manifest["files"], manifest["modified"]
            if "history.db" not in listed or not all(ITEM.fullmatch(name) for name in listed):
                raise Refused("The copy lists files that are not BeaconDesk data.")
            for name, expected in listed.items():
                target = into / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(name) as stream, open(target, "xb") as out:
                    shutil.copyfileobj(stream, out)
                if fingerprint(target) != expected:
                    raise Refused(f"{name} does not match the copy's manifest.")
                if name.endswith(".db"):
                    with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as db:
                        check_database(db, name)
                os.utime(target, (modified[name], modified[name]))  # snapshot rotation goes by age
    except Refused:
        raise
    except Exception as error:  # whatever a bad copy raises, it is refused
        raise Refused(f"The copy is damaged or incomplete ({type(error).__name__}).") from error


class Folder:
    def __init__(self, path):
        self.path = path

    def open(self, name):
        path = self.path / name
        if path.is_symlink():
            raise OSError("link in copy")
        return open(path, "rb")

    def close(self):
        pass


def export(where=None, data=None):
    """Make one verified copy and return its path."""
    data = Path(data or serve.DATA).resolve()
    name = "beacondesk-data-" + time.strftime("%Y%m%d-%H%M%S")
    if where is None:
        target = ROOT / "backups" / (name + ".zip")
    else:
        target = Path(where).resolve()
        if target.is_dir():
            target /= name
    if target.is_relative_to(data):
        raise Refused("Choose a place outside the BeaconDesk data folder.")
    if target.exists():
        raise Refused(f"{target} already exists. Choose a new name.")
    if not (data / "history.db").is_file():
        raise Refused(f"No BeaconDesk history in {data}.")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(target.name + ".part")
    staging.mkdir()
    try:
        files, listed, modified = staging / "files", {}, {}
        for item in data_files(data):
            copied = files / item
            copied.parent.mkdir(parents=True, exist_ok=True)
            modified[item] = (data / item).stat().st_mtime
            if item.endswith(".db"):
                try:
                    snapshot(data / item, copied)
                except sqlite3.Error as error:
                    raise Refused(f"{item} could not be copied ({error}). No copy was made.") from error
            else:
                shutil.copyfile(data / item, copied)
            listed[item] = fingerprint(copied)
        manifest = dict(note=NOTE, files=listed, modified=modified)
        (files / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        made = files
        if target.suffix.lower() == ".zip":
            made = staging / "copy.zip"
            with zipfile.ZipFile(made, "x", zipfile.ZIP_DEFLATED) as archive:
                for item in [*listed, MANIFEST]:
                    archive.write(files / item, item)
        unpack(made, staging / "check")  # the same reading that restore does
        move(made, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def refuse_while_running():
    if running():
        raise Refused("BeaconDesk is running. Run `python serve.py stop` and close any monitor window first.")


def restore(copy, data=None, set_aside=False):
    """Put a copy into the data folder. Returns where the old files went, or None."""
    refuse_while_running()
    data, copy = Path(data or serve.DATA).resolve(), Path(copy).resolve()
    # The write-ahead log moves first: left without its database, the next start would delete it.
    present = [name for name in SIDE + TOP if (data / name).exists()]
    occupied = [name for name in present if (data / name).is_file() or any((data / name).iterdir())]
    if occupied and not set_aside:
        raise Refused(f"{data} already holds {', '.join(occupied)}. Nothing was changed.\n"
                      "Add --set-aside to keep those in a replaced-<time> folder and restore.")
    if not copy.exists():
        raise Refused(f"{copy} does not exist.")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    staging = data.parent / f"{data.name}.restoring-{stamp}"
    staging.mkdir(parents=True)
    try:
        unpack(copy, staging)  # prove the whole copy before touching anything
        refuse_while_running()
        data.mkdir(exist_ok=True)
        aside = data / f"replaced-{stamp}" if present else None
        if aside:
            aside.mkdir()
        done = []

        def shift(source, target):
            move(source, target)
            done.append((source, target))

        try:
            for name in present:
                shift(data / name, aside / name)
            for name in TOP:
                if (staging / name).exists():
                    shift(staging / name, data / name)
        except BaseException as error:
            try:
                # Stop at the first failure, so an old log never lands beside the new database.
                for source, target in reversed(done):
                    move(target, source)
            except OSError:
                where = f" The previous files are in {aside}; move them back into {data}." if aside else ""
                raise Refused("The restore failed and could not be undone. Do not start BeaconDesk." + where) from error
            if aside:
                aside.rmdir()
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return aside


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    set_aside = "--set-aside" in args
    if set_aside:
        args.remove("--set-aside")
    try:
        if args[:1] == ["export"] and len(args) <= 2 and not set_aside:
            made = export(args[1] if len(args) == 2 else None)
            print(f"Verified copy: {made}\nIt holds private data. Keys are not in it.")
        elif args[:1] == ["restore"] and len(args) == 2:
            aside = restore(args[1], set_aside=set_aside)
            print("Restored." + (f" The previous files are in {aside}" if aside else ""))
        else:
            print(__doc__)
            return 2
    except (Refused, OSError, sqlite3.Error) as error:
        print("Stopped.", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
