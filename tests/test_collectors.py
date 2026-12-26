"""Collector translation with fake radios, router, store and clock. Nothing is contacted.

The check forbids sockets, so no event loop can start. The fakes never suspend,
which lets each coroutine be stepped once by hand.
"""
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import inventory
from inventory import Inventory

MAC = "00:00:5e:00:53:0a"
OTHER = "00:00:5e:00:53:0b"
NOW = 1_700_000_000.0


def load():
    """Import collectors with stand-ins for Bleak and aiohttp, then put sys.modules back."""
    bleak, backends, table, web = (types.ModuleType(n) for n in (
        "bleak", "bleak.backends", "bleak.backends._manufacturers", "aiohttp"))
    table.MANUFACTURERS = {1: "Made-up Maker"}

    def offline(*args, **kwargs):
        raise RuntimeError("Network forbidden")

    bleak.BleakScanner = web.ClientSession = web.ClientTimeout = offline
    web.ClientError = type("ClientError", (Exception,), {})
    stubs = {m.__name__: m for m in (bleak, backends, table, web)}
    names = [*stubs, "identity", "collectors"]
    saved = {n: sys.modules.pop(n) for n in names if n in sys.modules}
    sys.modules.update(stubs)
    try:
        import collectors
        return collectors
    finally:
        for n in names:
            sys.modules.pop(n, None)
        sys.modules.update(saved)


collectors = load()


class Stop(BaseException):
    """Ends an endless collector loop. Not an Exception, so supervise lets it through."""


def run(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coroutine.close()
    raise AssertionError("coroutine suspended")


def clock(turns, seen):
    async def sleep(seconds):
        seen.append(seconds)
        if len(seen) >= turns:
            raise Stop

    async def to_thread(function, *args):
        return function(*args)

    return types.SimpleNamespace(sleep=sleep, to_thread=to_thread)


class Store:
    def __init__(self, reject=()):
        self.observed, self.recorded, self.reject = [], [], reject

    def observe(self, *args, **kwargs):
        if args[1] in self.reject:
            raise ValueError("made up")
        self.observed.append((args, kwargs))
        return "key:" + args[1]

    def record(self, *args, **kwargs):
        self.recorded.append((args, kwargs))


class Pixel:
    def __init__(self, target=None):
        self.target, self.readings = target, []

    def reading(self, *args):
        self.readings.append(args)


def advert(rssi=-60, name="", packet=None, services=()):
    return types.SimpleNamespace(
        rssi=rssi, tx_power=4, local_name=name, manufacturer_data={1: b""},
        service_uuids=list(services), service_data={},
        platform_data=(types.SimpleNamespace(adv=packet),) if packet else ())


class AddressTests(unittest.TestCase):
    def test_valid_address(self):
        for good in (MAC, MAC.upper()):
            self.assertTrue(collectors.valid_address(good))
        for bad in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF", "02:00:00:00:00:00", MAC + "0",
                    "x" + MAC, MAC[:-3], MAC.replace(":", "-"), MAC[:-1] + "g", ""):
            with self.subTest(bad):
                self.assertFalse(collectors.valid_address(bad))


