"""Which automatic Windows fix the PC anchor holds, with made-up positions."""

import ast
import asyncio
import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import atlas
import server

ROOT = Path(__file__).resolve().parents[1]
LAT, LON = 40.0, -88.0


def fix(north=0, accuracy=30):
    """A made-up automatic fix this many metres north of the starting point."""
    return dict(lat=LAT + north / 6371000 * 180 / math.pi, lon=LON, accuracy=float(accuracy), auto=True)


class SettleTests(unittest.TestCase):
    def test_first_fix_is_taken(self):
        new = fix(accuracy=900)
        self.assertEqual(new, server.settle(None, new))

    def test_small_move_keeps_the_same_coordinates(self):
        held = fix()
        for new in (fix(20), fix(-20), fix(34, accuracy=4 + 15), fix(34, accuracy=60)):
            with self.subTest(new=new):
                self.assertIs(held, server.settle(held, new))

    def test_real_move_replaces_them(self):
        held = fix()
        for new in (fix(300), fix(-800), fix(40), fix(300, accuracy=200)):
            with self.subTest(new=new):
                self.assertEqual(new, server.settle(held, new))

    def test_move_inside_the_new_error_is_not_a_move(self):
        held = fix()
        self.assertIs(held, server.settle(held, fix(150, accuracy=200)))

    def test_much_better_accuracy_is_taken(self):
        for held, new in (
            (fix(accuracy=30), fix(5, accuracy=14)),   # under half
            (fix(accuracy=200), fix(20, accuracy=90)),  # under half, both rough
            (fix(accuracy=40), fix(10, accuracy=35)),  # good enough for the phone
        ):
            with self.subTest(held=held, new=new):
                self.assertEqual(new, server.settle(held, new))

    def test_slightly_better_accuracy_is_not(self):
        for held, new in (
            (fix(accuracy=30), fix(5, accuracy=15)),   # exactly half
            (fix(accuracy=60), fix(10, accuracy=36)),  # still too rough for the phone
            (fix(accuracy=34), fix(10, accuracy=20)),  # held was already good
        ):
            with self.subTest(held=held, new=new):
                self.assertIs(held, server.settle(held, new))

    def test_rough_fix_near_a_good_one_is_ignored(self):
        held = fix(accuracy=10)
        self.assertIs(held, server.settle(held, fix(500, accuracy=3000)))
        self.assertIs(held, server.settle(held, fix(20, accuracy=80)))

    def test_drift_in_small_steps_does_not_creep(self):
        first = held = fix()
        for north in (10, 20, 30):
            held = server.settle(held, fix(north))
            self.assertIs(first, held)
        self.assertEqual(fix(40), server.settle(held, fix(40)))


class ParseTests(unittest.TestCase):
    def test_huge_number_is_not_a_fix(self):
        huge = 10 ** 400
        for field in ("lat", "lon", "accuracy"):
            with self.subTest(field=field):
                found = dict(lat=LAT, lon=LON, accuracy=30)
                found[field] = huge
                self.assertIsNone(server.parse_location(json.dumps(found)))


def windows_run(data):
    """A subprocess.run that starts nothing and hands back data as Windows Python would."""
    def run(command, **options):
        stdout = data
        if any(options.get(name) for name in ("text", "universal_newlines", "encoding", "errors")):
            # Made-up code page: 0x81 is undefined in cp1252. On Windows a decoding error
            # ends subprocess's reader thread, so run() returns with stdout None.
            try:
                stdout = data.decode(options.get("encoding") or "cp1252", options.get("errors") or "strict")
            except UnicodeDecodeError:
                stdout = None
        return subprocess.CompletedProcess(command, 0, stdout, None)
    return run


class OutputTests(unittest.TestCase):
    def test_undecodable_byte_keeps_the_addresses(self):
        listing = (b'"AA-BB-CC-00-11-22","\\Device\\Made-up \x81"\r\n'
                   b'"AA-BB-CC-00-11-33","x"\r\n')

        async def to_thread(function, *args):
            return function(*args)

        with mock.patch.object(server.subprocess, "run", windows_run(listing)), \
                mock.patch.object(server, "asyncio", SimpleNamespace(to_thread=to_thread)):
            # An event loop needs sockets, which the check forbids. Nothing here ever waits.
            with self.assertRaises(StopIteration) as done:
                server.addresses().send(None)
        self.assertEqual({"AA:BB:CC:00:11:22", "AA:BB:CC:00:11:33"}, done.exception.value)

    def test_missing_output_is_empty_text(self):
        lost = subprocess.CompletedProcess([], 0, None, None)
        with mock.patch.object(server.subprocess, "run", return_value=lost):
            self.assertEqual("", server._run(["made-up"]))


class Done(Exception):
    pass


class LocateTests(unittest.TestCase):
    """The check never imports monitor.py, so compile the one function on its own."""

    def run_locate(self, fixes, placed=None):
        source = (ROOT / "monitor.py").read_text(encoding="utf-8")
        node = next(n for n in ast.walk(ast.parse(source))
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "locate")
        pending = list(fixes)
        homes = []

        async def addresses():
            return set()

        async def location():
            return pending.pop(0)

        async def sleep(seconds):
            homes.append(pixel.home)
            if not pending:
                raise Done

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "anchor.json"
            if placed:
                path.write_text(json.dumps(placed), encoding="utf-8")
            pixel = SimpleNamespace(home=atlas.read_anchor(path))
            found = {}
            names = dict(
                atlas=atlas, anchor_file=path, pixel=pixel, found=found, own=set(),
                map_lock=asyncio.Lock(), map_cache={},
                server=SimpleNamespace(addresses=addresses, location=location, settle=server.settle,
                                       anchor_or_none=server.anchor_or_none),
                asyncio=SimpleNamespace(sleep=sleep),
            )
            exec(compile(ast.Module(body=[node], type_ignores=[]), "monitor.py", "exec"), names)
            # An event loop needs sockets, which the check forbids. Nothing here ever waits.
            with self.assertRaises(Done):
                names["locate"]().send(None)
        return homes, found.get("spot")

    def test_jitter_keeps_home_and_a_real_move_changes_it(self):
        # None is a Windows request that gave no fix.
        homes, spot = self.run_locate([fix(), fix(20), None, fix(-20), fix(300)])
        self.assertEqual([fix()] * 4 + [fix(300)], homes)
        self.assertEqual(fix(300), spot)

    def test_placed_point_wins_and_the_held_fix_is_still_settled(self):
        placed = dict(lat=41.0, lon=-87.0)
        homes, spot = self.run_locate([fix(), fix(20)], placed)
        self.assertEqual([placed, placed], homes)
        # The "clear" path in place() returns to this one.
        self.assertEqual(fix(), spot)


if __name__ == "__main__":
    unittest.main()
