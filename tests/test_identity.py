"""Vendor, host name and device-kind hints, using made-up addresses and names."""
import http.client
import sys
import tempfile
import types
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch


def load():
    """Import identity with a made-up Bleak company table, then put sys.modules back."""
    table = types.ModuleType("bleak.backends._manufacturers")
    table.MANUFACTURERS = {1: "Made-up Maker"}
    stubs = {"bleak": types.ModuleType("bleak"), "bleak.backends": types.ModuleType("bleak.backends"),
             table.__name__: table}
    names = [*stubs, "identity"]
    saved = {n: sys.modules.pop(n) for n in names if n in sys.modules}
    sys.modules.update(stubs)
    try:
        import identity
        return identity
    finally:
        for n in names:
            sys.modules.pop(n, None)
        sys.modules.update(saved)


identity = load()

MANUF = (b"# made-up registry\n\n"
         b"00:00:01\tShort\tMade-up first entry\n"
         b"00:00:5E\tDoc\tMade-up 24 bit\n"
         b"00:00:5E:10:00:00/28\tDoc28\tMade-up 28 bit\n"
         b"00:00:5E:00:50:00/36\tDoc36\tMade-up 36 bit\n"
         b"00:00:6F\tOnlyShort\n"
         b"lonely\n")


class Reply:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.data


class RegistryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for patcher in (patch.dict(identity.prefixes, clear=True),
                        patch.object(identity, "registry", "Loading vendor list"),
                        # The made-up list is tiny; the real floor is far higher.
                        patch.object(identity, "MINIMUM_ENTRIES", 5, create=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def load(self, **kwargs):
        with patch.object(urllib.request, "urlopen", **kwargs) as fetch:
            identity.load_registry(self.root)
        return fetch

    def test_download_is_saved_and_longest_prefix_wins(self):
        fetch = self.load(return_value=Reply(MANUF))
        fetch.assert_called_once_with(identity.source, timeout=15)
        self.assertEqual((self.root / "manuf").read_bytes(), MANUF)
        self.assertIn("local copy", identity.registry)
        for address, maker in (("00:00:5e:00:53:0a", "Made-up 36 bit"),
                               ("00-00-5E-10-53-0A", "Made-up 28 bit"),
                               ("0000.5e20.530a", "Made-up 24 bit"),
                               ("00005E", "Made-up 24 bit"),
                               (" 00 00 6f 00 53 0a ", "OnlyShort"),
                               ("00:00:70:00:53:0a", "No registered prefix match")):
            with self.subTest(address):
                self.assertEqual(identity.vendor(address), maker)

    def test_local_copy_needs_no_download(self):
        (self.root / "manuf").write_bytes(MANUF)
        self.load(side_effect=AssertionError("no download")).assert_not_called()
        self.assertEqual(identity.vendor("00:00:5e:20:53:0a"), "Made-up 24 bit")

    def test_bad_or_failed_download_is_not_saved(self):
        for name, kwargs in (("sign-in page", dict(return_value=Reply(b"<html>made up</html>"))),
                             ("offline", dict(side_effect=OSError("made up")))):
            with self.subTest(name):
                self.load(**kwargs)
                self.assertFalse((self.root / "manuf").exists())
                self.assertEqual(identity.registry, "Vendor list unavailable")
                self.assertEqual(identity.prefixes, {})

    def test_one_odd_line_does_not_discard_the_list(self):
        data = MANUF + b"00:00:6F:00/xx\tBad\n"
        (self.root / "manuf").write_bytes(data)
        self.load(side_effect=AssertionError("no download")).assert_not_called()
        self.assertIn("local copy", identity.registry)
        self.assertEqual(identity.vendor("00:00:5e:20:53:0a"), "Made-up 24 bit")
        self.assertEqual(identity.vendor("00:00:6f:00:53:0a"), "OnlyShort")

    def test_truncated_download_is_not_saved(self):
        for name, data in (("inside a line", MANUF[:-3]),
                           ("between lines", MANUF[:MANUF.index(b"00:00:6F")])):
            with self.subTest(name):
                self.load(return_value=Reply(data))
                self.assertFalse((self.root / "manuf").exists())
                self.assertEqual(identity.registry, "Vendor list unavailable")
                self.assertEqual(identity.prefixes, {})

    def test_truncated_local_copy_is_fetched_again(self):
        for name, data in (("inside a line", MANUF[:-3]),
                           ("between lines", MANUF[:MANUF.index(b"00:00:6F")]),
                           ("empty", b"")):
            with self.subTest(name):
                (self.root / "manuf").write_bytes(data)
                self.load(return_value=Reply(MANUF)).assert_called_once()
                self.assertEqual((self.root / "manuf").read_bytes(), MANUF)
                self.assertEqual(identity.vendor("00:00:6f:00:53:0a"), "OnlyShort")

    def test_truncated_local_copy_is_still_used_when_fetching_fails(self):
        data = MANUF[:MANUF.index(b"OnlyShort") + 4]
        for name, kwargs in (("offline", dict(side_effect=OSError("made up"))),
                             ("cut download", dict(return_value=Reply(MANUF[:40])))):
            with self.subTest(name):
                (self.root / "manuf").write_bytes(data)
                self.load(**kwargs)
                self.assertEqual((self.root / "manuf").read_bytes(), data)
                self.assertIn("incomplete", identity.registry)
                self.assertEqual(identity.vendor("00:00:5e:20:53:0a"), "Made-up 24 bit")
                # The cut last line is not trusted.
                self.assertEqual(identity.vendor("00:00:6f:00:53:0a"), "No registered prefix match")

    def test_cut_connection_is_handled(self):
        class Cut(Reply):
            def read(self):
                raise http.client.IncompleteRead(self.data)

        for name, kwargs in (("while reading", dict(return_value=Cut(MANUF[:40]))),
                             ("bad reply", dict(side_effect=http.client.BadStatusLine("made up")))):
            with self.subTest(name):
                self.load(**kwargs)
                self.assertFalse((self.root / "manuf").exists())
                self.assertEqual(identity.registry, "Vendor list unavailable")

    def test_addresses_that_are_not_looked_up(self):
        for bad in ("", "00005", "0000500", "00:00:5e:00:53", "00:00:5e:00:53:0a:0b", "zz:00:5e"):
            with self.subTest(bad):
                self.assertTrue(identity.vendor(bad).startswith("Enter a MAC"))
        for local in ("02:00:5e:00:53:0a", "06005E"):
            with self.subTest(local):
                self.assertEqual(identity.vendor(local), "Locally assigned / possibly private")


class HostnameTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(identity.names, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = 1000.0
        clock = patch.object(identity, "time", types.SimpleNamespace(monotonic=lambda: self.now))
        clock.start()
        self.addCleanup(clock.stop)

    def look(self, mac="00:00:5e:00:53:0a", **kwargs):
        with patch.object(identity.socket, "gethostbyaddr", **kwargs) as lookup:
            return identity.hostname("192.0.2.10", mac), lookup.call_count

    def test_name_is_cached_for_ten_minutes_per_address_pair(self):
        answer = dict(return_value=("desk.example.", [], []))
        self.assertEqual(self.look(**answer), ("desk.example", 1))
        self.now += 599
        self.assertEqual(self.look(**answer), ("desk.example", 0))
        self.assertEqual(self.look("00:00:5e:00:53:0b", **answer), ("desk.example", 1))
        self.now += 2
        self.assertEqual(self.look(**answer), ("desk.example", 1))

    def test_no_name_is_retried_after_ninety_seconds(self):
        for name, answer in (("failed", dict(side_effect=OSError("made up"))),
                             ("echoed address", dict(return_value=("192.0.2.10", [], [])))):
            with self.subTest(name):
                identity.names.clear()
                self.assertEqual(self.look(**answer), ("", 1))
                self.now += 89
                self.assertEqual(self.look(**answer), ("", 0))
                self.now += 2
                self.assertEqual(self.look(**answer), ("", 1))


class KindTests(unittest.TestCase):
    def test_advertisement_hints(self):
        ad = types.SimpleNamespace(manufacturer_data={1: b"", 65000: b""},
                                   service_uuids=["b", "a"], service_data={"a": b"", "c": b""})
        hints = {}
        identity.advertisement(hints, ad)
        self.assertEqual(hints, dict(companies=["Made-up Maker", "Company ID 65000"],
                                     services=["a", "b", "c"]))

    def test_name_hints(self):
        for name, kind in (("Made-up AirTag", "Tracker"), ("Mavic 0", "Drone"), ("Porch CAM", "Camera"),
                           ("Headset 0", "Headset"), ("AirPods", "Headphones"), ("USB mic", "Microphone"),
                           ("HomePod", "Speaker"), ("Roku 0", "TV"), ("Pixel 0", "Phone"),
                           ("ThinkPad", "Computer"), ("Mouse 0", "Input device"), ("Fitbit 0", "Watch"),
                           ("LaserJet", "Printer"), ("Router 0", "Network equipment")):
            with self.subTest(name):
                self.assertEqual(identity.identify(name), (kind, "Name match"))

    def test_service_hints_only_when_the_name_says_nothing(self):
        for code, kind in (("feaa", "Beacon"), ("184d", "Microphone control"), ("1850", "Audio device"),
                           ("1812", "Input device"), ("180d", "Heart rate sensor")):
            with self.subTest(code):
                uuid = f"0000{code.upper()}-0000-1000-8000-00805f9b34fb"
                self.assertEqual(identity.identify("", [uuid]), (kind, "Advertised service " + code))
                self.assertEqual(identity.identify("Speaker", [uuid]), ("Speaker", "Name match"))
        self.assertEqual(identity.identify("Made-up thing", ["0000ffff"]),
                         ("Unclassified", "Limited identification data"))

    def test_describe_unknown_and_trusted(self):
        radio = dict(name="Camera", mac="00:00:5e:00:53:0a", companies=["A", "B"], near=True)
        result = identity.describe("k", radio, {})
        self.assertEqual((result["maker"], result["kind"], result["score"]), ("A, B", "Camera", 80))
        self.assertEqual(result["reasons"],
                         ["Unrecognized +40", "Sustained proximity +15", "Possible camera +25"])
        trusted = identity.describe("k", radio, {"k": "Mine"})
        self.assertEqual((trusted["score"], trusted["reasons"]), (0, ["Trusted by you"]))
        nicknamed = identity.describe("k", dict(radio, name=""), {"k": "Kitchen speaker"})
        self.assertEqual((nicknamed["kind"], nicknamed["clue"]), ("Speaker", "Nickname match"))

    def test_describe_lan_and_router(self):
        lan = dict(name="", mac="02:00:5e:00:53:0a", ip="192.0.2.1", state="Connected")
        result = identity.describe("k", lan, {})
        self.assertEqual(result["maker"], "Locally assigned / possibly private")
        self.assertEqual((result["score"], result["kind"]), (60, "Unclassified"))
        self.assertEqual(identity.describe("k", dict(lan, state="Seen"), {})["score"], 40)
        router = identity.describe("k", dict(lan, router=True), {})
        self.assertEqual((router["kind"], router["clue"]), ("Gateway", "Windows default route"))


if __name__ == "__main__":
    unittest.main()
