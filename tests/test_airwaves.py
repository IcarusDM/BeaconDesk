"""Native Wi-Fi decoding against a fake wlanapi built in memory. No radio is used."""
import ctypes as c
import types
import unittest
from unittest.mock import patch

import airwaves

NOW = 1_700_000_000.0
BSSID = bytes.fromhex("00005e00530a")


def filetime(seconds):
    return int((seconds + 11644473600) * 10000000)


def element(tag, data):
    return bytes([tag, len(data)]) + data


RID = element(221, bytes.fromhex("fa0bbc0d") + b"made-up")


def entry(name=b"made-up", level=-50, mhz=2412, when=NOW - 1, fields=b"", size=None,
          length=None, offset=None):
    return dict(name=name, level=level, mhz=mhz, when=when, fields=fields, size=size,
                length=length, offset=offset)


def bss_list(entries, count=None, total=None):
    base = 8 + len(entries) * c.sizeof(airwaves.BSS)
    used = base + sum(len(e["fields"]) for e in entries)
    buffer = c.create_string_buffer(used)
    header = (c.c_uint32 * 2).from_buffer(buffer)
    header[0] = used if total is None else total
    header[1] = len(entries) if count is None else count
    pos = base
    for n, e in enumerate(entries):
        start = 8 + n * c.sizeof(airwaves.BSS)
        bss = airwaves.BSS.from_buffer(buffer, start)
        bss.ssid.size = len(e["name"]) if e["size"] is None else e["size"]
        c.memmove(bss.ssid.value, e["name"], min(len(e["name"]), 32))
        c.memmove(bss.bssid, BSSID, 6)
        bss.level, bss.frequency, bss.received = e["level"], e["mhz"] * 1000, filetime(e["when"])
        bss.offset = pos - start if e["offset"] is None else e["offset"]
        bss.length = len(e["fields"]) if e["length"] is None else e["length"]
        c.memmove(c.addressof(buffer) + pos, e["fields"], len(e["fields"]))
        pos += len(e["fields"])
    return buffer


class FakeWlan:
    def __init__(self, *lists, states=None, fail=None, adapters=None):
        self.lists = list(lists)
        self.served = []  # keeps each buffer alive while sample() reads it
        states = [1] * len(lists) if states is None else states
        self.listing = c.create_string_buffer(8 + c.sizeof(airwaves.Interface) * max(len(states), 1))
        c.c_uint32.from_buffer(self.listing).value = len(states) if adapters is None else adapters
        for i, state in enumerate(states):
            airwaves.Interface.from_buffer(self.listing, 8 + c.sizeof(airwaves.Interface) * i).state = state
        self.calls, self.freed = [], []

        def function(name, action=None):
            def call(*args):
                self.calls.append(name)
                if name == fail:
                    return 5
                return action(*args) if action else 0
            setattr(self, name, call)

        def enumerate_(handle, reserved, out):
            out._obj.value = c.addressof(self.listing)
            return 0

        def get(handle, adapter, ssid, kind, secured, reserved, out):
            self.served.append(self.lists.pop(0))
            out._obj.value = c.addressof(self.served[-1])
            return 0

        function("WlanOpenHandle")
        function("WlanEnumInterfaces", enumerate_)
        function("WlanScan", lambda *args: 7)
        function("WlanGetNetworkBssList", get)
        function("WlanFreeMemory", lambda pointer: self.freed.append(pointer.value))
        function("WlanCloseHandle")


