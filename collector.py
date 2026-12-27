"""Loopback collector for BeaconDesk Beacon packets. See docs/COLLECTOR.md.

    python collector.py KEY_FILE

Takes sealed "BDB1" packets (docs/BEACON.md) as UDP datagrams or WebSocket binary
messages. Listens on 127.0.0.1 only. Readings stay in memory; only counts are printed.
Readings that carry a TV corner are held apart, for calibrate.py.

It also scans with this PC's own radios and answers a WebSocket hello with the strongest
addresses, sealed "BDT1". That list is held in memory only.
"""
import argparse
import base64
import hashlib
import heapq
import hmac
import json
import re
import secrets
import selectors
import socket
import sys
import threading
import time
from collections import Counter, OrderedDict, deque
from typing import NamedTuple

import calibrate

HOST = "127.0.0.1"  # Deliberately not an option.
UDP_PORT, WS_PORT = 18871, 18872

MAX_MESSAGE = 1024          # one sealed packet; a real one is about 220 bytes
MAX_HEADER = 4096           # WebSocket opening request
MAX_PENDING = 4096          # unsent replies per connection
MAX_CONNECTIONS = 4
# A new connection has FIRST_PACKET_S to get a packet accepted; IDLE_S runs from the last one.
FIRST_PACKET_S, IDLE_S = 10, 120
MAX_AGE_MS, MAX_FUTURE_MS = 60_000, 10_000
RATE, BURST = 500, 1000     # messages per second
MAX_NONCES = 40_000         # above BURST + RATE * 70 s
MAX_PAIRS, PER_PAIR = 1024, 64
MAX_CAL_NODES, MAX_CAL_ADDRS = 4, 128     # addresses per corner, PER_PAIR readings each
# A corner is sent in one burst, and another pass of it takes at least 6.8 s. A longer pause
# than this since its last reading therefore means it was scanned again.
RESCAN_S = 5
MAX_TARGETS = 15
SCAN_EVERY_S, BLE_SCAN_S, SETTLE_S = 30, 8, 4
WIFI_FRESH_S = 60

KEYS = {"node_id", "t_ms", "tier", "radio", "addr", "rssi", "dist_ft", "std_ft", "ch"}
CAL_KEYS = {"corner", "w_ft", "h_ft"}   # all or none: a reading taken at a TV corner
NODE = re.compile(r"bd-[0-9a-f]{8}")
MAC = re.compile(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}")


class Reading(NamedTuple):
    node_id: str    # a claim: every holder of the key can use any id
    t_ms: int
    tier: int
    radio: str
    addr: str       # a bd- id here is unauthenticated radio data
    rssi: int
    dist_ft: float
    std_ft: float
    ch: int | None
    corner: int | None = None   # 1 to 4: bottom-left, bottom-right, top-right, top-left
    w_ft: float | None = None
    h_ft: float | None = None


def load_key(path):
    """Hex text as the app accepts it. Errors never quote the file."""
    try:
        with open(path, "rb") as stream:
            text = stream.read(1025)
    except OSError:
        raise ValueError("cannot read the key file") from None
    digits = b"".join(text.split())
    if len(text) > 1024 or len(digits) % 2 or not re.fullmatch(rb"[0-9a-fA-F]{32,}", digits):
        raise ValueError("the key file must hold an even number of at least 32 hex characters")
    return bytes.fromhex(digits.decode("ascii"))


