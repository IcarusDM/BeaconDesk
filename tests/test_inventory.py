import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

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