class SampleTests(unittest.TestCase):
    def sample(self, dll, request=False):
        clock = types.SimpleNamespace(time=lambda: NOW)
        with patch.object(c, "WinDLL", lambda name: dll), patch.object(airwaves, "time", clock):
            return airwaves.sample(request)

    def test_decodes_one_access_point(self):
        fields = element(61, bytes([1, 4])) + RID
        dll = FakeWlan(bss_list([entry(name=b"made\xffup", mhz=5180, fields=fields)]))
        rows, scan = self.sample(dll)
        self.assertIsNone(scan)
        ((mac, name, mhz, dbm, stamp, frame, info),) = rows
        self.assertEqual((mac, name, mhz, dbm, frame), (BSSID, "made\ufffdup", 5180, -50, b"made-up"))
        self.assertAlmostEqual(stamp, NOW - 1, places=3)
        self.assertEqual(info["width"], 40)
        self.assertNotIn("WlanScan", dll.calls)
        self.assertEqual(len(dll.freed), 2)
        self.assertEqual(dll.calls[-1], "WlanCloseHandle")

    def test_requested_scan_reports_its_code(self):
        rows, scan = self.sample(FakeWlan(bss_list([entry()])), request=True)
        self.assertEqual((len(rows), scan), (1, 7))

    def test_stale_future_and_implausible_entries_are_skipped(self):
        bad = [entry(level=0), entry(level=-127), entry(when=NOW - 300), entry(when=NOW + 2),
               entry(size=33)]
        rows, _ = self.sample(FakeWlan(bss_list([*bad, entry(level=-126), entry(level=-1)])))
        self.assertEqual([r[3] for r in rows], [-126, -1])

    def test_elements_outside_the_entry_are_not_read(self):
        for name, bad in (("past the buffer", dict(length=len(RID) + 1)),
                          ("inside the header", dict(offset=4)),
                          ("too long", dict(length=4097)), ("empty", dict(length=0))):
            with self.subTest(name):
                rows, _ = self.sample(FakeWlan(bss_list([entry(fields=RID, **bad)])))
                self.assertEqual(rows[0][5], b"")

    def test_offset_into_the_entry_header_is_not_read(self):
        # A valid element planted in the header must still be ignored.
        start = airwaves.BSS.rateSet.offset
        buffer = bss_list([entry(offset=start, length=len(RID))])
        c.memmove(c.addressof(buffer) + 8 + start, RID, len(RID))
        rows, _ = self.sample(FakeWlan(buffer))
        self.assertEqual(rows[0][5], b"")

    def test_element_block_limit_is_4096_bytes(self):
        # Both blocks fit in the buffer, so only the limit separates them.
        for size, frame in ((4096, b"made-up"), (4097, b"")):
            with self.subTest(size=size):
                fields = RID + bytes(size - len(RID))
                rows, _ = self.sample(FakeWlan(bss_list([entry(fields=fields)])))
                self.assertEqual(rows[0][5], frame)

    def test_truncated_element_stops_parsing(self):
        rows, _ = self.sample(FakeWlan(bss_list([entry(fields=RID[:-1])])))
        self.assertEqual(rows[0][5], b"")

    def test_idle_adapter_is_skipped(self):
        dll = FakeWlan(bss_list([entry()]), states=[0, 1])
        rows, _ = self.sample(dll, request=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(dll.calls.count("WlanScan"), 1)

    def test_invalid_result_sizes_are_refused_and_freed(self):
        for name, buffer in (("short", bss_list([entry()], total=8)),
                             ("too many", bss_list([], count=8193, total=2**32 - 1))):
            with self.subTest(name):
                dll = FakeWlan(buffer)
                with self.assertRaisesRegex(RuntimeError, "Invalid Wi-Fi results"):
                    self.sample(dll)
                self.assertEqual(len(dll.freed), 2)
                self.assertEqual(dll.calls[-1], "WlanCloseHandle")

    def test_failures_close_the_handle(self):
        for name, dll, error in (("enumerate", FakeWlan(fail="WlanEnumInterfaces"), OSError),
                                 ("list", FakeWlan(bss_list([]), fail="WlanGetNetworkBssList"), OSError),
                                 ("no adapter", FakeWlan(), RuntimeError)):
            with self.subTest(name):
                with self.assertRaises(error):
                    self.sample(dll)
                self.assertEqual(dll.calls[-1], "WlanCloseHandle")
        dll = FakeWlan(fail="WlanOpenHandle")
        with self.assertRaises(OSError):
            self.sample(dll)
        self.assertEqual(dll.calls, ["WlanOpenHandle"])


class ChannelTests(unittest.TestCase):
    def test_channels(self):
        for mhz, channel in ((2412, 1), (2472, 13), (2484, 14), (5000, 0), (5180, 36), (5925, 185),
                             (5935, 2), (5955, 1), (7115, 233), (2413, None), (2477, None),
                             (5930, None), (7120, None), (900, None)):
            with self.subTest(mhz=mhz):
                self.assertEqual(airwaves.channel(mhz), channel)


if __name__ == "__main__":
    unittest.main()
