"""Translate receiver-specific reports to the inventory contract."""

import asyncio
import logging
import re
import time
import traceback

from aiohttp import ClientError, ClientSession, ClientTimeout
from bleak import BleakScanner

import airwaves
import gateway
import identity
import wifi_info


def valid_address(mac):
    return bool(re.fullmatch(r"[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}", mac)) and mac.lower() not in (
        "00:00:00:00:00:00",
        "ff:ff:ff:ff:ff:ff",
        "02:00:00:00:00:00",
    )


class Collectors:
    def __init__(self, store, pixel):
        self.store = store
        self.pixel = pixel
        self.addresses = {}
        self.failures = {}  # collector -> tracebacks already logged since it last worked
        self.status = dict(Bluetooth="Starting", WiFi="Starting", Gateway="Starting")

    def advertisement(self, device, ad):
        if ad.rssi == 0 or not -127 < ad.rssi <= 20 or not valid_address(device.address):
            return
        hints = {}
        details = {"tx": ad.tx_power}
        # WinRT provides the original advertisement and scan response together.
        raw = ad.platform_data[-1] if ad.platform_data else None
        packet = getattr(raw, "adv", None)
        if packet is not None:
            try:
                details["addressType"] = packet.bluetooth_address_type.name.title()
                details["connectable"] = packet.is_connectable
                details["phy"] = int(packet.primary_phy)
            except (AttributeError, OSError, ValueError):
                pass  # Optional metadata depends on the Windows version.
        identity.advertisement(hints, ad)
        name = ad.local_name or device.name or ""
        kind, reason = identity.identify(name, hints["services"])
        key = self.store.observe(
            "BLE",
            device.address,
            "PC BLE",
            ad.rssi,
            details=details,
            name=name,
            evidence=hints["companies"] + hints["services"],
            kind=kind if kind != "Unclassified" else None,
            reason=reason,
        )
        self.addresses[key] = device.address
        if self.pixel.target == key:
            self.pixel.reading("pc", ad.rssi)
        self.status["Bluetooth"] = "Active BLE"

    async def bluetooth(self):
        async with BleakScanner(
            self.advertisement, scanning_mode="active", service_uuids=None
        ) as scanner:
            self.status["Bluetooth"] = "Listening"
            while True:
                await asyncio.sleep(10)
                watcher = getattr(getattr(scanner, "_backend", None), "watcher", None)
                if watcher is not None and getattr(watcher.status, "name", "") in {"ABORTED", "STOPPED"}:
                    raise RuntimeError("Bluetooth watcher stopped")
                self.recovered("Bluetooth")

    async def wifi(self):
        scans = 0
        while True:
            rows, code = await asyncio.to_thread(airwaves.sample, scans % 10 == 0)
            scans += 1
            for mac, name, mhz, dbm, stamp, frame, info in rows:
                if mac in (bytes(6), bytes([255]) * 6, bytes.fromhex("020000000000")):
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
                    details=info,
                    kind="Access point",
                    reason="Wi-Fi BSSID",
                    remoteId=bool(frame),
                )
            if code is not None or scans == 1:
                self.status["WiFi"] = f"Cached · {code}" if code else "Scanning"
            self.recovered("WiFi")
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
                    if not valid_address(address):
                        continue
                    entry = directory.get(address, {})
                    name = entry.get("name", "")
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
                        details=dict(
                            ip=row.get("ip") or entry.get("ip"),
                            connection=entry.get("connection"),
                            band=row.get("band", "Wired"),
                            drops=row.get("drops"),
                            deauth=row.get("deauth"),
                        ),
                        link=row.get("band", "Wired"),
                    )
                self.status["Gateway"] = "Connected" if directory else "Associations only"
                self.recovered("Gateway")
                await asyncio.sleep(15)

    def recovered(self, name):
        self.failures.pop(name, None)

    async def supervise(self, name, worker):
        while True:
            try:
                await worker()
            except Exception as error:
                self.status[name] = "Retrying · " + type(error).__name__
                # monitor.log only rotates at start, so an identical failure is logged once.
                trace = "".join(traceback.format_exception(error))
                logged = self.failures.setdefault(name, set())
                if trace not in logged:
                    logged.add(trace)
                    logging.exception("%s collection failed", name)
                await asyncio.sleep(25)


class PixelRadio:
    def __init__(self, store):
        self.store = store

    def ble(self, rows, now):
        if not isinstance(rows, list):
            return
        for row in rows[:96]:
            if not isinstance(row, dict):
                continue
            mac, level, tick, wall = (row.get(field) for field in ("mac", "rssi", "tick", "time"))
            if (
                not isinstance(mac, str)
                or not valid_address(mac)
                or not isinstance(tick, str)
                or not re.fullmatch("[0-9]{1,20}", tick)
            ):
                continue
            if (
                type(level) is not int
                or level == 0
                or not -127 < level <= 20
                or type(wall) is not int
                or not 0 < wall < 2**53
            ):
                continue
            if not -5 <= now - wall / 1000 <= 90:
                continue
            makers = row.get("makers", [])
            services = row.get("services", [])
            if not isinstance(makers, list) or not isinstance(services, list):
                continue
            companies = [
                identity.MANUFACTURERS.get(code, f"Company ID {code}")
                for code in makers[:8]
                if type(code) is int and 0 <= code <= 65535
            ]
            services = [
                v for v in services[:12] if isinstance(v, str) and re.fullmatch("[0-9a-fA-F-]{4,36}", v)
            ]
            name = row["name"][:80] if isinstance(row.get("name"), str) else ""
            kind, reason = identity.identify(name, services)
            details = {
                k: row[k]
                for k in ("tx", "legacy", "phy", "connectable")
                if type(row.get(k)) in (bool, int)
            }
            try:
                self.store.observe(
                    "BLE",
                    mac,
                    "Pixel BLE",
                    level,
                    observed=wall / 1000,
                    sample_id=f"nearby/{tick}",
                    name=name,
                    details=details,
                    evidence=companies + services,
                    kind=None if kind == "Unclassified" else kind,
                    reason=reason,
                )
            except ValueError:
                continue

    def ingest(self, report):
        now = time.time()
        self.ble(report.get("ble"), now)
        aps = report.get("aps")
        for row in aps[:100] if isinstance(aps, list) else []:
            if not isinstance(row, list) or len(row) not in (4, 7, 11):
                continue
            address, mhz, strength, age = row[:4]
            if (
                not isinstance(address, str)
                or not valid_address(address)
                or not all(type(i) is int and abs(i) < 2**63 for i in row[1:7])
            ):
                continue
            if not (2000 <= mhz <= 7200 and 0 <= age < 300 and -127 < strength < 0):
                continue
            stamp = int(now) - age
            sample = f"legacy/{stamp}"
            name = ""
            info = {}
            if len(row) == 11:
                name, caps, width, standard = row[7:]
                if (
                    not isinstance(name, str)
                    or not isinstance(caps, str)
                    or type(width) is not int
                    or type(standard) is not int
                ):
                    continue
                info = wifi_info.android(caps, width, standard)
                name = name[:100]
            if len(row) >= 7:
                tick, wall, boot = row[4:7]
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
                    details=info,
                    name=name,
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
