"""Offline BeaconDesk check. Copy only audited sources and synthetic tests."""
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
        subjects = [root / n for n in ("patterns.py", "positioning.py", "atlas.py", "wifi_info.py", "inventory.py", "library.py", "receiver.py", "monitor.py", "serve.py", "portable.py", "server.py")]
        subjects += [root / "Pixel" / n for n in ("connect.py", "AndroidManifest.xml", "Build.ps1")]
        subjects += sorted((root / "Pixel").glob("*.java"))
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
            subprocess.run([node,*args,str(dest)],cwd=work,env=env,check=True,stdin=subprocess.DEVNULL)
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
def block(event,args):
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'os.startfile')):
        raise RuntimeError('External access forbidden')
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
