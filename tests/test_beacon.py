"""Synthetic beacon tests. No device, network, adb, build or real key.

The Java is not compiled or run here. The Java and Build.ps1 cases read source
text, so they cannot show that the app builds, encrypts correctly or what a
device enforces. The packet cases exercise a Python reference of the wire
format, which a later PC collector must match.
"""
import hashlib
import hmac
import json
import math
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEACON = ROOT / "Beacon"
ANDROID = "{http://schemas.android.com/apk/res/android}"
KEY = bytes.fromhex("00112233445566778899aabbccddeeff")
NONCE = bytes(range(16))
KEYS = ["node_id", "t_ms", "tier", "radio", "addr", "rssi", "dist_ft", "std_ft", "ch"]
PLAIN = (b'{"node_id":"bd-0a1b2c3d","t_ms":1700000000000,"tier":3,"radio":"ble",'
         b'"addr":"02:00:00:00:00:01","rssi":-70,"dist_ft":9.04,"std_ft":6.66,"ch":null}')
VECTOR = (
    "42444231000102030405060708090a0b0c0d0e0fb25b6f733c0011abd29e7a6c68d481b6ffb705a64dd64831278fe807"
    "6a789ba06f550dede0f712387816a2701727ab49f0141469a458ec38aebb77f3a6018a91843dc5a2aa1541ffdb187aab"
    "7c39256db96a66f83f2a27042509a0234dc74cec11b344c72b29317a8fc97c22aed6ca4c3c777d48f74369216912f006"
    "49795d4a097571f2541064463afeb969d7d0c95c27f6e4a164f80a437b7fd3bc0af6827a2d8b60fc1c8b256538ca5524"
    "a0f43b9fb4e4"
)


def code(name):
    return re.sub(r"(?<!:)//[^\n]*|/\*.*?\*/", "", (BEACON / name).read_text(encoding="utf-8"), flags=re.S)