class AdvertisementTests(unittest.TestCase):
    def setUp(self):
        self.store, self.pixel = Store(), Pixel("key:" + MAC)
        self.collectors = collectors.Collectors(self.store, self.pixel)

    def hear(self, ad, address=MAC, name="Desk speaker"):
        self.collectors.advertisement(types.SimpleNamespace(address=address, name=name), ad)

    def test_stores_original_reading_and_feeds_the_followed_device(self):
        packet = types.SimpleNamespace(bluetooth_address_type=types.SimpleNamespace(name="RANDOM"),
                                       is_connectable=True, primary_phy=1)
        self.hear(advert(packet=packet, services=["made-up-service"]))
        ((args, kwargs),) = self.store.observed
        self.assertEqual(args, ("BLE", MAC, "PC BLE", -60))
        self.assertEqual(kwargs, dict(
            details=dict(tx=4, addressType="Random", connectable=True, phy=1), name="Desk speaker",
            evidence=["Made-up Maker", "made-up-service"], kind="Speaker", reason="Name match"))
        self.assertEqual(self.pixel.readings, [("pc", -60)])
        self.assertEqual(self.collectors.addresses, {"key:" + MAC: MAC})
        self.assertEqual(self.collectors.status["Bluetooth"], "Active BLE")

    def test_advertised_name_wins_and_missing_metadata_is_tolerated(self):
        self.hear(advert(name="Made-up thing", packet=types.SimpleNamespace()), address=OTHER)
        ((_, kwargs),) = self.store.observed
        self.assertEqual((kwargs["name"], kwargs["kind"], kwargs["details"]),
                         ("Made-up thing", None, {"tx": 4}))
        self.assertEqual(self.pixel.readings, [])

    def test_unusable_readings_are_dropped(self):
        for rssi in (0, -127, 21):
            self.hear(advert(rssi))
        self.hear(advert(), address="02:00:00:00:00:00")
        self.assertEqual(self.store.observed, [])
        self.assertEqual(self.collectors.status["Bluetooth"], "Starting")


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.collectors = collectors.Collectors(self.store, Pixel())
        self.slept = []

    def loop(self, coroutine, turns=1):
        with patch.object(collectors, "asyncio", clock(turns, self.slept)):
            with self.assertRaises(Stop):
                run(coroutine)

    def scanner(self, state):
        watcher = types.SimpleNamespace(status=types.SimpleNamespace(name=state))

        class Scanner:
            def __init__(inner, callback, **kwargs):
                self.options = (callback, kwargs)
                inner._backend = types.SimpleNamespace(watcher=watcher)

            async def __aenter__(inner):
                return inner

            async def __aexit__(inner, *args):
                return False

        return patch.object(collectors, "BleakScanner", Scanner)

    def test_bluetooth_listens_actively_and_notices_a_stopped_watcher(self):
        with self.scanner("STARTED"):
            self.loop(self.collectors.bluetooth(), turns=2)
        self.assertEqual(self.options, (self.collectors.advertisement,
                                        dict(scanning_mode="active", service_uuids=None)))
        self.assertEqual(self.collectors.status["Bluetooth"], "Listening")
        for state in ("ABORTED", "STOPPED"):
            with self.subTest(state), self.scanner(state):
                with patch.object(collectors, "asyncio", clock(9, [])):
                    with self.assertRaisesRegex(RuntimeError, "watcher stopped"):
                        run(self.collectors.bluetooth())

    def test_wifi_keeps_receiver_time_and_skips_placeholder_addresses(self):
        row = (bytes.fromhex("00005e00530a"), "made-up", 2412, -40, NOW, b"frame", {"quality": 1})
        skipped = [(mac, *row[1:]) for mac in
                   (bytes(6), bytes([255]) * 6, bytes.fromhex("020000000000"))]
        requests = []

        def sample(request):
            requests.append(request)
            return [row, *skipped], None

        with patch.object(collectors.airwaves, "sample", sample):
            self.loop(self.collectors.wifi(), turns=11)
        self.assertEqual(requests, [True] + [False] * 9 + [True])
        self.assertEqual(len(self.store.observed), 11)
        self.assertEqual(self.store.observed[0], (
            ("Wi-Fi", "00005e00530a", "PC Wi-Fi", -40),
            dict(observed=NOW, sample_id="pc/" + NOW.hex(), name="made-up", mhz=2412,
                 details={"quality": 1}, kind="Access point", reason="Wi-Fi BSSID", remoteId=True)))
        self.assertEqual(self.collectors.status["WiFi"], "Scanning")

    def test_wifi_reports_a_refused_scan(self):
        with patch.object(collectors.airwaves, "sample", lambda request: ([], 5)):
            self.loop(self.collectors.wifi())
        self.assertEqual(self.collectors.status["WiFi"], "Cached · 5")

    def router(self, directory, clients):
        self.requests = []
        pages = {"devices": directory, "lanstatistics": clients}
        test = self

        class Response:
            def __init__(inner, url):
                inner.name = url.rsplit("/", 1)[1][:-3]

            async def __aenter__(inner):
                return inner

            async def __aexit__(inner, *args):
                return False

            def raise_for_status(inner):
                if isinstance(pages[inner.name], Exception):
                    raise pages[inner.name]

            async def text(inner, errors):
                return inner.name

        class Session(Response):
            def __init__(inner, **kwargs):
                test.session = kwargs

            def get(inner, url, **kwargs):
                test.requests.append((url, kwargs))
                return Response(url)

        return (patch.object(collectors, "ClientSession", Session),
                patch.object(collectors, "ClientTimeout", lambda total: total),
                patch.object(collectors.gateway, "directory", lambda text: pages["devices"]),
                patch.object(collectors.gateway, "associations", lambda text: pages["lanstatistics"]))

    def poll(self, directory, clients):
        a, b, c, d = self.router(directory, clients)
        with a, b, c, d:
            self.loop(self.collectors.network())

    def test_network_merges_the_two_tables(self):
        wired, asleep, off = ("00:00:5e:00:53:0c", "00:00:5e:00:53:0d", "00:00:5e:00:53:0e")
        self.poll(
            {MAC: dict(ip="192.0.2.10", name="Desk printer", link="Wi-Fi", online=True,
                       connection="Wi-Fi 5 GHz"),
             wired: dict(ip="192.0.2.12", name="", link="Wired", online=True, connection="Ethernet"),
             asleep: dict(ip="192.0.2.13", name="", link="Wi-Fi", online=True),
             off: dict(ip="192.0.2.14", name="", link="Wired", online=False)},
            {MAC: dict(ip="", online=True, band="5 GHz", signal="-41", drops="3", deauth="1"),
             OTHER: dict(ip="192.0.2.11", online=True, band="2.4 GHz", signal="n/a"),
             "02:00:00:00:00:00": dict(ip="192.0.2.15", online=True)})
        rows = {args[1]: (args, kwargs) for args, kwargs in self.store.observed}
        self.assertEqual(sorted(rows), [MAC, OTHER, wired])
        args, kwargs = rows[MAC]
        self.assertEqual(args, ("LAN", MAC, "Gateway", -41))
        self.assertEqual((kwargs["name"], kwargs["kind"], kwargs["link"]),
                         ("Desk printer", "Printer", "5 GHz"))
        self.assertEqual(kwargs["details"], dict(ip="192.0.2.10", connection="Wi-Fi 5 GHz",
                                                 band="5 GHz", drops="3", deauth="1"))
        self.assertIsNone(rows[OTHER][0][3])
        self.assertIsNone(rows[wired][0][3])
        self.assertEqual(rows[wired][1]["link"], "Wired")
        self.assertEqual(self.collectors.status["Gateway"], "Connected")
        self.assertEqual(self.session, dict(timeout=30, trust_env=False))
        self.assertEqual(self.requests, [
            (collectors.gateway.BASE + name + ".ha", dict(allow_redirects=False))
            for name in ("devices", "lanstatistics")])
        self.assertEqual(self.slept, [15])

    def test_network_carries_on_without_the_device_list(self):
        for error in (TimeoutError(), ValueError(), OSError(), collectors.ClientError()):
            with self.subTest(type(error).__name__):
                self.store.observed.clear()
                self.slept.clear()
                self.poll(error, {MAC: dict(ip="192.0.2.10", online=True)})
                self.assertEqual(len(self.store.observed), 1)
                self.assertEqual(self.collectors.status["Gateway"], "Associations only")

    def test_supervise_reports_the_error_type_and_retries(self):
        attempts = []

        async def worker():
            attempts.append(1)
            raise KeyError("made up")

        with self.assertLogs(level="ERROR") as logs:
            self.loop(self.collectors.supervise("WiFi", worker), turns=3)
        self.assertEqual((len(attempts), self.slept, len(logs.records)), (3, [25, 25, 25], 1))
        self.assertIsNotNone(logs.records[0].exc_info)
        self.assertEqual(self.collectors.status["WiFi"], "Retrying · KeyError")

    def logged(self, outcomes):
        """Run the router collector through the outcomes; return the logged error types."""
        a, b, c, d = self.router({}, {})
        remaining = iter(outcomes)

        def associations(text):
            outcome = next(remaining)
            if isinstance(outcome, Exception):
                raise type(outcome)(*outcome.args)  # fresh, as a real failure is
            return {}

        with a, b, c, patch.object(collectors.gateway, "associations", associations):
            with self.assertLogs(level="ERROR") as logs:
                self.loop(self.collectors.supervise("Gateway", self.collectors.network),
                          turns=len(outcomes))
        return [record.exc_info[0] for record in logs.records]

    def test_a_new_kind_of_failure_is_still_logged(self):
        outcomes = [ValueError("made up"), ValueError("made up"), ValueError("other"),
                    KeyError("made up"), ValueError("made up"), KeyError("made up")]
        self.assertEqual(self.logged(outcomes), [ValueError, ValueError, KeyError])

    def test_a_failure_after_recovery_is_logged_again(self):
        fail = ValueError("made up")
        self.assertEqual(self.logged([fail, fail, {}, fail, fail]), [ValueError, ValueError])
        self.assertEqual(self.slept, [25, 25, 15, 25, 25])

    def test_wifi_and_bluetooth_recovery_is_noticed(self):
        calls = []

        def sample(request):
            calls.append(request)
            if len(calls) != 2:
                raise OSError("made up")
            return [], None

        with patch.object(collectors.airwaves, "sample", sample):
            with self.assertLogs(level="ERROR") as logs:
                self.loop(self.collectors.supervise("WiFi", self.collectors.wifi), turns=4)
        self.assertEqual(len(logs.records), 2)

        # Stops at once twice, then runs through one check before it stops again.
        states = iter(["ABORTED", "ABORTED", "STARTED", "ABORTED"])

        class Watcher:
            @property
            def status(inner):
                state = next(states, None)
                if state is None:
                    raise Stop
                return types.SimpleNamespace(name=state)

        class Scanner:
            def __init__(inner, callback, **kwargs):
                inner._backend = types.SimpleNamespace(watcher=Watcher())

            async def __aenter__(inner):
                return inner

            async def __aexit__(inner, *args):
                return False

        with patch.object(collectors, "BleakScanner", Scanner):
            with self.assertLogs(level="ERROR") as logs:
                self.loop(self.collectors.supervise("Bluetooth", self.collectors.bluetooth), turns=99)
        self.assertEqual(len(logs.records), 2)