def _mac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def _crypt(enc, nonce, data):
    stream = b"".join(_mac(enc, nonce + i.to_bytes(4, "big")) for i in range((len(data) + 31) // 32))
    return bytes(a ^ b for a, b in zip(data, stream))


def unseal(enc, mac, packet, magic=b"BDB1"):
    """(nonce, plaintext), or None. The tag is checked before anything is decrypted."""
    if not 52 <= len(packet) <= MAX_MESSAGE or packet[:4] != magic:
        return None
    body, tag = packet[:-32], packet[-32:]
    if not hmac.compare_digest(tag, _mac(mac, body)):
        return None
    nonce, data = body[4:20], body[20:]
    return nonce, _crypt(enc, nonce, data)


def _unique(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("duplicate key")
    return found


def _constant(_):
    raise ValueError("not JSON")


def _object(plain):
    try:
        return json.loads(plain.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_constant)
    except (ValueError, RecursionError):
        return None


def hello_time(plain):
    """t_ms if the plaintext is an app's hello, else None."""
    data = _object(plain)
    if (type(data) is dict and data.keys() == {"hello", "node_id", "t_ms"}
            and type(data["hello"]) is int and data["hello"] == 1
            and type(data["node_id"]) is str and NODE.fullmatch(data["node_id"])
            and type(data["t_ms"]) is int and 0 <= data["t_ms"] <= 2**53):
        return data["t_ms"]
    return None


def parse(plain):
    """A Reading if every key, type and bound is right, else None."""
    data = _object(plain)
    if type(data) is not dict or data.keys() not in (KEYS, KEYS | CAL_KEYS):
        return None
    r = Reading(**data)

    def whole(value, low, high):
        return type(value) is int and low <= value <= high

    def number(value, low, high):
        return type(value) in (int, float) and low <= value <= high

    if not (type(r.node_id) is str and NODE.fullmatch(r.node_id) and whole(r.t_ms, 0, 2**53)
            and whole(r.tier, 3, 3) and r.radio in ("ble", "wifi") and type(r.addr) is str
            and whole(r.rssi, -127, -1) and number(r.dist_ft, 0.3, 1000) and number(r.std_ft, 0.3, 1000)):
        return None
    if "corner" in data and not (whole(r.corner, 1, 4) and number(r.w_ft, 0.1, 100)
                                 and number(r.h_ft, 0.1, 100)):
        return None
    if r.radio == "ble":
        good = r.ch is None and (MAC.fullmatch(r.addr) or NODE.fullmatch(r.addr))
    else:
        good = whole(r.ch, 2000, 7200) and MAC.fullmatch(r.addr)
    return r if good else None


class Bucket:
    def __init__(self, now):
        self.tokens, self.last = BURST, now

    def take(self, now):
        self.tokens = min(BURST, self.tokens + max(0, now - self.last) * RATE)
        self.last = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True


class Collector:
    """Checks packets and holds recent readings. Not thread safe."""

    def __init__(self, key, clock=lambda: time.time_ns() // 1_000_000, monotonic=time.monotonic):
        self._enc, self._mac = _mac(key, b"beacon-enc"), _mac(key, b"beacon-mac")
        # The other direction has its own keys, so neither side accepts its own packets back.
        self._down_enc, self._down_mac = _mac(key, b"beacon-down-enc"), _mac(key, b"beacon-down-mac")
        self.targets = ()           # ((radio, addr), ...), replaced whole by the scan thread
        self.clock, self.monotonic = clock, monotonic
        # Nonces are lost on restart. An earlier run may have accepted times up to MAX_FUTURE_MS
        # ahead, so nothing measured before then is taken.
        self._earliest = clock() + MAX_FUTURE_MS
        self._floor = -1            # latest expiry whose nonce has been forgotten
        self._nonces, self._expiry = set(), []
        self._pairs = OrderedDict()
        self._calibrations = OrderedDict()  # node_id -> [size, {corner: [last arrival, {pair: deque}]}]
        self._bucket = Bucket(monotonic())
        self.counts = Counter()

    def _reject(self, reason):
        self.counts[reason] += 1
        return None

    def handle(self, packet):
        """One sealed packet from either transport. True if it was kept."""
        return self.take(packet) is not None

    def listing(self, hello_nonce):
        """The sealed list, naming the hello it answers so that an old one cannot be replayed."""
        plain = json.dumps({"re": hello_nonce.hex(), "targets": [list(t) for t in self.targets[:MAX_TARGETS]]},
                           separators=(",", ":")).encode()
        nonce = secrets.token_bytes(16)
        body = b"BDT1" + nonce + _crypt(self._down_enc, nonce, plain)
        return body + _mac(self._down_mac, body)

    def take(self, packet):
        """(nonce, whether it is a hello) for a packet that was kept, else None."""
        opened = unseal(self._enc, self._mac, packet)
        if opened is None:
            return self._reject("bad_packet")
        # After the tag check, so junk without the key cannot use up the allowance.
        if not self._bucket.take(self.monotonic()):
            return self._reject("rate_limited")
        nonce, plain = opened
        reading = parse(plain)
        t_ms = reading.t_ms if reading else hello_time(plain)
        if t_ms is None:
            return self._reject("bad_reading")
        now = self.clock()
        while self._expiry and self._expiry[0][0] < now:
            expiry, old = heapq.heappop(self._expiry)
            self._nonces.discard(old)
            self._floor = max(self._floor, expiry)
        expires = t_ms + MAX_AGE_MS
        # The floor keeps a forgotten nonce refused even if the wall clock steps back.
        if expires < now or expires <= self._floor or t_ms < self._earliest:
            return self._reject("stale")
        if t_ms > now + MAX_FUTURE_MS:
            return self._reject("future")
        if nonce in self._nonces:
            return self._reject("replay")
        if len(self._nonces) >= MAX_NONCES:     # never forget a live nonce to make room
            return self._reject("rate_limited")
        self._nonces.add(nonce)
        heapq.heappush(self._expiry, (expires, nonce))
        if reading is None:
            self.counts["hello"] += 1
            return nonce, True
        self.counts["accepted"] += 1
        if reading.corner is not None:
            self._calibrate(reading)
            return nonce, False
        pair = (reading.node_id, reading.addr)
        if pair not in self._pairs:
            if len(self._pairs) >= MAX_PAIRS:
                self._pairs.popitem(last=False)
            self._pairs[pair] = deque(maxlen=PER_PAIR)
        self._pairs.move_to_end(pair)
        self._pairs[pair].append(reading)
        return nonce, False

    def _calibrate(self, r):
        size = (r.w_ft, r.h_ft)
        node = self._calibrations.get(r.node_id)
        if node is None or node[0] != size:
            node = self._calibrations[r.node_id] = [size, {}]
        self._calibrations.move_to_end(r.node_id)
        if len(self._calibrations) > MAX_CAL_NODES:
            self._calibrations.popitem(last=False)
        now = self.monotonic()
        corner = node[1].get(r.corner)
        if corner is None or now - corner[0] > RESCAN_S:
            corner = node[1][r.corner] = [now, {}]
        corner[0] = now
        pair = (r.radio, r.addr)
        if pair in corner[1] or len(corner[1]) < MAX_CAL_ADDRS:
            corner[1].setdefault(pair, deque(maxlen=PER_PAIR)).append(r)

    def calibration(self, node_id):
        """The corner readings held for one node, however old."""
        _, corners = self._calibrations.get(node_id, (None, {}))
        return [r for _, pairs in corners.values() for found in pairs.values() for r in found]

    def anchors(self, node_id):
        """{(radio, addr): calibrate.Anchor}, or {} until all four corners are held.

        Every wire reading is a signal-strength estimate, so only rssi is used.
        """
        size, corners = self._calibrations.get(node_id, (None, {}))
        if len(corners) < 4:
            return {}
        readings = [calibrate.Reading((r.radio, r.addr), r.corner - 1, calibrate.RSSI, r.rssi)
                    for r in self.calibration(node_id)]
        return calibrate.solve_anchors(readings, *size)

    def recent(self, max_age_ms=10_000):
        """{(node_id, addr): [Reading, ...]} measured in the last max_age_ms, oldest first."""
        oldest = self.clock() - max_age_ms
        found = {}
        for pair, readings in self._pairs.items():
            fresh = sorted((r for r in readings if r.t_ms >= oldest), key=lambda r: r.t_ms)
            if fresh:
                found[pair] = fresh
        return found


def upgrade(request):
    """(accepted, HTTP response) for a WebSocket opening request without its blank line."""
    refused = False, b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
    try:
        first, *lines = request.decode("ascii").split("\r\n")
    except UnicodeDecodeError:
        return refused
    headers = {}
    for line in lines:
        name, colon, value = line.partition(":")
        name = name.lower()
        if not colon or not name or name != name.strip() or name in headers:
            return refused
        headers[name] = value.strip()
    # Browsers always send Origin, so no web page can use this port.
    if "origin" in headers or "sec-websocket-origin" in headers:
        return False, b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
    key = headers.get("sec-websocket-key", "")
    try:
        sized = len(base64.b64decode(key, validate=True)) == 16
    except ValueError:
        sized = False
    tokens = [t.strip() for t in headers.get("connection", "").lower().split(",")]
    if not (first.startswith("GET /") and first.endswith(" HTTP/1.1") and sized and "upgrade" in tokens
            and headers.get("upgrade", "").lower() == "websocket"
            and headers.get("sec-websocket-version") == "13"):
        return refused
    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
    return True, (b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                  b"Connection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")


def frame(opcode, payload=b""):
    """An unmasked server frame of under 64 KiB."""
    size = len(payload)
    head = bytes((size,)) if size < 126 else b"\x7e" + size.to_bytes(2, "big")
    return bytes((0x80 | opcode,)) + head + payload


class WebSocket:
    """One connection as bytes in, bytes out. Once closed is set, send the reply and hang up."""

    def __init__(self, collector):
        self.collector = collector
        self.buffer = bytearray()
        self.message = None         # fragments of an unfinished binary message
        self.open = self.closed = False
        self.kept = 0
        self._bucket = Bucket(collector.monotonic())

    def _close(self, code):
        self.closed = True
        self.buffer.clear()
        return frame(8, code.to_bytes(2, "big"))

    def feed(self, data):
        if self.closed:
            return b""
        self.buffer += data
        out = bytearray()
        if not self.open:
            end = self.buffer.find(b"\r\n\r\n")
            if end < 0 and len(self.buffer) <= MAX_HEADER:
                return b""
            if not 0 <= end <= MAX_HEADER:
                self.closed = True
                return b""
            self.open, response = upgrade(bytes(self.buffer[:end]))
            del self.buffer[:end + 4]
            out += response
            if not self.open:
                self.closed = True
                self.collector.counts["refused"] += 1
        hello = None    # hellos that arrive together get one reply
        while not self.closed and len(self.buffer) >= 2:
            first, second = self.buffer[0], self.buffer[1]
            fin, opcode, length, start = first & 0x80, first & 0x0F, second & 0x7F, 2
            if first & 0x70 or not second & 0x80:           # reserved bits, or unmasked
                return bytes(out) + self._close(1002)
            if length == 127:
                return bytes(out) + self._close(1009)
            if length == 126:
                if len(self.buffer) < 4:
                    break
                length, start = int.from_bytes(self.buffer[2:4], "big"), 4
            if length + len(self.message or b"") > MAX_MESSAGE:
                return bytes(out) + self._close(1009)
            if len(self.buffer) < start + 4 + length:
                break
            mask = self.buffer[start:start + 4]
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(self.buffer[start + 4:start + 4 + length]))
            del self.buffer[:start + 4 + length]
            if not self._bucket.take(self.collector.monotonic()):
                return bytes(out) + self._close(1008)
            if opcode >= 8:
                if not fin or length > 125 or opcode > 10:
                    return bytes(out) + self._close(1002)
                if opcode == 8:
                    return bytes(out) + self._close(1000)
                if opcode == 9:
                    out += frame(10, payload)
                continue
            if opcode == 1:
                return bytes(out) + self._close(1003)
            if opcode not in (0, 2) or (opcode == 0) == (self.message is None):
                return bytes(out) + self._close(1002)
            self.message = (self.message or b"") + payload
            if fin:
                taken = self.collector.take(self.message)
                self.message = None
                if taken:
                    self.kept += 1
                    if taken[1]:
                        hello = taken[0]
        if hello and not self.closed:
            out += frame(2, self.collector.listing(hello))
        return bytes(out)


class Server:
    """Moves bytes between non-blocking sockets and a Collector. One thread."""

    def __init__(self, collector, udp, listener, selector):
        self.collector, self.udp, self.listener, self.selector = collector, udp, listener, selector
        self.clients = {}       # socket -> [WebSocket, deadline, unsent bytes]
        for stream in (udp, listener):
            stream.setblocking(False)
            selector.register(stream, selectors.EVENT_READ)

    def step(self, timeout=0.5):
        for key, _ in self.selector.select(timeout):
            if key.fileobj is self.udp:
                self._datagram()
            elif key.fileobj is self.listener:
                self._accept()
            elif key.fileobj in self.clients:
                self._read(key.fileobj)
        now = self.collector.monotonic()
        for stream, (session, deadline, unsent) in list(self.clients.items()):
            if unsent:
                self._send(stream)
            if stream in self.clients and (now > deadline or session.closed):
                self._drop(stream)

    def _datagram(self):
        try:
            packet, _ = self.udp.recvfrom(MAX_MESSAGE + 1)
        except OSError:     # Windows raises for a datagram larger than the buffer
            self.collector.counts["bad_packet"] += 1
            return
        self.collector.handle(packet)

    def _accept(self):
        try:
            stream, _ = self.listener.accept()
        except OSError:
            return
        if len(self.clients) >= MAX_CONNECTIONS:
            self.collector.counts["refused"] += 1
            # Oldest first. One that has had a packet accepted holds the key and keeps its slot.
            unproven = next((s for s, (session, _, _) in self.clients.items() if not session.kept), None)
            if unproven is None:
                stream.close()
                return
            self._drop(unproven)
        stream.setblocking(False)
        self.clients[stream] = [WebSocket(self.collector), self.collector.monotonic() + FIRST_PACKET_S, bytearray()]
        self.selector.register(stream, selectors.EVENT_READ)

    def _read(self, stream):
        client = self.clients[stream]
        session = client[0]
        try:
            data = stream.recv(4096)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._drop(stream)
            return
        kept = session.kept
        client[2] += session.feed(data)
        if session.kept > kept:
            client[1] = self.collector.monotonic() + IDLE_S
        self._send(stream)

    def _send(self, stream):
        unsent = self.clients[stream][2]
        try:
            if unsent:
                del unsent[:stream.send(unsent)]
        except BlockingIOError:
            pass
        except OSError:
            self._drop(stream)
            return
        if len(unsent) > MAX_PENDING:
            self._drop(stream)

    def _drop(self, stream):
        del self.clients[stream]
        self.selector.unregister(stream)
        stream.close()


def rank(heard):
    """((radio, addr), ...): the MAX_TARGETS strongest of [(radio, addr, rssi)], once each."""
    best = {}
    for radio, addr, rssi in heard:
        if radio not in ("ble", "wifi") or not -127 <= rssi <= -1:
            continue
        if MAC.fullmatch(addr):
            addr = addr.upper()
        elif not (radio == "ble" and NODE.fullmatch(addr)):
            continue
        best[radio, addr] = max(rssi, best.get((radio, addr), rssi))
    return tuple(sorted(best, key=lambda pair: (-best[pair], pair))[:MAX_TARGETS])


def scan_wifi(request=False):
    """Access points Windows heard in the last WIFI_FRESH_S. request asks for a new scan."""
    import airwaves
    rows, _ = airwaves.sample(request)
    oldest = time.time() - WIFI_FRESH_S
    return [("wifi", mac.hex(":").upper(), level) for mac, _, _, level, when, *_ in rows if when >= oldest]


def scan_ble():
    import asyncio
    from bleak import BleakScanner    # optional
    found = asyncio.run(BleakScanner.discover(timeout=BLE_SCAN_S, return_adv=True))
    heard = []
    for address, (_, advert) in found.items():
        # The app names another BeaconDesk beacon by its id (docs/BEACON.md), so do the same.
        mark = advert.manufacturer_data.get(0xFFFF, b"")
        if len(mark) == 7 and mark[:3] == b"BD\x01":
            address = "bd-" + mark[3:].hex()
        heard.append(("ble", address, advert.rssi))
    return heard


def scan(wifi=scan_wifi, ble=scan_ble, pause=time.sleep):
    """(targets, names of the radios that could not be used)."""
    heard, missing = [], {}

    def attempt(name, action):
        try:
            heard.extend(action())
        except Exception as error:  # the type only: a message could name a device
            missing[name] = f"{name} ({type(error).__name__})"

    attempt("Wi-Fi", lambda: wifi(True))
    attempt("Bluetooth", ble)
    pause(SETTLE_S)     # Windows fills in the requested Wi-Fi scan after a few seconds
    attempt("Wi-Fi", wifi)
    return rank(heard), list(missing.values())


def keep_scanning(collector, stop, scan=scan, every=SCAN_EVERY_S):
    """Refresh collector.targets until stop is set. A scan that hears nothing keeps the last list."""
    shown = None
    while not stop.is_set():
        found, missing = scan()
        if found:
            collector.targets = found
        line = f"targets={len(collector.targets)}" + "".join(f" unavailable: {name}" for name in missing)
        if line != shown:
            print(line, flush=True)
            shown = line
        stop.wait(every)


def summary(counts):
    names = ("accepted", "hello", "bad_packet", "bad_reading", "stale", "future", "replay", "rate_limited", "refused")
    return " ".join(f"{name}={counts[name]}" for name in names)


def _bound(kind, port):
    stream = socket.socket(socket.AF_INET, kind)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no one else may share the port
        stream.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    stream.bind((HOST, port))
    return stream


def main(argv=None):
    parser = argparse.ArgumentParser(description="Collect BeaconDesk Beacon packets on this PC only.")
    parser.add_argument("key_file", help="file holding the shared key in hex")
    args = parser.parse_args(argv)
    try:
        key = load_key(args.key_file)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    collector = Collector(key)
    try:
        with _bound(socket.SOCK_DGRAM, UDP_PORT) as udp, _bound(socket.SOCK_STREAM, WS_PORT) as listener, \
                selectors.DefaultSelector() as selector:
            listener.listen(MAX_CONNECTIONS)
            server = Server(collector, udp, listener, selector)
            print(f"Collecting on this PC only: UDP {UDP_PORT}, WebSocket {WS_PORT}. Ctrl+C stops.", flush=True)
            threading.Thread(target=keep_scanning, args=(collector, threading.Event()), daemon=True).start()
            shown, due = "", 0
            while True:
                server.step()
                if time.monotonic() >= due:
                    line, due = summary(collector.counts), time.monotonic() + 10
                    if line != shown:
                        print(line, flush=True)
                        shown = line
    except KeyboardInterrupt:
        print(summary(collector.counts))
        return 0
    except OSError:
        print("cannot listen: is a port already in use?", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
