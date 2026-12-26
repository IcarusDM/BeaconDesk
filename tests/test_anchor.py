"""The map's POST /api/anchor handler, run from monitor.py's source with made-up positions."""

import ast
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import atlas

ROOT = Path(__file__).resolve().parents[1]


class BadRequest(Exception):
    def __init__(self, **kwargs):
        super().__init__("bad request")


class PlaceTests(unittest.TestCase):
    """The check never imports monitor.py, so compile the one handler on its own."""

    def post(self, payload):
        source = (ROOT / "monitor.py").read_text(encoding="utf-8")
        node = next(n for n in ast.walk(ast.parse(source))
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "place")

        async def body():
            return payload

        def run(path):
            pixel = SimpleNamespace(home=None)
            names = dict(
                atlas=atlas, json=json, anchor_file=path, pixel=pixel, found={},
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
            return run(Path(tmp) / "anchor.json")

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
