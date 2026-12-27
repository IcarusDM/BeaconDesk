# BeaconDesk Beacon

A thin Android app (`Beacon/`, package `local.beacondesk.beacon`) that turns a device into a BLE beacon and a listener, and sends what it hears to the PC. Solving and tuning belong on the PC.

**State: source only.** The Java compiles against android-35 (2026-12-27), but no APK has been built, installed or run. The PC collector ([COLLECTOR.md](COLLECTOR.md)) listens on the PC only; there is no LAN listener, so the beacon's Wi-Fi packets do not reach it yet.

## Setup (after an owner-approved build and install)

1. Open BeaconDesk Beacon and allow Location (precise), Nearby devices (Android 12+) and Notifications (Android 13+).
2. Enter the PC's private IPv4 address, the port (default 18871) and a key of at least 32 hex characters (an even number; spaces are ignored). The key is not shown again.
3. Press Start. When asked, choose "Allow all the time" for Location.
4. Turn on Location and Bluetooth if the screen says they are off.
5. Set the app to "not optimised" for battery.
6. Android 11+: press "App settings" and turn off "Pause app activity if unused" (called "Remove permissions if app isn't used" or "Manage app if unused" on some versions). Otherwise Android can take the permissions away from an app nobody opens. The screen warns while this is still on.
7. Optional: tick "Open this screen when the device starts" and allow "Display over other apps".

Start stays in force across restarts. Stop (on screen or in the notification) stops everything and it stays stopped. If the app is force-stopped, Android sends it no boot event until it is opened again. It resumes after the first unlock, not before.

## Permissions

| Permission | Why |
| --- | --- |
| `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION` | Android requires location for BLE and Wi-Fi scan results. |
| `ACCESS_BACKGROUND_LOCATION` | Scanning after a restart. Asked separately, as Android 11 requires. |
| `BLUETOOTH`, `BLUETOOTH_ADMIN` (to API 30) | Scan and advertise on Android 9 to 11. |
| `BLUETOOTH_SCAN`, `BLUETOOTH_ADVERTISE`, `BLUETOOTH_CONNECT` | The same on Android 12+. |
| `ACCESS_WIFI_STATE`, `CHANGE_WIFI_STATE` | Read and request Wi-Fi scans. |
| `ACCESS_NETWORK_STATE`, `INTERNET` | Find the Wi-Fi network and send UDP over it. |
| `POST_NOTIFICATIONS` | The running notification and resume prompts on Android 13+. |
| `FOREGROUND_SERVICE`, `..._LOCATION`, `..._CONNECTED_DEVICE` | Keep running in the background. |
| `RECEIVE_BOOT_COMPLETED` | Resume after a restart. |
| `SYSTEM_ALERT_WINDOW` | Only to open the screen at startup, if you allow it. Nothing is drawn over other apps. |
| `WAKE_LOCK` | Keep the processor and Wi-Fi awake while running. |

`NEARBY_WIFI_DEVICES` is not requested: Wi-Fi scan results need fine location, and this app uses no other nearby Wi-Fi feature.

The app could instead be made the home app to open at startup. It does not offer this, so the launcher is never taken over.

## Privacy and network

- The address must be a literal private (10/8, 172.16/12, 192.168/16), link-local or loopback IPv4. Names and public addresses are refused.
- Packets leave only over Wi-Fi, never mobile data (loopback excepted). The check is on the address range, not on which network it is: on another Wi-Fi network, encrypted packets still go to that private address there. A VPN may change the route or block sending. Press Stop when away from home.
- No SSIDs, device names or coordinates are sent. No distance or direction beyond the signal-strength estimate below.
- The key is kept in the app's private storage, with `allowBackup="false"`. On Android 12+ that does not stop device-to-device transfer on some makers' devices, so moving to a new device may copy the key and node id. Change the key, or clear the app's data on the copy, if that matters. Nothing is logged.

## Behaviour and limits

- BLE: low-latency scan, at most five readings a second per `addr` sent, restarted every 10 minutes and never more often than every 10 seconds.
- **Screen off:** Android stops unfiltered BLE scans. The app then scans with filters only, for BeaconDesk, Apple, Microsoft, Samsung and Google manufacturer data and Eddystone and Fast Pair services. Other devices are missed until the screen is on. "Keep the screen on" works only while the app's screen is showing.
- Wi-Fi: a scan is requested every 31 seconds (Android allows four in two minutes). Developer options may have "Wi-Fi scan throttling", which this app does not need changed. Wi-Fi is far too slow for tracking fast movement.
- The app listens for Wi-Fi scan results, Bluetooth on/off and screen on/off with a runtime receiver. It is exported so Bluetooth's own process can reach it; all four broadcasts are ones only the system can send.
- The advertisement is stopped and started again every 10 minutes, in case the Bluetooth stack dropped it silently.
- With more than one Wi-Fi network, packets use the newest one still available.
- Readings wait in a 256-entry queue; the oldest is dropped. They are dropped, not stored, without Wi-Fi.
- UDP is not confirmed. "Sent" means handed to the network, not received.
- Holding wake and Wi-Fi locks drains a phone battery. Leave a phone on power for long runs.

