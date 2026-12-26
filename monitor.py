"""Loopback dashboard and independent Android transport."""

import asyncio
import secrets
import sqlite3
import sys
import time
import webbrowser
import identity
import airwaves

from aiohttp import web

from collectors import Collectors, PixelRadio
from inventory import Inventory
from receiver import Receiver
from serve import DATA, PORT, ROOT, URL


def create_app(root=DATA, *, scan=True, phone_port=18870):
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "history.db", isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    store = Inventory(db, root)
    secret = root / "pixel.key"
    if not secret.exists():
        secret.write_text(secrets.token_hex(24), encoding="ascii")
    pixel = Receiver(secret.read_text().strip())
    pixel.library = store
    pixel.radios = PixelRadio(store)
    sources = Collectors(store, pixel)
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
            yield
        finally:
            await runner.cleanup()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            db.close()

    for path in ("/", "/dashboard.css", "/dashboard.js"):
        app.router.add_get(path, asset)
    app.router.add_get("/api/inventory", inventory)
    app.router.add_get("/api/history", history)
    app.router.add_post("/api/edit", edit)
    app.cleanup_ctx.append(background)
    return app


if __name__ == "__main__":
    app = create_app()
    if "--headless" not in sys.argv:

        async def launch(app):
            asyncio.get_running_loop().call_later(1, webbrowser.open, URL)

        app.on_startup.append(launch)
    web.run_app(app, host="127.0.0.1", port=PORT, access_log=None)
