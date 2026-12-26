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
            endpoint = next(m for g in rows for m in g["members"] if m["protocol"] == "BLE")
            assert {r["source"]: r["count"] for r in endpoint["sources"]} == {
                "PC BLE": 83,
                "Pixel BLE": 1,
            }
            wifi = next(m for g in rows for m in g["members"] if m["protocol"] == "Wi-Fi")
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
        assert not errors, errors
        await browser.close()


async def smoke(root):
    db = sqlite3.connect(root / "history.db", isolation_level=None)
    store = Inventory(db, root)
    for i in range(83):
        store.observe("BLE", "AABB12345678", "PC BLE", -60 - i % 20, name="Test <speaker>")
    store.observe("Wi-Fi", "123456ab1234", "PC Wi-Fi", -72, name="Desk network", mhz=5200)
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
