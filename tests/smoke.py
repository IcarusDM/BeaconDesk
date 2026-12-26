"""Optional Windows integration check with Chrome, scratch data and a simulated phone."""

import asyncio
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

from aiohttp import ClientSession, web
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inventory import Inventory
from monitor import create_app
from receiver import Receiver
import monitor


async def send_phone(root, phone_port):
    pixel = Receiver((root / "pixel.key").read_text())
    nonce = b"1" * 32
    wall = int(time.time() * 1000)
    body = json.dumps(
        dict(
            radio=dict(
                aps=[
                    [
                        "12:34:56:ab:12:34",
                        5200,
                        -70,
                        0,
                        111,
                        wall,
                        1,
                        "Desk network",
                        "[RSN-SAE-CCMP][MFPR][ESS]",
                        2,
                        6,
                    ]
                ],
                ble=[
                    dict(mac="AA:BB:12:34:56:78", tick="500", time=wall, rssi=-79, legacy=True),
                    dict(mac="not valid", tick="600", time=wall, rssi=-70),
                ],
                cells=[["LTE", 1, 23, -97, 0, True]],
            )
        )
    ).encode()
    async with ClientSession() as client:
        headers = {"X-Nonce": nonce.decode(), "X-Auth": pixel.proof(b"phone", nonce, body)}
        for _ in range(2):
            async with client.post(
                f"http://127.0.0.1:{phone_port}/pixel", data=body, headers=headers
            ) as response:
                assert response.status == 200
                assert response.headers["X-Proof"] == pixel.proof(b"reply", nonce, await response.read())
        async with client.get(URL + "api/inventory") as response:
            rows = (await response.json())["groups"]
            endpoint = next(
                m
                for g in rows
                for m in g["members"]
                if m["protocol"] == "BLE" and len(m["sources"]) == 2
            )
            assert {r["source"]: r["count"] for r in endpoint["sources"]} == {
                "PC BLE": 83,
                "Pixel BLE": 1,
            }
            wifi = next(
                m
                for g in rows
                for m in g["members"]
                if m["protocol"] == "Wi-Fi" and len(m["sources"]) == 2
            )
            assert {s["source"]: s["count"] for s in wifi["sources"]} == {
                "PC Wi-Fi": 1,
                "Pixel Wi-Fi": 1,
            }
        async with client.post(URL + "api/edit", json={}) as response:
            assert response.status == 403


async def browser_check():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page()
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.route("**/api/imagery/**", lambda route: route.fulfill(status=404))
        await page.goto(URL)
        await page.wait_for_selector(".history")
        assert await page.locator(".row").count() == 2
        await page.click("#pause")
        await page.check("#shared")
        assert await page.locator(".row").count() == 2
        assert await page.locator(".compare strong").count() == 2
        await page.select_option("#protocol", "BLE")
        assert await page.locator(".row").count() == 1
        assert "Pixel BLE" in await page.locator(".compare").inner_text()
        await page.select_option("#protocol", "")
        await page.uncheck("#shared")
        await page.select_option("#protocol", "Wi-Fi")
        await page.wait_for_selector(".row")
        await page.fill("#search", "123456ab1234")
        assert await page.locator(".row").count() == 1
        await page.fill("#search", "")
        await page.select_option("#order", "Name")
        await page.select_option("#protocol", "")
        await page.select_option("#order", index=0)
        await page.fill("#search", "no-such-device")
        assert await page.locator(".row").count() == 0
        await page.fill("#search", "")
        await page.wait_for_selector(".history")
        await page.click("[data-action=older]")
        await page.wait_for_selector("[data-action=latest]")
        await page.click("[data-action=label]")
        await page.fill("#label", "Test unit")
        await page.click(".primary")
        await page.wait_for_selector('h2:has-text("Test unit")')
        await page.click("[data-action=link]")
        await page.select_option("#destination", index=1)
        await page.click(".primary")
        await page.wait_for_selector("[data-action=split]")
        assert await page.locator(".row").count() == 1
        await page.click("[data-action=split]")
        await page.click(".primary")
        await page.wait_for_selector(".row:nth-child(2)")
        await page.select_option("#receiver", "Pixel")
        await page.fill("#search", "12:34:56:AB:12:34")
        await page.wait_for_selector(".radio-facts:has-text('WPA3')")
        assert "Required" in await page.locator(".radio-facts").inner_text()
        await page.fill("#search", "WPA3")
        await page.wait_for_selector('.row:has-text("Desk network")')
        assert await page.locator(".row").count() == 1
        assert "1 sample" in await page.locator("#total").inner_text()
        await page.fill("#search", "")
        await page.click("#cells")
        await page.wait_for_selector('.row:has-text("LTE")')
        await page.set_viewport_size(dict(width=390, height=844))
        assert await page.evaluate("document.documentElement.scrollWidth") <= 390
        await page.click("#mapTab")
        await page.wait_for_selector("#radioList button")
        await page.click('[data-area="set:0"]')
        assert await page.locator("#radioList button").count() == 2
        await page.locator("#radioList button").first.click()
        assert await page.locator("#inspector [data-radio]").count() == 1
        await page.locator("#inspector [data-radio]").first.click()
        assert await page.locator("#inspector h2").count() == 1
        await page.click('[data-area="clear"]')
        await page.click('[data-area="zone:0"]')
        assert await page.locator("#radioList button").count() == 2
        await page.click('[data-area="clear"]')
        await page.select_option("#mapFilter", "estimated")
        await page.wait_for_selector("#radioList button")
        assert await page.locator("#radioList button").count() == 1
        await page.locator("#radioList button").first.click()
        assert not errors, errors
        await page.wait_for_selector("#hotspots .estimate")
        assert await page.locator("#overlay circle").count() >= 2
        await page.click("#hotspots .estimate")
        assert await page.locator("#inspector h2").count() == 1
        await page.click("#closer")
        await page.click("#surveyHelp")
        await page.click("#guideDone")
        await page.click("[data-inventory]")
        await page.wait_for_selector(".row")
        assert await page.locator(".row").count() == 1
        assert await page.evaluate("document.documentElement.scrollWidth") <= 390
        assert not errors, errors
        await browser.close()


