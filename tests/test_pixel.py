"""Synthetic pairing and link tests. No device, adb, network or real key.

Android behaviour is not run here. The manifest and Java cases read source text,
so they cannot show what a phone enforces.
"""
import hashlib
import hmac
import importlib.util
import io
import json
import re
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import receiver

ROOT = Path(__file__).resolve().parents[1]
PIXEL = ROOT / "Pixel"
ANDROID = "{http://schemas.android.com/apk/res/android}"
KEY = "0123456789abcdef" * 3
NONCE = "a1" * 16


def code(name):
    return re.sub(r"(?<!:)//[^\n]*|/\*.*?\*/", "", (PIXEL / name).read_text(encoding="utf-8"), flags=re.S)


class Pairing(unittest.TestCase):
    def run_connect(self, *argv):
        spec = importlib.util.spec_from_file_location("pixel_connect", PIXEL / "connect.py")
        connect = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(connect)
        calls = []

        def android(*args, serial=None, timeout=45):
            calls.append(args)
            return "35" if "ro.build.version.sdk" in args else ""

        with tempfile.TemporaryDirectory() as local:
            (Path(local) / "BeaconDesk-dev").mkdir()
            (Path(local) / "BeaconDesk-dev" / "pixel.key").write_text(KEY)
            browser = types.SimpleNamespace(open=lambda url: None)
            with patch.object(connect, "android", android), \
                 patch.object(connect, "phones", lambda: [("synthetic", "Pixel")]), \
                 patch.object(connect, "urlopen", lambda *a, **k: io.BytesIO()), \
                 patch.object(connect.sys, "argv", ["connect.py", *argv]), \
                 patch.dict(connect.os.environ, {"LOCALAPPDATA": local}), \
                 patch.dict("sys.modules", {"webbrowser": browser}), \
                 redirect_stdout(io.StringIO()):
                connect.connect()
        return calls

    def test_script_pairs_through_the_guarded_component(self):
        self.assertEqual(("shell", "am", "start", "-n", "local.beacondesk.receiver/.PairActivity",
                          "--es", "sessionKey", KEY), self.run_connect()[-1])

    def test_phone_dashboard_is_forwarded_only_on_request(self):
        dashboard = ("reverse", "tcp:18869", "tcp:18869")
        self.assertNotIn(dashboard, self.run_connect())
        self.assertIn(dashboard, self.run_connect("--phone-dashboard"))


class Listing(unittest.TestCase):
    MDNS = "adb-SYNTH (2)._adb-tls-connect._tcp"
    IP = "192.0.2.7:5555"

    def phones(self, devices):
        spec = importlib.util.spec_from_file_location("pixel_connect", PIXEL / "connect.py")
        connect = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(connect)

        def android(*args, serial=None, timeout=45):
            if args == ("devices",):
                return "List of devices attached\n" + "".join(f"{s}\t{state}\n" for s, state, _ in devices)
            hardware = {s: h for s, _, h in devices}[serial]
            return hardware if args[-1] == "ro.serialno" else "Pixel 9"

        with patch.object(connect, "android", android):
            return [serial for serial, _ in connect.phones()]

    def test_one_phone_on_wireless_is_listed_once(self):
        both = [(self.MDNS, "device", "HW1"), (self.IP, "device", "HW1")]
        self.assertEqual([self.IP], self.phones(both))
        self.assertEqual([self.IP], self.phones(both[::-1]))
        self.assertEqual(["USB1"], self.phones(both + [("USB1", "device", "HW1")]))

    def test_different_or_unidentified_phones_stay_separate(self):
        self.assertEqual(["A", "B"], self.phones([("A", "device", "HW1"), ("B", "device", "HW2")]))
        self.assertEqual(["A", "B"], self.phones([("A", "device", ""), ("B", "device", "")]))
        self.assertEqual([], self.phones([("A", "offline", "HW1"), ("B", "unauthorized", "HW2")]))


class Components(unittest.TestCase):
    def test_only_launcher_and_shell_guarded_pairing_are_exported(self):
        app = ET.parse(PIXEL / "AndroidManifest.xml").getroot().find("application")
        exported = {}
        for part in app:
            self.assertIn(part.get(ANDROID + "exported"), ("true", "false"))
            if part.get(ANDROID + "exported") == "true":
                exported[part.get(ANDROID + "name")] = (
                    part.get(ANDROID + "permission"),
                    [n.get(ANDROID + "name") for f in part.findall("intent-filter") for n in f])
        self.assertEqual({
            ".ReceiverActivity": (None, ["android.intent.action.MAIN", "android.intent.category.LAUNCHER"]),
            ".PairActivity": ("android.permission.DUMP", []),
        }, exported)

    def test_launcher_activity_takes_nothing_from_its_caller(self):
        source = code("ReceiverActivity.java")
        for call in ("getIntent", "Extra(", "getExtras", "getData", "getAction", "putString"):
            self.assertNotIn(call, source)

    def test_only_the_guarded_component_stores_the_key(self):
        writers = [p.name for p in PIXEL.glob("*.java") if 'putString("sessionKey"' in code(p.name)]
        self.assertEqual(["PairActivity.java"], writers)

    def test_build_compiles_every_source(self):
        build = (PIXEL / "Build.ps1").read_text(encoding="utf-8")
        for source in PIXEL.glob("*.java"):
            self.assertIn("\\" + source.name + '"', build)


