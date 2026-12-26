import sqlite3
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import inventory
import library
from inventory import Inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.reopen()
        self.addCleanup(lambda: self.store.db.close())
        self.now = time.time()

    def reopen(self):
        self.store = Inventory(
            sqlite3.connect(self.root / "history.db", isolation_level=None), self.root
        )

    def test_cached_scans_and_delayed_reports(self):
        observe = self.store.observe
        key = observe("Wi-Fi", "12:34:56:78:90:AB", "PC Wi-Fi", -45, observed=self.now, sample_id="pc/1")
        observe("Wi-Fi", "1234567890ab", "PC Wi-Fi", -66, sample_id="pc/1")
        observe("Wi-Fi", "1234567890ab", "PC Wi-Fi", -80, observed=self.now - 10, sample_id="pc/0")
        observe("Wi-Fi", "12-34-56-78-90-ab", "Pixel Wi-Fi", -72, sample_id="pixel/1")
        self.store.db.close()
        self.reopen()
        (group,) = self.store.inventory()
        (member,) = group["members"]
        self.assertEqual(key, member["id"])
        self.assertEqual(
            {"PC Wi-Fi": (2, -45), "Pixel Wi-Fi": (1, -72)},
            {s["source"]: (s["count"], s["signal"]) for s in member["sources"]},
        )
        rows = self.store.history(key, "PC Wi-Fi", 2**63 - 1)
        self.assertEqual(2, len(rows))
        self.assertEqual(rows[1:], self.store.history(key, "PC Wi-Fi", rows[0]["seq"]))

    def test_same_name_and_cross_protocol_need_explicit_link(self):
        def add(protocol, address):
            return self.store.observe(protocol, address, "PC " + protocol, -60, name="Same")

        a = add("BLE", "aabbcc112233")
        b = add("BLE", "aabbcc112234")
        c = add("Wi-Fi", "aabbcc112233")
        self.assertEqual(3, len(self.store.inventory()))
        self.store.edit("label", a, "Desk speaker")
        self.store.edit("link", c, a)
        add("Wi-Fi", "aabbcc112233")
        self.assertEqual(2, len(self.store.inventory()))
        self.store.edit("split", c, "")
        self.assertEqual(3, len(self.store.inventory()))
        self.assertEqual(2, len(self.store.history(c, "PC Wi-Fi", 2**63 - 1)))
        self.assertEqual([a], [g["members"][0]["id"] for g in self.store.inventory() if g["label"]])
        self.assertNotEqual(a, b)

    def test_unusable_reports_never_create_devices(self):
        with self.assertRaises(ValueError):
            self.store.observe("BLE", "00:00:00:00:00:00", "PC BLE", -32)
        self.store.observe("BLE", "123456abcd00", "PC BLE", 0)
        self.store.observe("Wi-Fi", "123456abcd00", "PC Wi-Fi", -55, observed=self.now + 600)
        self.assertEqual([], self.store.inventory())

    def test_pixel_selection_and_replay(self):
        key = self.store.observe("BLE", "123456abcd00", "PC BLE", -53)
        for _ in range(2):
            self.store.record(key, source="Pixel BLE", signal=-65, sample_id="ble/selection/120")
        (device,) = self.store.inventory()
        self.assertEqual(2, len(device["members"][0]["sources"]))
        self.assertEqual(1, len(self.store.history(key, "Pixel BLE", 2**63 - 1)))

    def test_evidence_stays_with_the_receiver_and_latest_observation(self):
        key = self.store.observe(
            "Wi-Fi",
            "12-34-56-78-90-AB",
            "PC Wi-Fi",
            -43,
            observed=self.now,
            details={"security": "WPA3"},
            sample_id="pc/310",
        )
        self.store.observe(
            "Wi-Fi",
            "1234567890ab",
            "Pixel Wi-Fi",
            -76,
            observed=self.now - 2,
            details={"security": "WPA2"},
            sample_id="pixel/771",
        )
        self.store.observe(
            "Wi-Fi",
            "1234567890ab",
            "PC Wi-Fi",
            -88,
            observed=self.now - 5,
            details={"security": "Unknown"},
            sample_id="pc/109",
        )
        member = self.store.inventory()[0]["members"][0]
        sources = {r["source"]: r["details"] for r in member["sources"]}
        self.assertEqual("WPA3", sources["PC Wi-Fi"]["security"])
        self.assertEqual("WPA2", sources["Pixel Wi-Fi"]["security"])
        self.assertEqual({"12:34:56:78:90:AB"}, {d["mac"] for d in sources.values()})
        self.assertEqual(key, member["id"])

    def test_platform_placeholder_is_never_a_shared_radio(self):
        with self.assertRaises(ValueError):
            self.store.observe("Wi-Fi", "02:00:00:00:00:00", "Pixel Wi-Fi", -33)
        self.assertFalse(self.store.inventory())

    def test_manual_group_still_contains_two_distinct_radios(self):
        a = self.store.observe("BLE", "aa:bb:cc:11:22:33", "PC BLE", -48)
        b = self.store.observe("BLE", "aa:bb:cc:11:22:34", "Pixel BLE", -68)
        self.store.edit("link", a, b)
        (group,) = self.store.inventory()
        self.assertEqual(2, len(group["members"]))
        self.assertTrue(all(len(m["sources"]) == 1 for m in group["members"]))

    def test_invalid_time_and_duplicates_cannot_override_details(self):
        options = dict(observed=self.now, sample_id="scan/id")
        for security in ("WPA3", "Open"):
            self.store.observe(
                "Wi-Fi", "aa:bb:dd:00:00:01", "PC Wi-Fi", -62, details={"security": security}, **options
            )
        row = self.store.inventory()[0]["members"][0]["sources"][0]
        self.assertEqual("WPA3", row["details"]["security"])
        self.assertEqual(1, row["count"])