async def smoke(root):
    db = sqlite3.connect(root / "history.db", isolation_level=None)
    store = Inventory(db, root)
    for i in range(83):
        store.observe("BLE", "AABB12345678", "PC BLE", -60 - i % 20, name="Test <speaker>")
    store.observe("Wi-Fi", "123456ab1234", "PC Wi-Fi", -72, name="Desk network", mhz=5200)
    # A separate synthetic GPS survey exercises the full timestamp join and overlay.
    trip = "1" * 32
    import math

    now = int(time.time()) - 7200
    for n in range(25):
        x = (n // 5 - 2) * 30
        y = (n % 5 - 2) * 30
        store.ingest([[trip, n + 1, (now + n) * 1000, 40 + y / 111195, -88 + x / 85180, 4, -1, -1]])
        strength = round(-34 - 24 * math.log10(max(1, math.hypot(x - 14, y + 11))))
        store.observe(
            "Wi-Fi",
            "ffab12340001",
            "Pixel Wi-Fi",
            strength,
            name="Survey AP",
            observed=now + n,
            sample_id=f"pixel/1/{1000 + n}",
            mhz=5200,
        )
    # Two independent ads with a repeated route; similar timing must suggest
    # co-movement without changing either inventory identity.
    for visit in (0, 1):
        for i in range(6):
            t = now - 3000 + visit * 900 + i * 30
            lat = 40 + i * 0.002
            store.ingest([[str(visit + 2) * 32, 100 + visit * 10 + i, t * 1000, lat, -88, 6, -1, -1]])
            for radio in ("123412340041", "123412340042"):
                store.observe(
                    "BLE",
                    radio,
                    "Pixel BLE",
                    -59,
                    observed=t,
                    sample_id=f"nearby/{t}",
                    name="Route " + radio[-2:],
                )
    db.close()
    global URL
    import socket

    # Never send simulated traffic to a real receiver if its port is occupied.
    with socket.socket() as dashboard, socket.socket() as phone:
        for sock in (dashboard, phone):
            sock.bind(("127.0.0.1", 0))
        monitor.PORT = dashboard.getsockname()[1]
        URL = monitor.URL = f"http://127.0.0.1:{monitor.PORT}/"
        phone_port = phone.getsockname()[1]
        runner = web.AppRunner(create_app(root, scan=False, phone_port=phone_port))
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", monitor.PORT).start()
        await send_phone(root, phone_port)
        await browser_check()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(smoke(Path(directory)))
    print("Dashboard and signed receiver smoke check passed")