## Beacon advertisement

Manufacturer data, company id `0xFFFF`: `42 44` ("BD"), version `01`, then the 4 bytes of the node id (`bd-xxxxxxxx`). Not connectable, no device name.

## Wire format

One UDP datagram:

    "BDB1" (4 ASCII bytes) | nonce (16 random bytes) | ciphertext | tag (32 bytes)

- `K` is the key decoded from hex.
- `enc = HMAC-SHA256(K, "beacon-enc")`, `mac = HMAC-SHA256(K, "beacon-mac")`.
- Keystream block `i` (from 0) is `HMAC-SHA256(enc, nonce || uint32_be(i))`, XORed with the plaintext.
- `tag = HMAC-SHA256(mac, "BDB1" || nonce || ciphertext)`.

Two other messages use this format on the collector's WebSocket. They are for [Ranger](RANGER.md); the Beacon app sends neither.

- **Hello**, device to PC, sealed exactly as above: `{"hello":1,"node_id":"bd-xxxxxxxx","t_ms":...}`.
- **Device list**, PC to device: magic `BDT1` instead of `BDB1`, and `enc` and `mac` from the labels `"beacon-down-enc"` and `"beacon-down-mac"`, so neither side accepts its own messages sent back. The plaintext is `{"re":"<the hello's nonce, 32 hex>","targets":[["wifi","AA:BB:CC:DD:EE:FF"],["ble","bd-xxxxxxxx"]]}`, at most 15 entries and 1024 bytes. The receiver checks `re` against hellos it sent on that connection.

A collector must check the tag in constant time before decrypting. The format has no replay protection: the collector should remember recent nonces and reject old `t_ms`.

The plaintext is one UTF-8 JSON object with exactly these keys:

| Key | Meaning |
| --- | --- |
| `node_id` | `"bd-"` and 8 hex digits, random per install, shown on screen |
| `t_ms` | Unix time in ms of the measurement, from the scan result's own timestamp and the device clock |
| `tier` | 3 = RSSI estimate. Other values are reserved for later ranging methods |
| `radio` | `"ble"` or `"wifi"` |
| `addr` | MAC or BSSID as heard, or `bd-xxxxxxxx` for a heard BeaconDesk beacon (below) |
| `rssi` | dBm |
| `dist_ft` | estimate, below |
| `std_ft` | its uncertainty, below |
| `ch` | Wi-Fi primary frequency in MHz; `null` for BLE |

Estimate, log-distance model:

    dist_ft = 3.28084 * 10 ^ ((P1 - rssi) / (10 * n)), held to 0.3 ... 1000
    std_ft  = max(3, dist_ft * ln(10) * 8 / (10 * n))

BLE: `P1` = -59 dBm at 1 m, `n` = 2.5. Wi-Fi: `P1` = -40 dBm, `n` = 3.0. The 8 is an assumed 8 dB spread, so the uncertainty is about 74% (BLE) or 61% (Wi-Fi) of the distance. These constants are not calibrated. The PC should recompute from `rssi`.

Device clocks differ. A collector should compare each node's `t_ms` with its arrival time before combining nodes.

**Heard beacons.** When a BLE result carries the advertisement above (company `0xFFFF`, "BD", version 1, 4 id bytes), `addr` is the heard node's `bd-` id instead of its MAC. A collector tells the two apart by the `bd-` prefix, which only occurs with `radio` = `"ble"`. **The id is unauthenticated radio data:** anyone nearby can advertise any id, so a collector must treat it as a claim. Other BLE addresses can be random and can change.

## Device notes (all untested)

- **Echo Show 8 on LineageOS** (the owner confirmed the model on 2026-12-27; adb reports `crown`): the version is not recorded. Unknown: whether its Bluetooth can advertise (the screen says if not), how reliable its clock is, and whether boot and overlay behaviour match stock Android. No GPS or Google services are used. The screen scrolls on small displays.
- **Pixel 10 Pro:** newer Android may tighten background limits.

## Not covered

- `RangingManager` ranging needs SDK platform 36 or later, which is not installed. Adding it needs a new APK.
- No PC collector or LAN listener yet.

## Building

`Beacon/Build.ps1` is for a later build that the owner approves. It writes to `Beacon/build` and signs with the existing local key, without creating or printing it.
