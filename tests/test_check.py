"""check.py must keep tests away from files outside its scratch folder."""
import _ctypes
import _winapi
import ctypes
import os
import shutil
import unittest
from pathlib import Path


class GuardTests(unittest.TestCase):
    def test_files_outside_scratch_are_unreachable(self):
        outside = Path.cwd().resolve().parent / "bd-check-outside-probe"
        for call in (lambda: open(outside), lambda: open(outside, "w"),
                     lambda: os.listdir(outside.parent), lambda: os.mkdir(outside)):
            with self.assertRaisesRegex(RuntimeError, "outside"):
                call()

    def test_copies_times_and_processes_are_guarded(self):
        outside = str(Path.cwd().resolve().parent / "bd-check-outside-probe")
        # copy2 reaches Windows through CopyFile2, which opens no Python file.
        for call in (lambda: _winapi.CopyFile2(outside, "copied", 0),
                     lambda: shutil.copy2(os.__file__, outside),
                     lambda: os.utime(outside)):
            with self.assertRaisesRegex(RuntimeError, "outside"):
                call()
        with self.assertRaisesRegex(RuntimeError, "External"):
            os.spawnv(os.P_WAIT, outside, ["probe"])

    def test_scratch_and_standard_library_still_work(self):
        probe = Path("inside-probe")
        probe.write_text("synthetic", encoding="ascii")
        self.assertEqual(probe.read_text(encoding="ascii"), "synthetic")
        probe.unlink()
        with open(os.__file__, "rb") as library:
            self.assertTrue(library.read(1))

    def test_the_native_wifi_library_cannot_be_loaded(self):
        # Only loads are attempted. No wlanapi function is ever looked up or called.
        full = os.path.join(os.environ["SYSTEMROOT"], "System32", "wlanapi.dll")
        names = ("wlanapi.dll", "wlanapi", "WlanAPI.DLL", "wlanapi.dll.", "wlanapi.dll. .",
                 "wlanapi.dll ", full, full[:-4], full.replace(os.sep, "/"),
                 "\\\\?\\" + full, full + "::$DATA", "C:wlanapi.dll")
        for name in names:
            for load in (ctypes.WinDLL, ctypes.CDLL, _ctypes.LoadLibrary):
                with self.subTest(name=name, load=load.__name__):
                    with self.assertRaisesRegex(RuntimeError, "wlanapi"):
                        load(name)

    def test_other_libraries_still_load(self):
        for name in ("kernel32", "kernel32.dll", "iphlpapi.dll"):
            self.assertTrue(ctypes.WinDLL(name)._handle)


if __name__ == "__main__":
    unittest.main()
