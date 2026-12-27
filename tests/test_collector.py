"""Synthetic collector tests. Made-up key, addresses and fake streams; no socket is opened."""
import base64
import contextlib
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import collector as c
from test_beacon import KEY, PLAIN, VECTOR, seal

NOW = 1_700_000_000_000
WS_KEY = "dGhlIHNhbXBsZSBub25jZQ=="    # the RFC 6455 example
REQUEST = ("GET /beacon HTTP/1.1\r\nHost: 127.0.0.1:18872\r\nUpgrade: websocket\r\n"
           f"Connection: keep-alive, Upgrade\r\nSec-WebSocket-Key: {WS_KEY}\r\n"
           "Sec-WebSocket-Version: 13\r\n\r\n").encode()


class Clock:
    def __init__(self):
        self.ms, self.s = NOW, 100.0

    def make(self, key=KEY):
        """A collector started long enough ago to take packets measured now."""
        now, self.ms = self.ms, self.ms - c.MAX_FUTURE_MS
        collector = c.Collector(key, clock=lambda: self.ms, monotonic=lambda: self.s)
        self.ms = now
        return collector


def reading(**changes):
    data = json.loads(PLAIN) | {"t_ms": NOW} | changes
    return json.dumps(data, separators=(",", ":")).encode()


def packet(number=0, **changes):
    return seal(KEY, number.to_bytes(16, "big"), reading(**changes))


