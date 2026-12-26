"""Who may ask for map tiles. Made-up headers only."""
import unittest
from pathlib import Path

import library

DASHBOARD = "http://127.0.0.1:18869/"


def allowed(**headers):
    names = {"site": "Sec-Fetch-Site", "referer": "Referer"}
    return library.imagery_allowed({names[k]: v for k, v in headers.items()}, DASHBOARD)


class ImageryAccess(unittest.TestCase):
    def test_fetch_metadata_allows_only_the_dashboard_and_typed_addresses(self):
        self.assertIs(True, allowed(site="same-origin", referer=DASHBOARD))
        self.assertIs(True, allowed(site="same-origin"))
        self.assertIs(True, allowed(site="none"))
        for site in ("cross-site", "same-site", "", "Same-Origin", "same-origin, cross-site"):
            with self.subTest(site=site):
                self.assertIs(False, allowed(site=site))
                # A present Sec-Fetch-Site decides. The referrer cannot overrule it.
                self.assertIs(False, allowed(site=site, referer=DASHBOARD))

    def test_without_fetch_metadata_only_a_dashboard_referrer_is_allowed(self):
        self.assertIs(True, allowed(referer=DASHBOARD))
        self.assertIs(True, allowed(referer=DASHBOARD + "index.html?a=1"))
        self.assertIs(False, allowed())
        for referer in ("", "http://example.invalid/", "http://127.0.0.1:18869",
                        "http://127.0.0.1:18869.example/", "http://127.0.0.1:188690/",
                        "http://127.0.0.1:18869@example.invalid/", "http://127.0.0.1:8000/",
                        "http://localhost:18869/", "https://127.0.0.1:18869/",
                        "http://example.invalid/?" + DASHBOARD):
            with self.subTest(referer=referer):
                self.assertIs(False, allowed(referer=referer))

    def test_the_handler_decides_before_it_looks_at_the_cache(self):
        # Source text only: the check never imports monitor.py.
        source = (Path(__file__).resolve().parents[1] / "monitor.py").read_text(encoding="utf-8")
        handler = source.split("async def imagery(request):")[1].split("async def ")[0]
        refusal = ("if not imagery_allowed(request.headers, URL):\n"
                   "            raise web.HTTPForbidden()")
        self.assertIn(refusal, handler)
        self.assertLess(handler.index(refusal), handler.index("request.query"))
        self.assertLess(handler.index(refusal), handler.index("store.imagery"))
        self.assertIn("from library import imagery_allowed\n", source)