class CachedReadingTests(unittest.TestCase):
    """A phone repeats cached readings with only a whole-second age to date them."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Inventory(sqlite3.connect(":memory:", isolation_level=None), Path(tmp.name))
        self.addCleanup(self.store.db.close)
        self.radio = collectors.PixelRadio(self.store)

    def ingest(self, seconds, **report):
        clock = types.SimpleNamespace(time=lambda: NOW + seconds, monotonic=lambda: seconds)
        with patch.object(collectors, "time", clock), patch.object(inventory, "time", clock):
            self.radio.ingest(report)

    def rows(self):
        return self.store.db.execute(
            "SELECT stamp,json_extract(reading,'$.signal') FROM measurements ORDER BY seq").fetchall()

    def test_a_repeated_cell_report_is_stored_once_and_left_as_first_stored(self):
        def cell(age, level=-95, serving=True, channel=500):
            return ["LTE", 66, channel, level, age, serving]

        self.ingest(0.9, cells=[cell(5)])
        first = self.rows()
        self.ingest(11.1, cells=[cell(15)])  # the rounded age moved the stamp by a second
        self.ingest(20.9, cells=[cell(26)])  # and the other way
        self.ingest(31.9, cells=[cell(34)])  # two seconds: a late delivery on top of rounding
        self.ingest(100.9, cells=[cell(106)])
        self.assertEqual(self.rows(), first)
        self.ingest(100.9, cells=[cell(106, level=-96), cell(106, serving=False),
                                  cell(106, channel=501), cell(101)])
        self.assertEqual(len(self.rows()), 5)

    def test_a_repeated_access_point_without_a_tick_is_stored_once(self):
        self.ingest(0.9, aps=[[MAC, 2412, -50, 5]])
        first = self.rows()
        self.ingest(11.1, aps=[[MAC, 2412, -50, 15]])
        self.ingest(20.9, aps=[[MAC, 2412, -50, 26]])
        self.ingest(100.9, aps=[[MAC, 2412, -50, 106]])
        self.assertEqual(self.rows(), first)
        self.ingest(100.9, aps=[[MAC, 2412, -51, 106], [OTHER, 2412, -50, 106], [MAC, 2412, -50, 101]])
        self.assertEqual(len(self.rows()), 4)

    def test_access_points_with_a_tick_are_told_apart_by_it(self):
        for tick in (77, 78):
            row = [MAC, 2412, -50, 5, tick, int(NOW * 1000), 3]
            self.ingest(0, aps=[row])
            self.ingest(30, aps=[row])
        self.assertEqual(len(self.rows()), 2)


def nearby(**changes):
    return dict(dict(mac=MAC, rssi=-55, tick="123", time=int(NOW * 1000)), **changes)


class PixelTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(reject=("00:00:5e:00:53:ee",))
        self.radio = collectors.PixelRadio(self.store)

    def ingest(self, **report):
        with patch.object(collectors, "time", types.SimpleNamespace(time=lambda: NOW)):
            self.radio.ingest(report)

    def test_ble_row(self):
        self.ingest(ble=[nearby(name="n" * 90, makers=[1, 2, -1, 65536, "1"],
                                services=["180d", "no spaces", 7], tx=4, legacy=True,
                                phy="1", connectable=False, extra=1)])
        ((args, kwargs),) = self.store.observed
        self.assertEqual(args, ("BLE", MAC, "Pixel BLE", -55))
        self.assertEqual(kwargs, dict(
            observed=NOW, sample_id="nearby/123", name="n" * 80,
            details=dict(tx=4, legacy=True, connectable=False),
            evidence=["Made-up Maker", "Company ID 2", "180d"], kind=None,
            reason="Limited identification data"))

    def test_bad_ble_rows_do_not_stop_good_ones(self):
        bad = ["row", nearby(mac=None), nearby(mac="ff:ff:ff:ff:ff:ff"), nearby(tick=123),
               nearby(tick="1a"), nearby(tick="1" * 21), nearby(rssi=0), nearby(rssi=-127),
               nearby(rssi=21), nearby(rssi=-55.0), nearby(time=1.5), nearby(time=0),
               nearby(time=2**53), nearby(time=int((NOW - 91) * 1000)),
               nearby(time=int((NOW + 6) * 1000)), nearby(makers="1"), nearby(services="180d"),
               nearby(mac="00:00:5e:00:53:ee")]
        self.ingest(ble=[*bad, nearby()])
        self.assertEqual([a[1] for a, _ in self.store.observed], [MAC])

    def test_row_limits(self):
        self.ingest(ble=[nearby()] * 100, aps=[[MAC, 2412, -50, 1]] * 101,
                    cells=[["LTE", 1, 2, -90, 0, True]] * 51)
        self.assertEqual(len(self.store.observed), 96 + 100)
        self.assertEqual(len(self.store.recorded), 50)

    def test_missing_or_wrong_sections(self):
        self.ingest()
        self.ingest(ble={}, aps="", cells=5)
        self.assertEqual((self.store.observed, self.store.recorded), ([], []))

    def test_access_point_row_shapes(self):
        self.ingest(aps=[[MAC, 2412, -50, 10],
                         [MAC, 2412, -51, 10, 77, 1_600_000_000_000, 3],
                         [MAC, 5180, -52, 10, 78, 1_600_000_000_000, 3,
                          "n" * 120, "[ESS]", 2, 6]])
        short, timed, full = self.store.observed
        self.assertEqual(short[0], ("Wi-Fi", MAC, "Pixel Wi-Fi", -50))
        self.assertEqual((short[1]["observed"], short[1]["sample_id"], short[1]["details"]),
                         (int(NOW) - 10, f"pixel/legacy/{int(NOW) - 10}", {}))
        self.assertEqual((timed[1]["observed"], timed[1]["sample_id"]), (1_600_000_000, "pixel/3/77"))
        self.assertEqual((full[1]["name"], full[1]["mhz"], full[1]["details"]["security"],
                          full[1]["details"]["width"]), ("n" * 100, 5180, "Open", 80))

    def test_bad_access_points_do_not_stop_good_ones(self):
        good = [MAC, 2412, -50, 1]
        long = [*good, 1, 1, 1, "made-up", "[ESS]", 0, 1]

        def changed(row, index, value):
            return [*row[:index], value, *row[index + 1:]]

        bad = ["row", good[:3], [*good, 1], changed(good, 0, 5), changed(good, 0, "nope"),
               changed(good, 1, 1999), changed(good, 1, 7201), changed(good, 2, 0),
               changed(good, 2, -127), changed(good, 3, 300), changed(good, 3, -1),
               changed(good, 3, 2**63), changed(good, 2, -50.0), changed(long, 4, "1"),
               changed(long, 7, 1), changed(long, 8, 1), changed(long, 9, "0"),
               changed(long, 10, True), changed(good, 0, "00:00:5e:00:53:ee")]
        self.ingest(aps=[*bad, good])
        self.assertEqual([a[1] for a, _ in self.store.observed], [MAC])

    def test_cells(self):
        good = ["NR", 41, 500000, -95, 5, 0]
        bad = ["row", good[:5], ["5G", *good[1:]], ["NR", "41", *good[2:]],
               ["NR", 41, 2**32, -95, 5, 0], ["NR", 41, 1, -95, -1, 0], ["NR", 41, 1, -95, 301, 0]]
        self.ingest(cells=[*bad, good])
        name = "NR · Band 41 · Ch 500000"
        self.assertEqual(self.store.recorded, [((name,), dict(
            protocol="Cell", source="Pixel cell", signal=-95, name=name, observed=int(NOW) - 5,
            sample_id=f"{int(NOW) - 5}/-95/False", serving=False))])


class StorageRateTests(unittest.TestCase):
    def test_every_advertisement_reaches_the_guide_but_not_the_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Inventory(sqlite3.connect(":memory:", isolation_level=None), Path(tmp))
            self.addCleanup(store.db.close)
            pixel = Pixel()
            listener = collectors.Collectors(store, pixel)
            device = types.SimpleNamespace(address=MAC, name="")
            tick = [100.0]
            clock = types.SimpleNamespace(time=lambda: NOW + tick[0], monotonic=lambda: tick[0])
            with patch.object(inventory, "time", clock):
                listener.advertisement(device, advert(-60))
                (pixel.target,) = listener.addresses
                for rssi in (-61, -62, -63):
                    tick[0] += 0.3
                    listener.advertisement(device, advert(rssi))
            self.assertEqual(pixel.readings, [("pc", -61), ("pc", -62), ("pc", -63)])
            self.assertEqual(store.db.execute("SELECT count(*) FROM measurements").fetchone(), (1,))
            (source,) = store.inventory()[0]["members"][0]["sources"]
            self.assertEqual((source["signal"], source["count"]), (-63, 1))


if __name__ == "__main__":
    unittest.main()
