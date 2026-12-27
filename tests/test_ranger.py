"""Ranger app source checks. Nothing is compiled or run here; see docs/RANGER.md to build.

The packet case fills the app's own JSON template with made-up values, seals it with a
Python reference of the wire format and hands it to collector.py. It cannot show that
the Kotlin encrypts, frames or measures correctly.
"""
import hashlib
import hmac
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import collector

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "Ranger" / "app"
MAIN = APP / "src" / "main"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def code(name):
    text = (MAIN / "java" / "local" / "beacondesk" / "ranger" / name).read_text(encoding="utf-8")
    return re.sub(r"(?<![:\"])//[^\n]*|/\*.*?\*/", "", text, flags=re.S)


def seal(key, nonce, plain):
    mac = lambda k, d: hmac.new(k, d, hashlib.sha256).digest()
    stream = b"".join(mac(mac(key, b"beacon-enc"), nonce + i.to_bytes(4, "big"))
                      for i in range((len(plain) + 31) // 32))
    body = b"BDB1" + nonce + bytes(a ^ b for a, b in zip(plain, stream))
    return body + mac(mac(key, b"beacon-mac"), body)


class RangerTests(unittest.TestCase):
    def test_manifest(self):
        root = ET.parse(MAIN / "AndroidManifest.xml").getroot()
        asked = {p.get(ANDROID + "name").rsplit(".", 1)[1] for p in root.findall("uses-permission")}
        self.assertEqual(asked, {"RANGING", "BLUETOOTH_SCAN", "ACCESS_COARSE_LOCATION",
                                 "ACCESS_FINE_LOCATION", "NEARBY_WIFI_DEVICES", "ACCESS_WIFI_STATE",
                                 "CHANGE_WIFI_STATE", "INTERNET", "ACCESS_LOCAL_NETWORK", "VIBRATE"})
        app = root.find("application")
        self.assertEqual(app.get(ANDROID + "allowBackup"), "false")
        # Foreground only.
        self.assertEqual([child.tag for child in app], ["activity"])

    def test_build_targets(self):
        text = (APP / "build.gradle.kts").read_text(encoding="utf-8")
        for line in ('applicationId = "local.beacondesk.ranger"', "minSdk = 36", "targetSdk = 37"):
            self.assertIn(line, text)

    def test_packet_template_is_what_the_collector_takes(self):
        core = code("Core.kt")
        template = re.search(r'return """(\{.*\})"""', core).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)":', template)), collector.KEYS)
        self.assertIn('$corners}"""', core)
        self.assertIn("const val WIRE_TIER = 3", core)
        for radio, ch, addr in (("ble", "null", "02:00:00:00:00:01"), ("ble", "null", "bd-0a1b2c3d"),
                                ("wifi", "5180", "02:00:00:00:00:02")):
            values = {"$nodeId": "bd-0a1b2c3d", "$tMs": "1700000000000", "$WIRE_TIER": "3",
                      "$radio": radio, "$addr": addr, "$rssi": "-70", "$dist": "9.04",
                      "$std": "6.66", '${ch ?: "null"}': ch, "$corners": ""}
            plain = template
            for name, value in values.items():
                plain = plain.replace(name, value)
            key = bytes(range(16))
            # The collector refuses times within 10 s of its start.
            now = [1699999900000]
            taker = collector.Collector(key, clock=lambda: now[0], monotonic=lambda: 0.0)
            now[0] = 1700000000000
            self.assertTrue(taker.handle(seal(key, bytes(16), plain.encode())), plain)

    def test_corner_keys_match_the_collector(self):
        core = code("Core.kt")
        added = re.search(r'val corners = .*?"""(.*?)"""', core, re.S).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)":', added)), collector.CAL_KEYS)
        for name, value in (("corner", "4"), ("wFt", "4.722"), ("hFt", "2.656")):
            added = added.replace("${at.%s}" % name, value).replace("$" + name, value)
        plain = ('{"node_id":"bd-0a1b2c3d","t_ms":1,"tier":3,"radio":"ble","addr":"02:00:00:00:00:01",'
                 '"rssi":-70,"dist_ft":9.04,"std_ft":6.66,"ch":null' + added + "}")
        self.assertEqual(4, collector.parse(plain.encode()).corner)

    def test_a_corner_is_sent_only_after_it_passes(self):
        ui = code("MainActivity.kt")
        # One call, inside passed(); an aborted or failed corner goes to retry(), which clears it.
        self.assertEqual(ui.count("sendCorner("), 2)
        passed = ui[ui.index("private fun passed()"):ui.index("private fun sendCorner(")]
        self.assertIn("sendCorner(corner", passed)
        retry = ui[ui.index("private fun retry("):ui.index("private fun passed()")]
        self.assertIn("records[corner].clear()", retry)
        self.assertNotIn("send", retry)
        # Hellos keep the connection inside the collector's idle limit.
        keep = int(re.search(r"KEEP_MS = ([\d_]+)L", code("Link.kt")).group(1))
        self.assertLess(keep, collector.IDLE_S * 1000)

    def test_hello_template_is_what_the_collector_answers(self):
        core = code("Core.kt")
        template = re.search(r'fun helloJson\(.*?"""(\{.*?\})"""', core, re.S).group(1)
        plain = template.replace("$nodeId", "bd-0a1b2c3d").replace("$tMs", "1700000000000")
        key = bytes(range(16))
        now = [1699999900000]
        taker = collector.Collector(key, clock=lambda: now[0], monotonic=lambda: 0.0)
        now[0] = 1700000000000
        taker.targets = (("ble", "bd-0a1b2c3d"), ("wifi", "02:00:00:00:00:AB"))
        nonce, hello = taker.take(seal(key, bytes(16), plain.encode()))
        self.assertTrue(hello)
        # The app's own patterns read what the collector writes.
        reply = re.search(r'val REPLY = Regex\("""(.*?)"""\)', core).group(1)
        entry = re.search(r'val ENTRY = Regex\("""(.*?)"""\)', core).group(1)
        down = collector.unseal(*(collector._mac(key, label) for label in (b"beacon-down-enc", b"beacon-down-mac")),
                                taker.listing(nonce), b"BDT1")[1].decode()
        answered, listed = re.fullmatch(reply, down).groups()
        self.assertEqual(nonce.hex(), answered)
        self.assertEqual([("ble", "bd-0a1b2c3d"), ("wifi", "02:00:00:00:00:AB")], re.findall(entry, listed))
        taker.targets = ()
        down = collector.unseal(*(collector._mac(key, label) for label in (b"beacon-down-enc", b"beacon-down-mac")),
                                taker.listing(nonce), b"BDT1")[1].decode()
        self.assertEqual("", re.fullmatch(reply, down).group(2))

    def test_the_list_is_verified_and_bounded(self):
        core = code("Core.kt")
        for text in ('"beacon-down-enc"', '"beacon-down-mac"', '"BDT1"', "MessageDigest.isEqual",
                     "const val MAX_REPLY = 1024\n", "const val MAX_TARGETS = 15\n"):
            self.assertIn(text, core)
        link = code("Link.kt")
        self.assertIn("MAX_REPLY", link)
        self.assertNotIn("available()", link)
        self.assertIn("0x82", link[link.index("private fun receive("):])

    def test_only_listed_addresses_are_recorded_and_sent(self):
        ui = code("MainActivity.kt")
        heard = ui[ui.index("private fun heard("):ui.index("private fun send(record")]
        self.assertLess(heard.index("listed(record)"), heard.index("records[corner].add(record)"))
        sending = ui[ui.index("private fun send(record"):ui.index("private fun wire(")]
        self.assertIn("if (!listed(record)) return", sending)
        self.assertIn("targetKey(record.radio, record.addr) in targets", ui)
        self.assertIn("enabled = gate == null && screen != null && targets.isNotEmpty()", ui)
        # A list that arrives during a calibration waits for the next one.
        self.assertIn("if (gate == null && done.none { it }) targets = list", ui)
        self.assertIn("of the PC's ${targets.size} devices", ui)
        self.assertIn("Too few packets", ui)

    def test_a_rescan_starts_itself(self):
        ui = code("MainActivity.kt")
        retry = ui[ui.index("private fun retry("):ui.index("private fun passed()")]
        self.assertIn("gate = StillGate(stillSeconds = StillGate.RESCAN_STILL_SECONDS)", retry)
        self.assertIn("vibrate", retry)
        start = ui[ui.index("private fun startCorner("):ui.index("private fun retry(")]
        self.assertIn("gate = StillGate()", start)

    def test_bottom_corners_are_scanned_upside_down(self):
        ui = code("MainActivity.kt")
        self.assertIn("SCREEN_ORIENTATION_REVERSE_PORTRAIT", ui)
        self.assertIn("&& shown < 2 &&", ui)
        self.assertIn("Phone upside down, its top edge resting on the floor", ui)
        self.assertIn("if (which < 2) at.y - phone.height else at.y", ui)
        # A turn must not restart the activity and lose the calibration.
        activity = ET.parse(MAIN / "AndroidManifest.xml").getroot().find("application/activity")
        self.assertIn("orientation", activity.get(ANDROID + "configChanges").split("|"))

    def test_seal_labels_and_order(self):
        core = code("Core.kt")
        for text in ('"beacon-enc"', '"beacon-mac"', '"BDB1".toByteArray() + nonce + body',
                     "ByteArray(16)", "putInt(i / 32)"):
            self.assertIn(text, core)

    def test_websocket_and_addresses(self):
        link = code("Link.kt")
        self.assertIn("0x82", link)
        self.assertNotIn("Origin:", link)
        self.assertIn('mutableStateOf("18872")', code("MainActivity.kt"))
        self.assertEqual(collector.WS_PORT, 18872)
        for rule in ("a == 127", "a == 10", "b in 16..31", "a == 192 && b == 168"):
            self.assertIn(rule, code("Core.kt"))

    def test_key_field_and_screen_are_protected(self):
        ui = code("MainActivity.kt")
        field = ui[ui.index("OutlinedTextField(keyText"):][:400]
        self.assertIn("KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false)", field)
        self.assertIn("window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)", ui)

    def test_still_gate_constants(self):
        core = code("Core.kt")
        for name, value in (("STILL_SECONDS", "0.8"), ("DWELL_SECONDS", "6.0"), ("STILL_ACCEL", "0.25"),
                            ("STILL_RATE", "0.12"), ("ABORT_ACCEL", "0.45"), ("ABORT_RATE", "0.25"),
                            ("ABORT_METRES", "0.05"), ("MAX_SAMPLE_GAP", "0.25"), ("MIN_PACKETS", "10"),
                            ("RESCAN_STILL_SECONDS", "0.3")):
            self.assertIn(f"const val {name} = {value}\n", core)
        self.assertIn("glide += accel * dt * DWELL_SECONDS", core)
        ui = code("MainActivity.kt")
        self.assertIn("Movement detected — hold still to rescan corner ${corner + 1}", ui)
        self.assertIn("TYPE_LINEAR_ACCELERATION", ui)
        self.assertIn("TYPE_GYROSCOPE", ui)

    def test_no_logging_or_saved_key(self):
        for name in ("Core.kt", "Link.kt", "Radios.kt", "PlatformRanging.kt", "MainActivity.kt"):
            self.assertNotRegex(code(name), r"\bLog\.|println|printStackTrace")
        ui = code("MainActivity.kt")
        self.assertEqual(ui.count("putString("), 1)  # the node id
        self.assertNotIn("rememberSaveable", ui)

    def test_unverified_api_stays_in_one_file(self):
        for name in ("Core.kt", "Link.kt", "Radios.kt", "MainActivity.kt"):
            self.assertNotIn("android.ranging", code(name))


if __name__ == "__main__":
    unittest.main()