def masked(payload, opcode=2, fin=True):
    mask = b"\x01\x02\x03\x04"
    size = len(payload)
    head = bytes((size | 0x80,)) if size < 126 else b"\xfe" + size.to_bytes(2, "big")
    return (bytes(((0x80 if fin else 0) | opcode,)) + head + mask
            + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


class Packets(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.collector = self.clock.make()

    def test_reference_vector(self):
        self.assertTrue(self.collector.handle(bytes.fromhex(VECTOR)))
        ((pair, found),) = self.collector.recent().items()
        self.assertEqual(("bd-0a1b2c3d", "02:00:00:00:00:01"), pair)
        self.assertEqual((-70, 9.04, None), (found[0].rssi, found[0].dist_ft, found[0].ch))

    def test_tag_is_checked_in_constant_time_before_decrypting(self):
        good = packet()
        bad = good[:-1] + bytes((good[-1] ^ 1,))
        with mock.patch.object(c.hmac, "compare_digest", wraps=c.hmac.compare_digest) as compare, \
                mock.patch.object(c, "_mac", wraps=c._mac) as derive:
            self.assertFalse(self.collector.handle(bad))
        self.assertEqual(1, compare.call_count)
        self.assertEqual(1, derive.call_count)      # the tag only: no keystream block
        for junk in (b"", good[:51], b"XDB1" + good[4:], good + bytes(c.MAX_MESSAGE)):
            self.assertFalse(self.collector.handle(junk))
        self.assertFalse(self.clock.make(bytes(16)).handle(good))
        self.assertEqual({}, self.collector.recent())
        self.assertEqual(5, self.collector.counts["bad_packet"])

    def test_replay_is_refused_for_as_long_as_the_packet_is_fresh(self):
        early = packet(t_ms=NOW + c.MAX_FUTURE_MS)
        self.assertTrue(self.collector.handle(early))
        self.clock.ms = NOW + c.MAX_FUTURE_MS + c.MAX_AGE_MS
        self.assertFalse(self.collector.handle(early))
        self.assertEqual(1, self.collector.counts["replay"])
        self.clock.ms += 1
        self.assertFalse(self.collector.handle(early))
        self.assertEqual(1, self.collector.counts["stale"])

    def test_forgotten_nonce_stays_refused_when_the_clock_steps_back(self):
        old = packet()
        self.assertTrue(self.collector.handle(old))
        self.clock.ms = NOW + 2 * c.MAX_AGE_MS
        self.assertTrue(self.collector.handle(packet(1, t_ms=self.clock.ms)))
        self.clock.ms = NOW + 1
        self.assertFalse(self.collector.handle(old))

    def test_replay_after_a_restart_is_refused(self):
        def start():
            return c.Collector(KEY, clock=lambda: self.clock.ms, monotonic=lambda: self.clock.s)

        first = start()
        ahead = packet(t_ms=NOW + c.MAX_FUTURE_MS)
        self.assertTrue(first.handle(ahead))
        self.clock.ms = NOW + 1
        self.assertFalse(start().handle(ahead))

    def test_stale_future_and_from_before_the_start(self):
        self.assertFalse(self.collector.handle(packet(1, t_ms=NOW - 1)))
        self.assertFalse(self.collector.handle(packet(2, t_ms=NOW + c.MAX_FUTURE_MS + 1)))
        self.clock.ms = NOW + c.MAX_AGE_MS + 1
        self.assertFalse(self.collector.handle(packet(3)))
        self.assertEqual((2, 1), (self.collector.counts["stale"], self.collector.counts["future"]))

    def test_accepted_forms(self):
        for number, changes in enumerate(({}, {"addr": "bd-00000001"},
                                          {"radio": "wifi", "ch": 5180, "addr": "0a:0b:0c:0d:0e:0f"},
                                          {"dist_ft": 1000, "std_ft": 736.83, "rssi": -127})):
            self.assertTrue(self.collector.handle(packet(number, **changes)), changes)

    def test_every_key_type_and_bound(self):
        bad = {
            "node_id": [1, None, "bd-0A1B2C3D", "bd-0a1b2c3", "bd-0a1b2c3d\n"],
            "t_ms": [-1, 1.5, str(NOW), True, 2**60],
            "tier": [2, 4, 3.0, "3"],
            "radio": ["gps", None, ["ble"]],
            "addr": [None, 5, "", "02:00:00:00:00", "02:00:00:00:00:01 ", "x" * 100],
            "rssi": [0, -128, -70.0, False, None],
            "dist_ft": [0.29, 1000.1, "9", True, 10**400, None],
            "std_ft": [0, -1, 1001, None],
            "ch": [0, 2412],
        }
        for key, values in bad.items():
            for value in values:
                self.assertIsNone(c.parse(reading(**{key: value})), (key, value))
        for changes in ({"ch": None}, {"ch": 1999}, {"ch": 2412.0}, {"ch": 2412, "addr": "bd-00000001"}):
            self.assertIsNone(c.parse(reading(**({"radio": "wifi"} | changes))), changes)

    def test_malformed_json(self):
        good = reading()
        missing = json.loads(good)
        del missing["ch"]
        for text in (b"", b"[]", b"null", b"\xff", good[:-1], good.decode().encode("utf-16"),
                     json.dumps(missing).encode(), reading(extra=1), b'{"ch":null,' + good[1:],
                     good.replace(b'"dist_ft":9.04', b'"dist_ft":NaN'),
                     good.replace(b'"dist_ft":9.04', b'"dist_ft":1e999'), b"[" * 900):
            self.assertIsNone(c.parse(text), text[:40])

    def test_rate_and_memory_are_bounded(self):
        with mock.patch.multiple(c, BURST=3, RATE=1, MAX_PAIRS=2, PER_PAIR=2):
            collector = self.clock.make()
            kept = [collector.handle(packet(n, addr=f"bd-{n:08x}")) for n in range(4)]
            self.assertEqual([True, True, True, False], kept)
            self.assertEqual({"bd-00000001", "bd-00000002"}, {addr for _, addr in collector.recent()})
            self.clock.s += 3
            for n in range(5, 8):
                self.assertTrue(collector.handle(packet(n, t_ms=NOW + n)))
            self.assertEqual([NOW + 6, NOW + 7],
                             [r.t_ms for r in collector.recent()[("bd-0a1b2c3d", "02:00:00:00:00:01")]])

    def test_full_nonce_store_refuses_and_forgets_nothing(self):
        with mock.patch.object(c, "MAX_NONCES", 1):
            self.assertTrue(self.collector.handle(packet(1)))
            self.assertFalse(self.collector.handle(packet(2)))
            self.assertFalse(self.collector.handle(packet(1)))
        self.assertEqual((1, 1), (self.collector.counts["rate_limited"], self.collector.counts["replay"]))

    def test_recent_filters_by_age_and_orders(self):
        self.clock.ms = NOW + 20_000
        for number, offset in enumerate((19_000, 15_000, 1_000)):
            self.assertTrue(self.collector.handle(packet(number, t_ms=NOW + offset)))
        (found,) = self.collector.recent().values()
        self.assertEqual([NOW + 15_000, NOW + 19_000], [r.t_ms for r in found])


class Calibration(unittest.TestCase):
    """Made-up corner captures from a target in front of a made-up screen."""
    SIZE = {"w_ft": 4.722, "h_ft": 2.656}

    def setUp(self):
        self.clock = Clock()
        self.collector = self.clock.make()
        self.number = 0

    def send(self, corner, **changes):
        self.number += 1
        values = {"corner": corner, "t_ms": self.clock.ms} | self.SIZE | changes
        return self.collector.handle(packet(self.number, **values))

    def scan(self, *corners, **changes):
        for corner in corners:
            self.clock.s += 10
            for _ in range(3):
                self.assertTrue(self.send(corner, **changes))

    def held(self, corner):
        return [r for r in self.collector.calibration("bd-0a1b2c3d") if r.corner == corner]

    def test_keys_come_together_and_are_bounded(self):
        for changes in ({"corner": 0}, {"corner": 5}, {"corner": 1.0}, {"corner": True}, {"w_ft": 0},
                        {"w_ft": 101}, {"h_ft": -1}, {"h_ft": "2"}, {"w_ft": None}):
            self.assertFalse(self.send(changes.pop("corner", 1), **changes), changes)
        for missing in ("corner", "w_ft", "h_ft"):
            values = {"corner": 1} | self.SIZE
            del values[missing]
            self.assertIsNone(c.parse(reading(**values)), missing)
        self.assertEqual(9, self.collector.counts["bad_reading"])

    def test_kept_apart_from_live_readings(self):
        self.scan(1)
        self.assertEqual({}, self.collector.recent())
        self.assertEqual(3, len(self.held(1)))
        self.assertTrue(self.collector.handle(packet(500)))
        self.assertEqual(3, len(self.held(1)))
        self.assertEqual(4, self.collector.counts["accepted"])

    def test_rescan_replaces_and_a_new_size_clears(self):
        self.scan(1, 2)
        self.scan(1, rssi=-50)
        self.assertEqual([-50] * 3, [r.rssi for r in self.held(1)])
        self.assertEqual(3, len(self.held(2)))
        self.scan(3, w_ft=5.0)
        self.assertEqual(([], [], 3), (self.held(1), self.held(2), len(self.held(3))))

    def test_anchors_need_four_corners_and_use_the_rssi_tier(self):
        self.scan(1, 2, 3)
        self.assertEqual({}, self.collector.anchors("bd-0a1b2c3d"))
        self.scan(4)
        with mock.patch.object(c.calibrate, "solve_anchors", wraps=c.calibrate.solve_anchors) as solve:
            found = self.collector.anchors("bd-0a1b2c3d")
        readings, width, height = solve.call_args.args
        self.assertEqual((4.722, 2.656), (width, height))
        self.assertEqual({c.calibrate.RSSI}, {r.tier for r in readings})
        self.assertEqual({0, 1, 2, 3}, {r.corner for r in readings})
        self.assertEqual([("ble", "02:00:00:00:00:01")], list(found))
        self.assertEqual(c.calibrate.RSSI, found["ble", "02:00:00:00:00:01"].tier)
        self.assertEqual({}, self.collector.anchors("bd-ffffffff"))

    def test_calibration_memory_is_bounded(self):
        for n in range(c.MAX_CAL_ADDRS + 5):
            self.send(1, addr=f"02:00:00:00:{n // 256:02x}:{n % 256:02x}")
        for _ in range(c.PER_PAIR + 5):
            self.send(1, addr="02:00:00:00:00:00")
        held = self.held(1)
        self.assertEqual(c.MAX_CAL_ADDRS, len({r.addr for r in held}))
        self.assertEqual(c.PER_PAIR, sum(r.addr == "02:00:00:00:00:00" for r in held))
        for n in range(c.MAX_CAL_NODES + 1):
            self.send(1, node_id=f"bd-0000000{n}")
        self.assertEqual([], self.collector.calibration("bd-0a1b2c3d"))
        self.assertEqual([], self.collector.calibration("bd-00000000"))
        self.assertEqual(1, len(self.collector.calibration("bd-00000001")))


class Sockets(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.collector = self.clock.make()
        self.session = c.WebSocket(self.collector)

    def test_handshake(self):
        self.assertEqual(b"", self.session.feed(REQUEST[:20]))
        response = self.session.feed(REQUEST[20:])
        self.assertTrue(response.startswith(b"HTTP/1.1 101 "))
        self.assertIn(b"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n", response)
        self.assertFalse(self.session.closed)

    def test_origin_is_refused(self):
        for line in (b"Origin: http://127.0.0.1:18869", b"ORIGIN: null", b"origin:",
                     b"Sec-WebSocket-Origin: x"):
            session = c.WebSocket(self.collector)
            sent = session.feed(REQUEST[:-2] + line + b"\r\n\r\n" + masked(packet()))
            self.assertTrue(sent.startswith(b"HTTP/1.1 403 "), line)
            self.assertTrue(session.closed)
        self.assertEqual(0, self.collector.counts["accepted"])

    def test_other_bad_requests(self):
        for bad in (REQUEST.replace(b"GET", b"POST"), REQUEST.replace(b"Version: 13", b"Version: 8"),
                    REQUEST.replace(WS_KEY.encode(), base64.b64encode(b"short")),
                    REQUEST.replace(b"Upgrade: websocket\r\n", b""),
                    REQUEST.replace(b"Host:", b" Host:"), REQUEST.replace(b"/beacon", b"/\xff")):
            session = c.WebSocket(self.collector)
            self.assertTrue(session.feed(bad).startswith(b"HTTP/1.1 400 "), bad)
            self.assertTrue(session.closed)
        session = c.WebSocket(self.collector)
        self.assertEqual(b"", session.feed(b"G" * (c.MAX_HEADER + 1)))
        self.assertTrue(session.closed)

    def test_messages_split_joined_and_fragmented(self):
        first, second = packet(1), packet(2)
        stream = (REQUEST + masked(first) + masked(second[:30], fin=False) + masked(b"hi", opcode=9)
                  + masked(second[30:], opcode=0))
        sent = b"".join(self.session.feed(stream[i:i + 7]) for i in range(0, len(stream), 7))
        self.assertEqual(2, self.collector.counts["accepted"])
        self.assertTrue(sent.endswith(c.frame(10, b"hi")))
        self.assertEqual(c.frame(8, b"\x03\xe8"), self.session.feed(masked(b"", opcode=8)))
        self.assertTrue(self.session.closed)

    def test_bad_frames_close(self):
        cases = ((b"\x82\x01x", 1002), (masked(b"x", opcode=1), 1003), (masked(b"x", opcode=0), 1002),
                 (masked(b"x", opcode=3), 1002), (masked(b"x", opcode=9, fin=False), 1002),
                 (masked(bytes(c.MAX_MESSAGE + 1))[:8], 1009), (b"\x82\xff" + bytes(12), 1009),
                 (masked(bytes(600), fin=False) + masked(bytes(600), opcode=0), 1009))
        for data, code in cases:
            session = c.WebSocket(self.collector)
            session.feed(REQUEST)
            self.assertEqual(c.frame(8, code.to_bytes(2, "big")), session.feed(data), data[:12])
            self.assertTrue(session.closed)
            self.assertFalse(session.buffer)

    def test_frame_flood_closes(self):
        with mock.patch.multiple(c, BURST=2, RATE=1):
            session = c.WebSocket(self.collector)
        session.feed(REQUEST)
        with mock.patch.multiple(c, BURST=2, RATE=1):
            sent = session.feed(masked(b"", opcode=9) * 3)
        self.assertTrue(sent.endswith(c.frame(8, (1008).to_bytes(2, "big"))))


class Stream:
    def __init__(self, *chunks):
        self.chunks, self.sent, self.closed = list(chunks), bytearray(), False

    def setblocking(self, flag):
        self.blocking = flag

    def recv(self, size):
        return self.chunks.pop(0)

    def send(self, data):
        self.sent += data
        return len(data)

    def close(self):
        self.closed = True


class Selector:
    def __init__(self):
        self.registered, self.ready = set(), []

    def register(self, stream, events):
        self.registered.add(stream)

    def unregister(self, stream):
        self.registered.remove(stream)

    def select(self, timeout):
        ready, self.ready = self.ready, []
        return [(SimpleNamespace(fileobj=stream), 1) for stream in ready]


class Loop(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.collector = self.clock.make()
        self.udp, self.listener, self.selector = Stream(), Stream(), Selector()
        self.server = c.Server(self.collector, self.udp, self.listener, self.selector)

    def step(self, *ready):
        self.selector.ready = list(ready)
        self.server.step()

    def connect(self, stream):
        self.listener.accept = lambda: (stream, None)
        self.step(self.listener)

    def test_datagrams(self):
        self.udp.recvfrom = lambda size: (packet(), ("127.0.0.1", 1))
        self.step(self.udp)
        self.udp.recvfrom = mock.Mock(side_effect=OSError)
        self.step(self.udp)
        self.assertEqual((1, 1), (self.collector.counts["accepted"], self.collector.counts["bad_packet"]))

    def test_connection_limit_and_end_of_stream(self):
        streams = [Stream(REQUEST, masked(packet(n)), b"") for n in range(c.MAX_CONNECTIONS)]
        for stream in streams:
            self.connect(stream)
            self.step(stream)
            self.step(stream)
        refused = Stream()
        self.connect(refused)     # every slot has had a packet accepted
        self.assertTrue(refused.closed)
        self.assertEqual(c.MAX_CONNECTIONS, len(self.server.clients))
        self.step(streams[0])
        self.assertTrue(streams[0].closed)
        self.assertNotIn(streams[0], self.selector.registered)

    def test_an_upgrade_without_a_packet_does_not_hold_a_slot_for_long(self):
        silent = Stream(REQUEST)
        self.connect(silent)
        self.step(silent)
        self.clock.s += 30
        self.step()
        self.assertTrue(silent.closed)

    def test_full_slots_give_way_to_a_new_connection_until_packets_are_accepted(self):
        proven = Stream(REQUEST, masked(packet()))
        self.connect(proven)
        self.step(proven)
        self.step(proven)
        silent = [Stream(REQUEST) for _ in range(c.MAX_CONNECTIONS - 1)]
        for stream in silent:
            self.connect(stream)
            self.step(stream)
        newcomer = Stream()
        self.connect(newcomer)
        self.assertIn(newcomer, self.server.clients)
        self.assertEqual([True] + [False] * (len(silent) - 1), [s.closed for s in silent])
        self.assertFalse(proven.closed)
        self.assertEqual(c.MAX_CONNECTIONS, len(self.server.clients))

    def test_deadlines_move_only_for_accepted_packets(self):
        slow, live = Stream(b"GET "), Stream(REQUEST, masked(packet()), masked(b"", opcode=9))
        self.connect(slow)
        self.connect(live)
        self.step(slow, live)
        self.clock.s += c.FIRST_PACKET_S + 1
        self.step(live)
        self.assertTrue(slow.closed)
        self.assertEqual(1, self.collector.counts["accepted"])
        self.clock.s += c.IDLE_S - 1
        self.step(live)     # a ping does not extend it
        self.assertFalse(live.closed)
        self.clock.s += 2
        self.step()
        self.assertTrue(live.closed)

    def test_refusal_is_sent_before_closing_and_unread_replies_are_bounded(self):
        browser = Stream(REQUEST[:-2] + b"Origin: null\r\n\r\n")
        self.connect(browser)
        self.step(browser)
        self.assertTrue(browser.sent.startswith(b"HTTP/1.1 403 ") and browser.closed)
        deaf = Stream(REQUEST, *[masked(bytes(125), opcode=9) * 30] * 3)
        deaf.send = mock.Mock(side_effect=BlockingIOError)
        self.connect(deaf)
        for _ in range(3):
            if deaf in self.server.clients:
                self.step(deaf)
        self.assertTrue(deaf.closed)


HELLO = {"hello": 1, "node_id": "bd-0a1b2c3d"}
LIST = (("wifi", "02:00:00:00:00:0A"), ("ble", "bd-00000001"))


def hello(number=0, **changes):
    data = HELLO | {"t_ms": NOW} | changes
    return seal(KEY, number.to_bytes(16, "big"), json.dumps(data, separators=(",", ":")).encode())


def opened(message, key=KEY):
    """The phone's side of a PC message: (frame payload) -> plaintext object, or None."""
    enc, mac = c._mac(key, b"beacon-down-enc"), c._mac(key, b"beacon-down-mac")
    found = c.unseal(enc, mac, message, b"BDT1")
    return None if found is None else json.loads(found[1])


def payload(sent):
    """The payload of one unmasked server frame."""
    assert sent[0] == 0x82 and not sent[1] & 0x80
    if sent[1] == 126:
        assert len(sent) == 4 + int.from_bytes(sent[2:4], "big")
        return sent[4:]
    assert len(sent) == 2 + sent[1]
    return sent[2:]


class Targets(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.collector = self.clock.make()
        self.collector.targets = LIST
        self.session = c.WebSocket(self.collector)
        self.session.feed(REQUEST)

    def test_hello_gets_the_list_bound_to_it(self):
        sent = self.session.feed(masked(hello(7)))
        self.assertEqual({"re": (7).to_bytes(16, "big").hex(), "targets": [list(t) for t in LIST]},
                         opened(payload(sent)))
        self.assertIsNone(opened(payload(sent), bytes(16)))
        self.assertEqual((1, 1, 0), (self.session.kept, self.collector.counts["hello"],
                                     self.collector.counts["accepted"]))
        self.assertEqual({}, self.collector.recent())

    def test_nothing_is_sent_to_a_peer_without_the_key(self):
        forged = seal(bytes(16), bytes(16), json.dumps(HELLO | {"t_ms": NOW}).encode())
        for message in (forged, hello(1, t_ms=NOW - 1), hello(2, hello=2), hello(3, hello=True),
                        hello(4, node_id="x"), hello(5, extra=1), packet(6)):
            self.assertEqual(b"", self.session.feed(masked(message)))
        self.assertEqual(c.frame(10, b""), self.session.feed(masked(b"", opcode=9)))

    def test_a_replayed_hello_gets_nothing(self):
        self.assertTrue(self.session.feed(masked(hello())))
        other = c.WebSocket(self.collector)
        other.feed(REQUEST)
        self.assertEqual(b"", other.feed(masked(hello())))
        self.assertEqual(1, self.collector.counts["replay"])

    def test_one_reply_for_hellos_that_arrive_together(self):
        sent = self.session.feed(b"".join(masked(hello(n)) for n in range(40)))
        self.assertEqual((39).to_bytes(16, "big").hex(), opened(payload(sent))["re"])

    def test_directions_cannot_be_reflected(self):
        down = payload(self.session.feed(masked(hello())))
        self.assertEqual(b"BDT1", down[:4])
        for reflected in (down, b"BDB1" + down[4:]):
            self.assertFalse(self.collector.handle(reflected))
        self.assertEqual(2, self.collector.counts["bad_packet"])
        self.assertIsNone(opened(hello(9)))
        self.assertIsNone(opened(b"BDT1" + hello(9)[4:]))

    def test_the_list_is_bounded(self):
        self.collector.targets = tuple(("wifi", f"02:00:00:00:00:{n:02X}") for n in range(40))
        down = payload(self.session.feed(masked(hello())))
        self.assertEqual(c.MAX_TARGETS, len(opened(down)["targets"]))
        self.assertLessEqual(len(down), c.MAX_MESSAGE)

    def test_no_list_yet_is_said_with_an_empty_one(self):
        self.collector.targets = ()
        self.assertEqual([], opened(payload(self.session.feed(masked(hello()))))["targets"])


class Scanning(unittest.TestCase):
    def test_strongest_fifteen_once_each(self):
        heard = [("wifi", f"02:00:00:00:00:{n:02x}", -90 + n) for n in range(20)]
        heard += [("wifi", "02:00:00:00:00:00", -20), ("ble", "02:00:00:00:00:13", -30),
                  ("ble", "02:00:00:00:00:99", 0), ("ble", "nonsense", -10), ("gps", "02:00:00:00:00:01", -10)]
        found = c.rank(heard)
        self.assertEqual(15, len(found))
        self.assertEqual((("wifi", "02:00:00:00:00:00"), ("ble", "02:00:00:00:00:13")), found[:2])
        self.assertNotIn(("wifi", "02:00:00:00:00:01"), found)
        self.assertEqual(len(found), len(set(found)))

    def test_a_radio_that_is_unavailable_is_named_and_the_other_used(self):
        def wifi(request=False):
            return [("wifi", "02:00:00:00:00:01", -50)]

        def ble():
            raise ImportError("secret 02:00:00:00:00:02")

        found, missing = c.scan(wifi, ble, pause=lambda s: None)
        self.assertEqual((("wifi", "02:00:00:00:00:01"),), found)
        self.assertEqual(["Bluetooth (ImportError)"], missing)
        found, missing = c.scan(mock.Mock(side_effect=OSError), lambda: [], pause=lambda s: None)
        self.assertEqual(((), ["Wi-Fi (OSError)"]), (found, missing))

    def test_wifi_rows_become_recent_addresses(self):
        rows = [(bytes.fromhex("0200000000ab"), "name", 5180, -40, 1000.0, b"", {}),
                (bytes.fromhex("0200000000cd"), "old", 5180, -40, 900.0, b"", {})]
        with mock.patch("airwaves.sample", return_value=(rows, None)) as sample, \
                mock.patch.object(c.time, "time", return_value=1010.0):
            self.assertEqual([("wifi", "02:00:00:00:00:AB", -40)], c.scan_wifi(True))
        sample.assert_called_once_with(True)

    def test_ble_is_read_through_bleak_and_beacons_by_their_id(self):
        def advert(rssi, makers=()):
            return None, SimpleNamespace(rssi=rssi, manufacturer_data=dict(makers))

        class Scanner:
            @staticmethod
            async def discover(timeout, return_adv):
                return {"02:00:00:00:00:01": advert(-60),
                        "02:00:00:00:00:02": advert(-70, {0xFFFF: b"BD\x01\x0a\x1b\x2c\x3d"})}

        def run(coroutine):
            try:
                coroutine.send(None)
            except StopIteration as done:
                return done.value

        with mock.patch.dict("sys.modules", {"bleak": SimpleNamespace(BleakScanner=Scanner)}), \
                mock.patch("asyncio.run", run):
            self.assertEqual([("ble", "02:00:00:00:00:01", -60), ("ble", "bd-0a1b2c3d", -70)], c.scan_ble())

    def test_the_last_list_is_kept_and_only_counts_are_printed(self):
        collector = Clock().make()
        results = [(LIST, []), ((), ["Wi-Fi (OSError)"])]
        stop = SimpleNamespace(is_set=lambda: not results, wait=lambda s: None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            c.keep_scanning(collector, stop, lambda: results.pop(0))
        self.assertEqual(LIST, collector.targets)
        self.assertNotIn("02:00", out.getvalue())
        self.assertNotIn("bd-", out.getvalue())
        self.assertIn("targets=2", out.getvalue())
        self.assertIn("Wi-Fi (OSError)", out.getvalue())


class Command(unittest.TestCase):
    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = c.main(list(argv))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue()

    def test_key_file(self):
        path = Path("made-up.key").resolve()
        path.write_text(" ".join(KEY.hex()[i:i + 8] for i in range(0, 32, 8)) + "\n", encoding="ascii")
        self.assertEqual(KEY, c.load_key(path))
        for bad in (b"ab" * 15, b"ab" * 16 + b"c", b"zz" * 16, b"ab" * 600, b""):
            path.write_bytes(bad)
            code, out = self.run_main(str(path))
            self.assertEqual(2, code)
            self.assertNotIn("abab", out)
            self.assertNotIn("zz", out)
        path.unlink()
        self.assertEqual(2, self.run_main(str(path))[0])

    def test_no_option_to_listen_elsewhere(self):
        self.assertEqual("127.0.0.1", c.HOST)
        for extra in (["--host", "0.0.0.0"], ["--bind=0.0.0.0"], ["--port", "1"]):
            self.assertEqual(2, self.run_main("made-up.key", *extra)[0])
        self.assertEqual((18871, 18872), (c.UDP_PORT, c.WS_PORT))

    def test_summary_is_counts_only(self):
        collector = Clock().make()
        collector.handle(packet())
        self.assertRegex(c.summary(collector.counts), r"\A(?:[a-z_]+=\d+ ?)+\Z")


if __name__ == "__main__":
    unittest.main()
