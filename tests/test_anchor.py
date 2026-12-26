"""The map's POST /api/anchor handler, run from monitor.py's source with made-up positions."""

import ast
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import atlas
import server

ROOT = Path(__file__).resolve().parents[1]


class BadRequest(Exception):
    def __init__(self, **kwargs):
        super().__init__("bad request")


class PlaceTests(unittest.TestCase):
    """The check never imports monitor.py, so compile the one handler on its own."""

    def post(self, payload, found=None, saved=None):
        source = (ROOT / "monitor.py").read_text(encoding="utf-8")
        node = next(n for n in ast.walk(ast.parse(source))
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "place")

        async def body():
            return payload

        def run(path):
            pixel = SimpleNamespace(home=None)
            names = dict(
                atlas=atlas, server=server, json=json, anchor_file=path, pixel=pixel,
                found={} if found is None else {"spot": found},
                map_lock=asyncio.Lock(), map_cache={7: "stale"},
                web=SimpleNamespace(HTTPBadRequest=BadRequest, json_response=lambda data: data),
            )
            exec(compile(ast.Module(body=[node], type_ignores=[]), "monitor.py", "exec"), names)
            # An event loop needs sockets, which the check forbids. Nothing here ever waits.
            try:
                names["place"](SimpleNamespace(json=body)).send(None)
            except StopIteration:
                return pixel.home, atlas.read_anchor(path), names["map_cache"]
            raise AssertionError("the handler waited")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "anchor.json"
            if saved:
                path.write_text(json.dumps(saved), encoding="utf-8")
            return run(path)

    def test_clear_returns_to_the_windows_fix_and_removes_the_saved_point(self):
        fix = dict(lat=40.0, lon=-88.0, accuracy=20.0, auto=True)
        saved = dict(lat=41.0, lon=-87.0)
        for found in (fix, None):
            with self.subTest(found=found):
                home, stored, cache = self.post(dict(clear=True), found=found, saved=saved)
                self.assertEqual(found, home)
                self.assertIsNone(stored)
                self.assertEqual({}, cache)

    def test_click_accuracy_reaches_the_stored_anchor(self):
        for accuracy in (4, 60):
            with self.subTest(accuracy=accuracy):
                home, stored, cache = self.post(dict(lat=40, lon=-88, accuracy=accuracy))
                self.assertEqual(accuracy, home.get("accuracy"))
                self.assertEqual(home, stored)
                self.assertEqual({}, cache)

    def test_click_without_accuracy_is_still_accepted(self):
        home, stored, _ = self.post(dict(lat=40, lon=-88))
        self.assertEqual(dict(lat=40.0, lon=-88.0), home)
        self.assertEqual(home, stored)

    def test_bad_click_is_a_bad_request(self):
        for bad in ([], {}, dict(lat=91, lon=-88), dict(lat=40, lon=-88, accuracy=-1)):
            with self.subTest(bad=bad), self.assertRaises(BadRequest):
                self.post(bad)

    def test_huge_number_is_a_bad_request(self):
        huge = 10**400
        for bad in (dict(lat=40, lon=-88, accuracy=huge), dict(lat=huge, lon=-88),
                    dict(lat=40, lon=huge, accuracy=4)):
            with self.subTest(bad=sorted(k for k in bad if bad[k] == huge)), self.assertRaises(BadRequest):
                self.post(bad)


class StoredAndPhoneTests(unittest.TestCase):
    """The other two ways a number reaches the anchor: anchor.json and the phone."""

    def startup(self, saved):
        source = (ROOT / "monitor.py").read_text(encoding="utf-8")
        node = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Assign)
                    and ast.unparse(n.targets[0]) == "pixel.home" and "anchor_file" in ast.unparse(n.value))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "anchor.json"
            path.write_text(json.dumps(saved), encoding="utf-8")
            pixel = SimpleNamespace(home="unset")
            names = dict(atlas=atlas, server=server, anchor_file=path, pixel=pixel)
            exec(compile(ast.Module(body=[node], type_ignores=[]), "monitor.py", "exec"), names)
            return pixel.home

    def test_huge_number_in_anchor_json_does_not_stop_startup(self):
        huge = 10**400
        for saved in (dict(lat=huge, lon=-88), dict(lat=40, lon=-88, accuracy=huge, clicked=True),
                      dict(lat=40, lon=huge, accuracy=9)):
            with self.subTest(saved=sorted(k for k in saved if saved[k] == huge)):
                self.assertIsNone(self.startup(saved))
        self.assertEqual(dict(lat=40.0, lon=-88.0), self.startup(dict(lat=40, lon=-88)))

    def test_huge_number_from_the_phone_is_not_placed(self):
        source = (ROOT / "monitor.py").read_text(encoding="utf-8")
        node = next(n for n in ast.walk(ast.parse(source))
                    if isinstance(n, ast.FunctionDef) and n.name == "measured")
        for field in ("lat", "lon", "accuracy"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "anchor.json"
                pixel = SimpleNamespace(home=None)
                names = dict(atlas=atlas, server=server, json=json, anchor_file=path,
                             pixel=pixel, map_cache={})
                exec(compile(ast.Module(body=[node], type_ignores=[]), "monitor.py", "exec"), names)
                self.assertFalse(names["measured"](dict(dict(lat=40, lon=-88, accuracy=9), **{field: 10**400})))
                self.assertIsNone(pixel.home)
                self.assertFalse(path.exists())
