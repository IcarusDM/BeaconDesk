"""Keep the BeaconDesk monitor running.

    python serve.py          run the keeper (leave it running in the background)
    python serve.py status   exit 0 if the dashboard answers and a keeper watches it
    python serve.py stop     stop the keeper, and the monitor if the keeper started it

A monitor that is already running (started some other way) is watched, never
killed; if it goes away the keeper starts this checkout's monitor. Before this
code first opens an older history database, a copy is saved beside it.
With run --restore-link the keeper also restores the phone's link: see restore_phone_link.
Leave automatic phone linking off when another build is using the Pixel.
"""
from contextlib import closing
from functools import partial
from pathlib import Path
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
STOP = LOGS / "serve.stop"
URL, PORT, LOCK_PORT = "http://127.0.0.1:18869/", 18869, 18899
COMMAND = [sys.executable, "-u", str(ROOT / "monitor.py"), "--headless"]
DATA = Path(os.environ.get("LOCALAPPDATA", ROOT)) / "BeaconDesk-dev"
SECRET = re.compile(r"TOKEN|SECRET|PASSW|CREDENTIAL|API_?KEY|ANTHROPIC|OPENAI|CLAUDE|^GH_|^GITHUB_", re.I)
LINK, PACKAGE, LINK_S, ADB_TIMEOUT_S = "tcp:18770", "local.beacondesk.receiver", 30, 20
GRACE_S, CHECK_S, MISSES, HEALTHY_S, MAX_WAIT_S, LOG_MAX = 30, 5, 3, 60, 60, 5_000_000


def say(text):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}", flush=True)


def answers():
    try:
        with urllib.request.urlopen(URL, timeout=10) as response:
            return b"BeaconDesk" in response.read()
    except OSError:
        return False


