"""Translate receiver-specific reports to the inventory contract."""

import asyncio
import logging
import re
import time

from aiohttp import ClientError, ClientSession, ClientTimeout
from bleak import BleakScanner

import airwaves
import gateway
import identity


class Collectors:
    def __init__(self, store, pixel):
        self.store = store
        self.pixel = pixel
        self.addresses = {}
        self.status = dict(Bluetooth="Starting", WiFi="Starting", Gateway="Starting")

    def advertisement(self, device, ad):
        if not -127 < ad.rssi < 0:
            return
        hints = {}
        identity.advertisement(hints, ad)
        name = ad.local_name or device.name or ""
        kind, reason = identity.identify(name, hints["services"])
        key = self.store.observe(
            "BLE",
            device.address,
            "PC BLE",
            ad.rssi,
            name=name,
            evidence=hints["companies"] + hints["services"],
            kind=kind if kind != "Unclassified" else None,
            reason=reason,
        )
        self.addresses[key] = device.address
        if self.pixel.target == key:
            self.pixel.reading("pc", ad.rssi)
        self.status["Bluetooth"] = "Scanning"

    async def bluetooth(self):
        async with BleakScanner(self.advertisement):
            self.status["Bluetooth"] = "Listening"
            await asyncio.Future()

    async def wifi(self):
        scans = 0
        while True:
            rows, code = await asyncio.to_thread(airwaves.sample, scans % 10 == 0)
            scans += 1
            for mac, name, mhz, dbm, stamp, frame in rows:
                if mac in (bytes(6), bytes([255]) * 6):
                    continue
                self.store.observe(
                    "Wi-Fi",
                    mac.hex(),
                    "PC Wi-Fi",
                    dbm,
                    observed=stamp,
                    sample_id="pc/" + stamp.hex(),
                    name=name,
                    mhz=mhz,
                    kind="Access point",
                    reason="Wi-Fi BSSID",
                    remoteId=bool(frame),
                )
            if code is not None or scans == 1:
                self.status["WiFi"] = f"Cached · {code}" if code else "Scanning"
            await asyncio.sleep(2)

    async def network(self):
        async with ClientSession(timeout=ClientTimeout(total=30), trust_env=False) as client:

            async def fetch(path, parse):
                async with client.get(gateway.BASE + path + ".ha", allow_redirects=False) as response:
                    response.raise_for_status()
                    return parse(await response.text(errors="replace"))

            while True:
                try:
                    directory = await fetch("devices", gateway.directory)
                except (TimeoutError, ValueError, OSError, ClientError):
                    directory = {}
                clients = await fetch("lanstatistics", gateway.associations)
                for address, row in (directory | clients).items():
                    if not row["online"] or (address not in clients and row["link"] != "Wired"):
                        continue
                    name = directory.get(address, {}).get("name", "")
                    kind, reason = identity.identify(name)
                    level = row.get("signal", "")
                    self.store.observe(
                        "LAN",
                        address,
                        "Gateway",
                        int(level) if re.fullmatch(r"-[0-9]{1,3}", level) else None,
                        name=name,
                        kind=kind,
                        reason=reason,
                        link=row.get("band", "Wired"),
                    )
                self.status["Gateway"] = "Connected" if directory else "Associations only"
                await asyncio.sleep(15)

    async def supervise(self, name, worker):
        while True:
            try:
                await worker()
            except Exception as error:
                self.status[name] = "Retrying · " + type(error).__name__
                logging.exception("%s collection failed", name)
                await asyncio.sleep(25)


class PixelRadio:
    def __init__(self, store):
        self.store = store

    def ingest(self, report):
        now = time.time()
        aps = report.get("aps")
        for row in aps[:100] if isinstance(aps, list) else []:
            if not isinstance(row, list) or len(row) not in (4, 7):
                continue
            address, mhz, strength, age = row[:4]
            if not isinstance(address, str) or not all(
                type(i) is int and abs(i) < 2**63 for i in row[1:]
            ):
                continue
            if not (2000 <= mhz <= 7200 and 0 <= age < 300 and -127 < strength < 0):
                continue
            stamp = int(now) - age
            sample = f"legacy/{stamp}"
            if len(row) == 7:
                tick, wall, boot = row[4:]
                stamp = wall / 1000
                sample = f"{boot}/{tick}"
            try:
                self.store.observe(
                    "Wi-Fi",
                    address,
                    "Pixel Wi-Fi",
                    strength,
                    observed=stamp,
                    sample_id="pixel/" + sample,
                    mhz=mhz,
                    kind="Access point",
                    reason="Wi-Fi BSSID",
                )
            except ValueError:
                continue
        cells = report.get("cells")
        for row in cells[:50] if isinstance(cells, list) else []:
            if not isinstance(row, list) or len(row) != 6:
                continue
            mode, band, channel, level, age, serving = row
            if mode not in ("LTE", "NR", "GSM", "WCDMA", "Other"):
                continue
            if (
                not all(type(i) is int and abs(i) < 2**32 for i in (band, channel, level, age))
                or not 0 <= age <= 300
            ):
                continue
            name = f"{mode} · Band {band} · Ch {channel}"
            stamp = int(now) - age
            self.store.record(
                name,
                protocol="Cell",
                source="Pixel cell",
                signal=level,
                name=name,
                observed=stamp,
                sample_id=f"{stamp}/{level}/{bool(serving)}",
                serving=bool(serving),
            )