class StorageRateTests(unittest.TestCase):
    """PC Bluetooth history rows are limited per device; current state is not."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Inventory(sqlite3.connect(":memory:", isolation_level=None), Path(tmp.name))
        self.addCleanup(self.store.db.close)
        self.wall, self.tick = 1_700_000_000.0, 500.0
        clock = types.SimpleNamespace(time=lambda: self.wall, monotonic=lambda: self.tick)
        patcher = patch.object(inventory, "time", clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hear(self, seconds, signal, address="00005e00530a", source="PC BLE", **fields):
        self.wall += seconds
        self.tick += seconds
        return self.store.observe("BLE", address, source, signal, **fields)

    def stored(self, key, source="PC BLE"):
        rows = self.store.history(key, source, 2**63 - 1)
        return [row["signal"] for row in reversed(rows)]

    def counts(self, key):
        (samples,) = self.store.db.execute(
            "SELECT samples FROM device_counts WHERE device=?", (key,)).fetchone()
        (member,) = [m for g in self.store.inventory() for m in g["members"] if m["id"] == key]
        return samples, member["sources"][0]["count"]

    def test_one_stored_reading_per_device_every_two_seconds(self):
        a = self.hear(0, -50)
        b = self.hear(0.5, -80, address="00005e00530b")
        self.hear(0.5, -51)
        self.hear(0.75, -52)
        self.hear(0.25, -53)  # two seconds after the first stored one
        self.hear(0.25, -81, address="00005e00530b")
        self.hear(0.25, -82, address="00005e00530b")  # two seconds for the other device
        self.hear(1, -54)
        self.assertEqual(self.stored(a), [-50, -53])
        self.assertEqual(self.stored(b), [-80, -82])
        self.assertEqual(self.counts(a), (2, 2))
        self.assertEqual(self.counts(b), (2, 2))

    def test_current_state_follows_every_advertisement(self):
        key = self.hear(0, -50, details={"tx": 1})
        self.hear(1, -60, details={"tx": 2}, name="Made-up lamp", kind="Light",
                  reason="Name match", evidence=["Made-up Maker"])
        (group,) = self.store.inventory()
        (member,) = group["members"]
        (source,) = member["sources"]
        self.assertEqual((member["last"], source["last"], source["signal"], source["count"]),
                         (self.wall, self.wall, -60, 1))
        self.assertEqual((member["name"], member["kind"], member["evidence"], source["details"]["tx"]),
                         ("Made-up lamp", "Light", ["Made-up Maker"], 2))
        self.assertEqual(self.stored(key), [-50])

    def test_a_wall_clock_change_does_not_stall_storage(self):
        key = self.hear(0, -50)
        self.wall -= 3600
        self.hear(2, -51)
        self.assertEqual(sorted(self.stored(key)), [-51, -50])

    def test_a_failed_write_does_not_count_as_stored(self):
        failure = sqlite3.OperationalError("made up disk error")
        with patch.object(library.Library, "record", side_effect=failure):
            with self.assertRaises(sqlite3.OperationalError):
                self.hear(0, -50)
        key = self.hear(0.1, -51)
        self.assertEqual(self.stored(key), [-51])

    def test_other_sources_are_not_limited(self):
        key = self.hear(0, -50)
        self.hear(0, -60, source="Pixel BLE", sample_id="nearby/1")
        self.hear(0.1, -61, source="Pixel BLE", sample_id="nearby/2")
        self.assertEqual(self.stored(key, "Pixel BLE"), [-60, -61])
        for source in ("PC Wi-Fi", "Gateway"):
            for signal in (-40, -41):
                self.hear(0.1, signal, source=source)
            self.assertEqual(self.stored(key, source), [-40, -41])