class Advertisements(unittest.TestCase):
    def test_missing_manufacturer_data_is_guarded(self):
        source = code("RangingService.java")
        self.assertEqual(1, source.count("makers.size()"))
        self.assertRegex(source, r"makers\s*!=\s*null\s*&&\s*i\s*<\s*makers\.size\(\)")

    def test_missing_service_data_is_guarded(self):
        source = code("RangingService.java")
        self.assertEqual(1, source.count("getServiceData()"))
        self.assertRegex(source, r"(\w+)\s*=\s*scan\.getServiceData\(\);\s*"
                                 r"if\s*\(\s*\1\s*!=\s*null\s*\)\s*services\.addAll\(\1\.keySet\(\)\);")


def mac(*parts):
    return hmac.new(KEY.encode(), b"\n".join(parts), hashlib.sha256).hexdigest()


class Response:
    def __init__(self, body=b"", headers=None, content_type=None):
        self.body, self.headers = body, headers or {}


class Forbidden(Exception):
    pass


class Request:
    def __init__(self, body=b"", **headers):
        self.body = body
        self.headers = {k.replace("_", "-"): v for k, v in headers.items()}

    async def read(self):
        return self.body

    async def json(self):
        return json.loads(self.body)


def finish(coroutine):
    """Run a coroutine that never suspends. An event loop would open a socket."""
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("Unexpected suspension")


class Link(unittest.TestCase):
    def setUp(self):
        self.batches = []
        self.pixel = receiver.Receiver(KEY)
        self.pixel.library = types.SimpleNamespace(
            ingest=lambda points, conflicts=None: self.batches.append(points) or 7)
        web = types.SimpleNamespace(
            Response=Response, HTTPForbidden=Forbidden,
            json_response=lambda data, headers=None: Response(json.dumps(data).encode(), headers))
        patcher = patch.object(receiver, "web", web)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.body = json.dumps({"points": [], "holdConflicts": True}).encode()

    def signed(self, body, nonce=NONCE):
        return Request(body, X_Nonce=nonce, X_Auth=mac(b"phone", nonce.encode(), body))

    def test_pc_proves_the_key_before_the_phone_sends_anything(self):
        reply = finish(self.pixel.hello(Request(X_Nonce=NONCE)))
        self.assertEqual(mac(b"hello", NONCE.encode()), reply.headers["X-Proof"])
        with self.assertRaises(Forbidden):
            finish(self.pixel.hello(Request(X_Nonce="hello")))

    def test_signed_upload_gets_a_signed_reply(self):
        reply = finish(self.pixel.phone(self.signed(self.body)))
        self.assertEqual(7, json.loads(reply.body)["ack"])
        self.assertEqual(mac(b"reply", NONCE.encode(), reply.body), reply.headers["X-Proof"])

    def test_only_a_signed_upload_moves_the_server(self):
        moved = []
        self.pixel.place = lambda spot: bool(moved.append(spot)) or True
        body = json.dumps({"points": [], "server": {"lat": 40, "lon": -88, "accuracy": 9}}).encode()
        finish(self.pixel.phone(Request(body, X_Receiver=KEY)))
        self.assertEqual([], moved)
        reply = finish(self.pixel.phone(self.signed(body)))
        self.assertTrue(json.loads(reply.body)["placed"])
        self.assertEqual(9, moved[0]["accuracy"])

    def test_home_point_reaches_the_phone_only_up_to_35_m(self):
        here = dict(lat=40.0, lon=-88.0)
        # A click from an old page carries no accuracy and is still sent.
        for extra, sent in (({}, True), (dict(accuracy=4.0), True), (dict(accuracy=35.0), True),
                            (dict(accuracy=35.1), False), (dict(accuracy=900.0), False)):
            with self.subTest(extra=extra):
                self.pixel.home = dict(here, **extra)
                reply = json.loads(finish(self.pixel.phone(self.signed(self.body))).body)
                self.assertEqual([40.0, -88.0] if sent else None, reply.get("home"))
        self.pixel.home = here
        unsigned = finish(self.pixel.phone(Request(self.body, X_Receiver=KEY)))
        self.assertNotIn("home", json.loads(unsigned.body))

    def test_wrong_proof_is_refused_without_ingest(self):
        changed = self.signed(self.body)
        changed.body = self.body + b" "
        for request in (changed, Request(self.body), Request(self.body, X_Receiver="f" * 48),
                        Request(self.body, X_Nonce=NONCE, X_Auth="\u00e9")):
            with self.assertRaises(Forbidden):
                finish(self.pixel.phone(request))
        self.assertEqual([], self.batches)

    def test_damaged_pc_key_lets_nobody_in(self):
        for damaged in ("", KEY[:4]):
            self.pixel.secret = damaged
            for request in (Request(self.body), Request(self.body, X_Receiver=damaged)):
                with self.assertRaises(Forbidden):
                    finish(self.pixel.phone(request))
            with self.assertRaises(Forbidden):
                finish(self.pixel.hello(Request(X_Nonce=NONCE)))
        self.assertEqual([], self.batches)

    def test_installed_phone_build_still_connects(self):
        reply = finish(self.pixel.phone(Request(self.body, X_Receiver=KEY)))
        self.assertEqual(7, json.loads(reply.body)["ack"])

    def test_phone_verifies_before_sending_and_before_deleting(self):
        source = code("RangingService.java")
        self.assertNotIn("X-Receiver", source)
        exchange = source[source.index("private void exchange("):]
        order = ['LinkAuth.sign(secret,"hello"', "pending()", 'LinkAuth.sign(secret,"phone"',
                 'LinkAuth.sign(secret,"reply"', "acknowledge("]
        places = [exchange.index(step) for step in order]
        self.assertEqual(sorted(places), places)
        monitor = (ROOT / "monitor.py").read_text(encoding="utf-8")
        self.assertIn('add_get("/hello", pixel.hello)', monitor)
