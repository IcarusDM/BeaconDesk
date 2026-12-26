"""check.py must keep tests away from files outside its scratch folder."""
import _winapi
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


if __name__ == "__main__":
    unittest.main()