def mac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def xor(key, nonce, data):
    enc = mac(key, b"beacon-enc")
    stream = b"".join(mac(enc, nonce + i.to_bytes(4, "big")) for i in range((len(data) + 31) // 32))
    return bytes(a ^ b for a, b in zip(data, stream))


def seal(key, nonce, plain):
    body = b"BDB1" + nonce + xor(key, nonce, plain)
    return body + mac(mac(key, b"beacon-mac"), body)


def unseal(key, datagram):
    if len(datagram) < 52 or datagram[:4] != b"BDB1":
        raise ValueError("not a beacon packet")
    body, tag = datagram[:-32], datagram[-32:]
    if not hmac.compare_digest(tag, mac(mac(key, b"beacon-mac"), body)):
        raise ValueError("bad tag")
    return xor(key, body[4:20], body[20:])


class Manifest(unittest.TestCase):
    def setUp(self):
        self.root = ET.parse(BEACON / "AndroidManifest.xml").getroot()

    def test_exact_permissions(self):
        found = {(p.get(ANDROID + "name").removeprefix("android.permission."), p.get(ANDROID + "maxSdkVersion"))
                 for p in self.root.findall("uses-permission")}
        plain = ("INTERNET ACCESS_NETWORK_STATE ACCESS_WIFI_STATE CHANGE_WIFI_STATE ACCESS_COARSE_LOCATION "
                 "ACCESS_FINE_LOCATION ACCESS_BACKGROUND_LOCATION BLUETOOTH_SCAN BLUETOOTH_ADVERTISE "
                 "BLUETOOTH_CONNECT POST_NOTIFICATIONS FOREGROUND_SERVICE FOREGROUND_SERVICE_LOCATION "
                 "FOREGROUND_SERVICE_CONNECTED_DEVICE RECEIVE_BOOT_COMPLETED SYSTEM_ALERT_WINDOW WAKE_LOCK")
        self.assertEqual({(n, None) for n in plain.split()} | {("BLUETOOTH", "30"), ("BLUETOOTH_ADMIN", "30")}, found)

    def test_only_the_launcher_is_exported(self):
        app = self.root.find("application")
        self.assertEqual("false", app.get(ANDROID + "allowBackup"))
        self.assertEqual({("service", ".BeaconService", "false"), ("receiver", ".BootReceiver", "false"),
                          ("activity", ".MainActivity", "true")},
                         {(c.tag, c.get(ANDROID + "name"), c.get(ANDROID + "exported")) for c in app})
        self.assertEqual(["android.intent.category.LAUNCHER"],
                         [c.get(ANDROID + "name") for c in app.iter("category")])
        self.assertEqual("location|connectedDevice", app.find("service").get(ANDROID + "foregroundServiceType"))

    def test_package_and_versions(self):
        self.assertEqual("local.beacondesk.beacon", self.root.get("package"))
        sdk = self.root.find("uses-sdk")
        self.assertEqual(("28", "35"), (sdk.get(ANDROID + "minSdkVersion"), sdk.get(ANDROID + "targetSdkVersion")))


class WireFormat(unittest.TestCase):
    def test_round_trip(self):
        sealed = seal(KEY, NONCE, PLAIN)
        self.assertEqual(4 + 16 + len(PLAIN) + 32, len(sealed))
        self.assertNotIn(b"02:00:00", sealed)
        self.assertEqual(PLAIN, unseal(KEY, sealed))
        self.assertEqual(KEYS, list(json.loads(unseal(KEY, sealed))))

    def test_tampering_and_wrong_key_are_rejected(self):
        sealed = seal(KEY, NONCE, PLAIN)
        for index in (0, 4, 20, len(sealed) - 1):
            changed = bytearray(sealed)
            changed[index] ^= 1
            with self.assertRaises(ValueError):
                unseal(KEY, bytes(changed))
        for bad in (sealed[:-1], sealed[:40], b""):
            with self.assertRaises(ValueError):
                unseal(KEY, bad)
        with self.assertRaises(ValueError):
            unseal(bytes(16), sealed)

    def test_sample_follows_the_documented_estimate(self):
        sample = json.loads(PLAIN)
        feet = 3.28084 * 10 ** ((-59 - sample["rssi"]) / 25)
        self.assertEqual(round(feet, 2), sample["dist_ft"])
        self.assertEqual(round(max(3, feet * math.log(10) * 8 / 25), 2), sample["std_ft"])
        packet = code("Packet.java")
        for text in ("BLE_RSSI_AT_1M = -59.0", "BLE_EXPONENT = 2.5", "WIFI_RSSI_AT_1M = -40.0",
                     "WIFI_EXPONENT = 3.0", "SHADOW_DB = 8.0", "MIN_STD_FT = 3.0"):
            self.assertIn(text, packet)

    def test_fixed_vector(self):
        self.assertEqual(VECTOR, seal(KEY, NONCE, PLAIN).hex())


class JavaSource(unittest.TestCase):
    def test_same_magic_labels_and_crypto_order(self):
        packet = code("Packet.java")
        for text in ('"BDB1"', '"beacon-enc"', '"beacon-mac"', '"HmacSHA256"', "new byte[16]",
                     "ByteBuffer.allocate(4).putInt(block)", ".put(magic).put(nonce).put(body).put(tag)"):
            self.assertIn(text, packet)
        self.assertRegex(packet, r"encrypt\.update\(nonce\);\s*encrypt\.update\(ByteBuffer")
        self.assertRegex(packet, r"authenticate\.update\(magic\);\s*authenticate\.update\(nonce\);\s*"
                                 r"authenticate\.update\(body\);")

    def test_payload_is_encrypted_with_a_fresh_nonce_and_separate_keys(self):
        packet = code("Packet.java")
        for line in ('encrypt = hmac(derive(key, "beacon-enc"));',
                     'authenticate = hmac(derive(key, "beacon-mac"));',
                     "random.nextBytes(nonce);",
                     "body[offset] = (byte) (plain[offset] ^ stream[i]);"):
            self.assertIn(line, packet)

    def test_same_json_keys_in_order(self):
        body = code("Packet.java").split("static String json(", 1)[1]
        self.assertEqual(KEYS, re.findall(r'\\"(\w+)\\":', body))

    def test_only_literal_private_addresses(self):
        setup = code("Setup.java")
        allowed = re.search(r"boolean allowed = (.*?);", setup, re.S).group(1)
        self.assertEqual("part[0] == 10 || part[0] == 127 "
                         "|| (part[0] == 172 && part[1] >= 16 && part[1] <= 31) "
                         "|| (part[0] == 192 && part[1] == 168) "
                         "|| (part[0] == 169 && part[1] == 254)", " ".join(allowed.split()))
        for text in ("if (!allowed) return null;", "DEFAULT_PORT = 18871"):
            self.assertIn(text, setup)
        for path in BEACON.glob("*.java"):
            self.assertNotRegex(code(path.name), r"getByName|getAllByName|InetSocketAddress|java\.net\.URL", path.name)

    def test_nothing_runs_before_setup_and_start(self):
        self.assertIn('getBoolean("enabled", false) && configured(context)', code("Setup.java"))
        service = code("BeaconService.java")
        self.assertLess(service.index("if (!Setup.ready(this))"), service.index("begin();"))
        self.assertIn("if (!Setup.ready(context)) return;", code("BootReceiver.java"))
        self.assertIn('putBoolean("enabled", false)', service)
        activity = code("MainActivity.java")
        self.assertIn('putBoolean("enabled", false)', activity)
        self.assertEqual(1, activity.count('putBoolean("enabled", true)'))

    def test_no_logging_and_no_caller_input(self):
        for path in BEACON.glob("*.java"):
            self.assertNotRegex(code(path.name), r"\bLog\.|System\.(out|err)|printStackTrace", path.name)
        self.assertNotRegex(code("MainActivity.java"), r"getIntent|onNewIntent|Extra\(")

    def test_heard_beacon_is_sent_by_node_id(self):
        radios = code("Radios.java")
        for text in ("getManufacturerSpecificData(0xFFFF)", "mark == null || mark.length != 7",
                     "mark[0] != 'B' || mark[1] != 'D' || mark[2] != 1", '"bd-%02x%02x%02x%02x"'):
            self.assertIn(text, radios)
        read = radios.split("private void readBle(", 1)[1].split("private void keepWifi(", 1)[0]
        self.assertIn("record == null", radios)
        # The throttle is keyed on what is sent, not on the changing MAC.
        self.assertIn("bleSeen.get(sent)", read)
        self.assertIn("bleSeen.put(sent, measured)", read)
        self.assertIn('queue("ble", sent,', read)

    def test_receiver_hears_only_protected_system_broadcasts(self):
        radios = code("Radios.java")
        self.assertEqual({"WifiManager.SCAN_RESULTS_AVAILABLE_ACTION", "BluetoothAdapter.ACTION_STATE_CHANGED",
                          "Intent.ACTION_SCREEN_ON", "Intent.ACTION_SCREEN_OFF"},
                         set(re.findall(r"filter\.addAction\(([\w.]+)\)", radios)))
        self.assertIn("Context.RECEIVER_EXPORTED", radios)
        self.assertNotIn("RECEIVER_NOT_EXPORTED", radios)
        tick = radios.split("private final Runnable tick", 1)[1].split("BroadcastReceiver changes", 1)[0]
        self.assertLess(tick.index("noticeAdapterOff();"), tick.index("keepAdvertising();"))

    def test_callbacks_are_stopped_before_a_retry(self):
        radios = code("Radios.java")
        self.assertRegex(radios, r"stopAdvertising\(\);\s*advertiser\.startAdvertising\(")
        self.assertRegex(radios, r"stopScan\(\);\s*scanner\.startScan\(")
        self.assertRegex(radios, r"void onStartFailure\(int errorCode\) \{\s*stopAdvertising\(\);")
        self.assertRegex(radios, r"void onScanFailed\(int errorCode\) \{\s*stopScan\(\);")
        # Stopping must not depend on the flags: a failed start or a missed toggle can leave one registered.
        self.assertNotIn("if (advertising && advertiser != null)", radios)
        self.assertNotIn("if (scanning && scanner != null)", radios)

    def test_sends_only_over_an_available_wifi_network(self):
        sender = code("Sender.java")
        self.assertIn("if (network != null) network.bindSocket(socket);", sender)
        self.assertIn("if (network == null && !address.isLoopbackAddress()) {", sender)
        self.assertIn("addTransportType(NetworkCapabilities.TRANSPORT_WIFI)", code("BeaconService.java"))
        # Losing one of two Wi-Fi networks must leave the other in use.
        self.assertIn("networks.add(value);", sender)
        self.assertIn("networks.remove(value);", sender)

    def test_boot_starts_the_service(self):
        self.assertIn("context.startForegroundService(new Intent(context, BeaconService.class));",
                      code("BootReceiver.java"))

    def test_advertising_is_restarted_periodically(self):
        radios = code("Radios.java")
        self.assertIn("ADVERTISE_REFRESH_MS = 10 * 60000", radios)
        self.assertIn("if (advertising && now - advertiseStartedAt < ADVERTISE_REFRESH_MS) return;", radios)
        self.assertIn("advertiseStartedAt = now;", radios)

    def test_screen_keeps_clear_of_system_bars_and_keyboard(self):
        activity = code("MainActivity.java")
        self.assertIn("setOnApplyWindowInsetsListener", activity)
        for kind in ("systemBars()", "displayCutout()", "ime()"):
            self.assertIn("WindowInsets.Type." + kind, activity)
        app = ET.parse(BEACON / "AndroidManifest.xml").getroot().find("application")
        self.assertEqual("adjustResize", app.find("activity").get(ANDROID + "windowSoftInputMode"))

    def test_warns_about_permission_removal_for_unused_apps(self):
        self.assertIn("!getPackageManager().isAutoRevokeWhitelisted()", code("MainActivity.java"))

    def test_build_script_takes_every_source(self):
        script = (BEACON / "Build.ps1").read_text(encoding="utf-8")
        self.assertIn("Get-ChildItem -Path $PSScriptRoot -Filter *.java", script)
        self.assertIn("+$sources)", script)
        self.assertEqual([], [p for p in BEACON.rglob("*.java")
                              if p.parent != BEACON and "build" not in p.relative_to(BEACON).parts])
        self.assertNotIn("keytool", script)


if __name__ == "__main__":
    unittest.main()
