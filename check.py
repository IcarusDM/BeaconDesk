"""Offline BeaconDesk check. Copy only audited sources and synthetic tests.

Tests run with a scratch profile and environment. Python may read only the
scratch folder and its own installation, and write only in the scratch folder.
Node gets the matching permission flag (Node 22.13 or later). This guards
against accidents; it is not a sandbox for hostile code. Review changes first.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="bd-check-") as scratch:
        work = Path(scratch)
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR"):
            env[key] = scratch
        # Tests read these as synthetic subjects. monitor.py is read as text, never imported.
        subjects = [root / n for n in ("patterns.py", "positioning.py", "atlas.py", "wifi_info.py", "inventory.py", "library.py", "receiver.py", "monitor.py", "serve.py", "portable.py", "server.py", "gateway.py", "collectors.py", "airwaves.py", "identity.py")]
        subjects += [root / "Pixel" / n for n in ("connect.py", "AndroidManifest.xml", "Build.ps1")]
        subjects += sorted((root / "Pixel").glob("*.java"))
        # Globs, so a tree without these files still checks. Source text only, never built output.
        subjects += sorted(root.glob("locate.py")) + sorted(root.glob("calibrate.py")) + sorted(root.glob("collector.py"))
        subjects += sorted(p for p in (root / "Beacon").rglob("*") if p.suffix in (".java", ".xml", ".ps1")
                           and "build" not in p.relative_to(root / "Beacon").parts)
        subjects += sorted(p for p in (root / "Ranger").rglob("*") if p.suffix in (".kt", ".kts", ".xml", ".toml")
                           and "build" not in p.relative_to(root / "Ranger").parts)
        for source in [*subjects, *sorted((root / "tests").rglob("test_*.py"))]:
            if source.is_symlink() or not source.resolve().is_relative_to(root):
                raise SystemExit("Unsafe fixture path")
            dest = work / source.relative_to(root)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,dest)
        for source in [*root.glob("*.py"), *(root / "Pixel").glob("*.py")]:
            compile(source.read_bytes(),source.name,"exec")
        # No project entry points, site packages, key stores, .env or real databases.
        result = subprocess.run([sys.executable,"-I","-S","-B","-c",WORKER],
                                cwd=work,env=env,stdin=subprocess.DEVNULL)
        if result.returncode:
            raise SystemExit(result.returncode)
        scripts = [*sorted(root.glob("*.js")), *sorted((root / "tests" / "ui").glob("*.test.js"))]
        node = shutil.which("node")
        if scripts and not node:
            raise SystemExit("Node unavailable. Dashboard checks incomplete.")
        for source in scripts:
            if source.is_symlink() or not source.resolve().is_relative_to(root):
                raise SystemExit("Unsafe script path")
            dest = work / source.name
            shutil.copyfile(source,dest)
            args = [] if source.name.endswith(".test.js") else ["--check"]
            subprocess.run([node,"--permission",f"--allow-fs-read={work}",*args,str(dest)],cwd=work,env=env,check=True,stdin=subprocess.DEVNULL)
        print("BeaconDesk offline check complete")


WORKER = """
import os, sys, types, unittest
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname
from types import SimpleNamespace

# Stub the archive's HTTP boundary. Client construction must fail offline.
class BadRequest(Exception):
    def __init__(self, **kwargs): super().__init__('bad batch')
class Conflict(Exception):
    def __init__(self, **kwargs): super().__init__('conflict')
def offline(*args, **kwargs):
    raise RuntimeError('Network forbidden')
http = types.ModuleType('aiohttp')
http.ClientSession = offline
http.ClientError = OSError
http.web = SimpleNamespace(HTTPBadRequest=BadRequest,HTTPConflict=Conflict)
sys.modules['aiohttp'] = http
sys.path.insert(0,str(Path.cwd()))
SCRATCH = Path.cwd().resolve()
def in_scratch(name):
    # The hook cannot see uri=, so a file: name must stay inside under both readings.
    name = os.fsdecode(name)
    if '%00' in name or chr(0) in name:
        return False  # SQLite stops reading there
    if name.startswith('file:'):
        literal = Path(os.path.normpath(os.path.join(os.getcwd(), name)))
        parts = urlsplit(name)
        if parts.netloc or not literal.is_relative_to(SCRATCH):
            return False
        name = url2pathname(parts.path)
    path = Path(name)
    return path.is_absolute() and path.resolve().is_relative_to(SCRATCH)
PYTHON = tuple({Path(os.path.realpath(p)) for p in (sys.base_prefix, sys.base_exec_prefix)})
# Audit events that name files: how many leading arguments are paths, and whether they write.
FILE_EVENTS = {'os.listdir': (1, False), 'os.scandir': (1, False), 'os.mkdir': (1, True),
               'os.remove': (1, True), 'os.rmdir': (1, True), 'os.chmod': (1, True),
               'os.truncate': (1, True), 'os.rename': (2, True), 'os.link': (2, True),
               'os.symlink': (2, True), 'os.utime': (1, True)}
def guard(name, writes):
    if isinstance(name, int):
        return  # an already open descriptor
    name = os.fsdecode('.' if name is None else name)
    if name.lower() == os.devnull:
        return
    path = Path(os.path.realpath(name))
    allowed = (SCRATCH,) if writes else (SCRATCH, *PYTHON)
    if not any(path.is_relative_to(base) for base in allowed):
        raise RuntimeError('File access outside the check folder forbidden')
def block(event,args):
    if event=='open':
        guard(args[0], bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)))
    elif event=='_winapi.CopyFile2':
        # shutil.copy2 copies through Windows without opening a Python file.
        guard(args[0], False)
        guard(args[1], True)
    elif event in FILE_EVENTS:
        count, writes = FILE_EVENTS[event]
        for name in args[:count]:
            guard(name, writes)
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'os.startfile', 'os.spawn',
                         'os.exec', '_winapi.CreateProcess')):
        raise RuntimeError('External access forbidden')
    if event=='ctypes.dlopen' and args[0] is not None:
        # A test that forgot to fake wlanapi would scan the real radio. Windows ignores case,
        # trailing dots and spaces, and allows a drive or ::$DATA around the name.
        leaf = os.fsdecode(args[0]).lower().replace(chr(92), '/').split('/')[-1]
        if any(p.rstrip('. ').removesuffix('.dll').rstrip('. ') == 'wlanapi' for p in leaf.split(':')):
            raise RuntimeError('Loading wlanapi is forbidden in the check')
    if event=='sqlite3.connect' and args[0]!=':memory:' and not in_scratch(args[0]):
        raise RuntimeError('Only in-memory or scratch archives allowed')
sys.addaudithook(block)
suite = unittest.defaultTestLoader.discover('tests')
if not suite.countTestCases():
    raise SystemExit('No archive tests found')
raise SystemExit(0 if unittest.TextTestRunner().run(suite).wasSuccessful() else 1)
"""

if __name__ == "__main__":
    main()
