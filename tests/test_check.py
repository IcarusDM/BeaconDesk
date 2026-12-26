"""check.py must keep tests away from files outside its scratch folder."""
import os
import unittest
from pathlib import Path


class GuardTests(unittest.TestCase):
    def test_files_outside_scratch_are_unreachable(self):
        outside = Path.cwd().resolve().parent / "bd-check-outside-probe"
        for call in (lambda: open(outside), lambda: open(outside, "w"),
                     lambda: os.listdir(outside.parent), lambda: os.mkdir(outside)):
            with self.assertRaisesRegex(RuntimeError, "outside"):
                call()

    def test_scratch_and_standard_library_still_work(self):
        probe = Path("inside-probe")
        probe.write_text("synthetic", encoding="ascii")
        self.assertEqual(probe.read_text(encoding="ascii"), "synthetic")
        probe.unlink()
        with open(os.__file__, "rb") as library:
            self.assertTrue(library.read(1))


if __name__ == "__main__":
    unittest.main()
