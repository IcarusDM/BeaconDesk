"""Loopback dashboard and independent Android transport."""

import asyncio
import contextlib
import atlas
import json
import secrets
import sqlite3
import sys
import time
import webbrowser
import identity
import airwaves
import server

from aiohttp import web

from collectors import Collectors, PixelRadio
from inventory import Inventory
from library import imagery_allowed
from receiver import Receiver
from serve import DATA, PORT, ROOT, URL


def create_app(root=DATA, *, scan=True, phone_port=18870):
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "history.db", isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    store = Inventory(db, root)
    atlas.prepare(db)
    secret = root / "pixel.key"
    if not secret.exists():
        secret.write_text(secrets.token_hex(24), encoding="ascii")
    pixel = Receiver(secret.read_text().strip())
    pixel.library = store
    pixel.radios = PixelRadio(store)
    sources = Collectors(store, pixel)
    anchor_file = root / "anchor.json"
    pixel.home = server.anchor_or_none(atlas.read_anchor, anchor_file)
    app = web.Application(client_max_size=4096)

    @web.middleware
    async def local(request, handler):
        if request.host != f"127.0.0.1:{PORT}":
            raise web.HTTPForbidden()
        if request.method == "POST" and request.headers.get("Origin") != URL.rstrip("/"):
            raise web.HTTPForbidden()
        response = await handler(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'",
            }
        )
        return response

    app.middlewares.append(local)

    async def asset(request):
        return web.FileResponse(ROOT / (request.path[1:] or "index.html"))

    async def inventory(request):
        connected = time.monotonic() - pixel.last_phone < 7 and pixel.last_phone > 0
        groups = store.inventory()
        now = time.time()
        ble = {"PC BLE": 0, "Pixel BLE": 0}
        for group in groups:
            for member in group["members"]:
                for row in member["sources"]:
                    details = row["details"]
                    if row["source"] in ble and now - row["last"] <= 60:
                        ble[row["source"]] += 1
                    if row["mhz"] and member["protocol"] == "Wi-Fi":
                        freq = row["mhz"]
                        details.update(
                            channel=airwaves.channel(freq),
                            band="2.4 GHz" if freq < 3000 else "5 GHz" if freq < 5930 else "6 GHz",
                        )
                    if details.get("mac") in own:
                        details["server"] = True
                    if "mac" in details and member["protocol"] in ("LAN", "Wi-Fi"):
                        details["vendor"] = identity.vendor(details["mac"])
        return web.json_response(
            dict(
                now=now,
                ble=ble,
                groups=groups,
                health={**sources.status, "Pixel": "Connected" if connected else "Waiting"},
                target=pixel.target,
                selectable=list(sources.addresses),
            )
        )

    own = set()  # this PC's own adapter addresses

    # Analysis runs on a read-only WAL snapshot away from the receiver loop.
    map_lock = asyncio.Lock()
    map_cache = {}

    def compute_map(days):
        with contextlib.closing(
            sqlite3.connect((root / "history.db").as_uri() + "?mode=ro", uri=True)
        ) as conn:
            conn.execute("BEGIN")
            return atlas.load(conn, days, anchor=pixel.home)

    async def survey(request):
        try:
            days = int(request.query.get("days", "7"))
        except ValueError:
            raise web.HTTPBadRequest()
        if days not in (1, 7, 30):
            raise web.HTTPBadRequest()
        async with map_lock:
            cached = map_cache.get(days)
            # Fixes stream at 1 Hz. An idle recording never needs the solver
            # rerun for unrelated desktop Bluetooth advertisements.
            observed = store.db.execute("SELECT max(stamp),count(*) FROM fixes").fetchone()
            age = time.monotonic() - cached[0] if cached else float("inf")
            quiet = (observed[0] or 0) < (time.time() - 180) * 1000
            ttl = 120 if quiet and cached and cached[1] == observed else 10
            if age >= ttl or cached and cached[1] != observed and age >= 3:
                result = await asyncio.to_thread(compute_map, days)
                map_cache[days] = (time.monotonic(), observed, result)
            return web.json_response(map_cache[days][2], headers={"Cache-Control": "no-store"})

    async def place(request):
        try:
            payload = await request.json()
            if payload.get("clear") is True:
                anchor_file.unlink(missing_ok=True)
                pixel.home = found.get("spot")
            else:
                spot = server.anchor_or_none(atlas.clicked_anchor, payload)
                if not spot:
                    raise ValueError
                anchor_file.write_text(json.dumps(spot), encoding="utf-8")
                pixel.home = spot
        except (AttributeError, KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest(text="Invalid position")
        async with map_lock:
            map_cache.clear()
        return web.json_response({"saved": True})

    def measured(payload):
        spot = server.anchor_or_none(atlas.measured_anchor, payload)
        if spot:
            anchor_file.write_text(json.dumps(spot), encoding="utf-8")
            pixel.home = spot
            map_cache.clear()
        return bool(spot)

    pixel.place = measured

    async def imagery(request):
        # Before the cache is looked at, so saved and unsaved tiles answer alike.
        if not imagery_allowed(request.headers, URL):
            raise web.HTTPForbidden()
        tile = [int(request.match_info[k]) for k in ("z", "x", "y")]
        return await store.imagery(tile, saved_only=request.query.get("cached") == "1")

    async def history(request):
        try:
            before = int(request.query.get("before", 2**63 - 1))
            if not 0 < before < 2**63:
                raise ValueError
            return web.json_response(store.history(request.query["id"], request.query["source"], before))
        except (KeyError, ValueError):
            raise web.HTTPBadRequest()

    async def edit(request):
        try:
            payload = await request.json()
            action, key, value = (payload[k] for k in ("action", "id", "value"))
            if not all(isinstance(v, str) for v in (key, action, value)):
                raise ValueError
            if action == "target":
                pixel.select(key, sources.addresses[key] if key else "")
            else:
                store.edit(action, key, value)
        except (KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest(text="Invalid selection")
        return web.json_response({"saved": True})

    found = {}

    async def locate():
        own.update(await server.addresses())
        while True:
            spot = await server.location()
            if spot:
                found["spot"] = server.settle(found.get("spot"), spot)
                # A point placed by hand always wins over Windows.
                if not server.anchor_or_none(atlas.read_anchor, anchor_file):
                    pixel.home = found["spot"]
                    async with map_lock:
                        map_cache.clear()
            await asyncio.sleep(1800)

    async def background(app):
        phone_app = web.Application(client_max_size=524288)
        phone_app.router.add_post("/pixel", pixel.phone)
        phone_app.router.add_get("/hello", pixel.hello)
        runner = web.AppRunner(phone_app, access_log=None)
        await runner.setup()
        tasks = []
        try:
            await web.TCPSite(runner, "127.0.0.1", phone_port).start()
            if scan:
                tasks.append(asyncio.create_task(asyncio.to_thread(identity.load_registry, root)))
                for name, worker in (
                    ("Bluetooth", sources.bluetooth),
                    ("WiFi", sources.wifi),
                    ("Gateway", sources.network),
                ):
                    tasks.append(asyncio.create_task(sources.supervise(name, worker)))
                tasks.append(asyncio.create_task(store.snapshots()))
                tasks.append(asyncio.create_task(locate()))
            yield
        finally:
            await runner.cleanup()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            db.close()

    for path in ("/", "/dashboard.css", "/dashboard.js", "/atlas.css", "/atlas.js"):
        app.router.add_get(path, asset)
    app.router.add_get("/api/inventory", inventory)
    app.router.add_get("/api/atlas", survey)
    app.router.add_get(r"/api/imagery/{z:[0-9]+}/{x:[0-9]+}/{y:[0-9]+}", imagery)
    app.router.add_get("/api/history", history)
    app.router.add_post("/api/edit", edit)
    app.router.add_post("/api/anchor", place)
    app.cleanup_ctx.append(background)
    return app


if __name__ == "__main__":
    app = create_app()
    if "--headless" not in sys.argv:

        async def launch(app):
            asyncio.get_running_loop().call_later(1, webbrowser.open, URL)

        app.on_startup.append(launch)
    web.run_app(app, host="127.0.0.1", port=PORT, access_log=None)