def port_busy(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def backup_before_upgrade():
    """Copy an old-format history database before newer code changes its tables."""
    db = DATA / "history.db"
    if not db.exists():
        return
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source:
        columns = {row[1] for row in source.execute("PRAGMA table_info(measurements)")}
        if not columns or "session" in columns:
            return
        target = DATA / "history.before-upgrade.db"
        pending = target.with_suffix(".pending")
        with closing(sqlite3.connect(pending)) as copy:
            source.backup(copy)
    pending.replace(target)
    say(f"saved a copy of the history database before the upgrade: {target.name}")


def kill_child_with_me():
    """Windows: put this process in a job so the monitor dies even if the keeper is killed."""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", w.DWORD), ("c", ctypes.c_size_t),
                    ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.GetCurrentProcess.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job = k.CreateJobObjectW(None, None)
    info = Extended()
    # KILL_ON_JOB_CLOSE, and BREAKAWAY_OK so that only adb (see adb_run) may leave the job.
    info.basic.flags = 0x2000 | 0x800
    k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    if not k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
        say("warning: the monitor may outlive this keeper if it is killed")


def child_env():
    return {k: v for k, v in os.environ.items() if not SECRET.search(k)}


def find_adb():
    """The adb that Pixel/connect.py uses, or None."""
    fallback = Path.home() / "Downloads" / "platform-tools" / "adb.exe"
    return shutil.which("adb") or (str(fallback) if fallback.exists() else None)


def adb_run(adb, *args):
    """Run one adb command and return (exit code, output).

    Any adb command may start the long-lived adb server. It must outlive the
    keeper, so adb breaks away from the job. Output goes to a file because a
    server holding an inherited pipe would hang the read past the timeout.
    """
    flags = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryFile() as out:
        code = subprocess.run([adb, *args], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL,
                              cwd=Path(adb).parent, env=child_env(), timeout=ADB_TIMEOUT_S,
                              creationflags=flags).returncode
        out.seek(0)
        return code, out.read().decode("utf-8", "replace")


def restore_phone_link(run):
    """Forward the installed app to the development receiver wherever the link is missing.

    Only devices that adb already lists as authorized and that have the receiver
    installed. run(*args) is adb_run. Returns how many forwards were added.
    """
    code, listing = run("devices")
    if code:
        return 0
    added = 0
    for line in listing.splitlines():
        serial, tab, state = line.partition("\t")
        if not tab or state.strip() != "device":
            continue
        try:
            code, found = run("-s", serial, "shell", "pm", "path", PACKAGE)
            if code or not found.startswith("package:"):
                continue
            # --no-rebind fails, changing nothing, while the port is already forwarded.
            if run("-s", serial, "reverse", "--no-rebind", LINK, "tcp:18870")[0] == 0:
                added += 1
        except (OSError, subprocess.SubprocessError):
            continue
    return added


def link_once():
    try:
        adb = find_adb()
        if adb and restore_phone_link(partial(adb_run, adb)):
            say("restored the phone link on port 18870")
    except Exception:
        pass  # never logged: adb errors carry device serials and addresses


def watch_phone():
    """Runs on its own thread, so a slow adb never delays monitor supervision."""
    while not STOP.exists():
        link_once()
        time.sleep(LINK_S)


def start():
    backup_before_upgrade()
    log = LOGS / "monitor.log"
    if log.exists() and log.stat().st_size > LOG_MAX:
        log.replace(LOGS / "monitor.old.log")
    with open(log, "ab") as out:
        process = subprocess.Popen(COMMAND, cwd=ROOT, env=child_env(), stdout=out, stderr=out)
    say(f"monitor started, pid {process.pid}")
    return process


def keep(lock):
    process, started, next_try, wait, misses, outside = None, 0.0, 0.0, 0, 0, False
    try:
        while not STOP.exists():
            lock.settimeout(0)  # drain status connections
            try:
                while True:
                    lock.accept()[0].close()
            except OSError:
                pass
            now = time.time()
            if process is None:
                if port_busy(PORT):
                    if not outside:
                        say("a monitor is already running outside this keeper; watching it" if answers()
                            else f"port {PORT} is held by another program; not touching it")
                    outside = True
                elif now >= next_try:
                    outside = False
                    try:
                        process, started, misses = start(), now, 0
                    except (OSError, sqlite3.Error) as error:
                        next_try = now + MAX_WAIT_S
                        say(f"could not start the monitor: {type(error).__name__}: {error}")
            else:
                why = None
                if process.poll() is not None:
                    why = f"exited with code {process.returncode}"
                elif answers():
                    misses = 0
                    if now - started > HEALTHY_S:
                        wait = 0
                elif now - started >= GRACE_S:
                    misses += 1
                    if misses >= MISSES:
                        why = "stopped answering"
                if why:
                    if process.poll() is None:
                        process.kill()
                    process.wait()
                    process = None
                    wait = min(MAX_WAIT_S, max(2, wait * 2))
                    next_try = now + wait
                    say(f"monitor {why}; restarting in {wait} s (see logs/monitor.log)")
            time.sleep(CHECK_S)
    except KeyboardInterrupt:
        pass
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait()


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "run"
    LOGS.mkdir(exist_ok=True)
    if command == "status":
        keeper, dashboard = port_busy(LOCK_PORT), answers()
        print(f"{'up  ' if keeper else 'DOWN'} keeper")
        print(f"{'up  ' if dashboard else 'DOWN'} dashboard :{PORT}")
        return 0 if keeper and dashboard else 1
    if command == "stop":
        if not port_busy(LOCK_PORT):
            print("no keeper is running")
            return 0
        STOP.touch()
        for _ in range(30):
            time.sleep(1)
            if not port_busy(LOCK_PORT):
                print("stopped")
                return 0
        print("the keeper did not stop")
        return 1
    if command != "run":
        print(__doc__)
        return 2
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
        lock.listen(16)
    except OSError:
        say("a keeper is already running; see: python serve.py status")
        return 3
    kill_child_with_me()
    STOP.unlink(missing_ok=True)
    say(f"keeper running from {ROOT}")
    if "--restore-link" in sys.argv:
        threading.Thread(target=watch_phone, daemon=True).start()
    keep(lock)
    STOP.unlink(missing_ok=True)
    say("keeper stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
