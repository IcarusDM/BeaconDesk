# BeaconDesk Ranger

A foreground-only Android app (`Ranger/`, Kotlin and Compose, package `local.beacondesk.ranger`, minSdk 36, targetSdk 37) for a Pixel 10 Pro. It captures readings at the four corners of a TV, sends each corner to [the collector](COLLECTOR.md) as it passes, then streams passive readings. It claims no positions and no directions.

**State: compiles (2026-12-27); never installed or run.** `assembleRelease` gives an unsigned APK. `tests/test_ranger.py` reads source text; `check.py` does not compile.

## Building

SDK, Gradle 9.9.4 and caches live in `D:\BeaconDeskBuild` (JDK 17). The owner accepted the Android SDK licence on 2026-12-27. From the repository root:

```powershell
$env:GRADLE_USER_HOME='D:\BeaconDeskBuild\gradle-home'; $env:ANDROID_HOME='D:\BeaconDeskBuild\sdk'; $env:ANDROID_USER_HOME='D:\BeaconDeskBuild\android-home'; & D:\BeaconDeskBuild\gradle-9.9.4\bin\gradle.bat -p Ranger --no-daemon :app:assembleRelease
```

The build is unsigned; signing and installing need the owner's yes. `assembleDebug` would create a debug signing key.

## Unverified

- `PlatformRanging.kt`: all `android.ranging` names (`RangingManager`, `registerCapabilitiesCallback`, `technologyAvailability`, `RangingCapabilities.ENABLED`, the `UWB`, `BLE_CS`, `WIFI_NAN_RTT` constants) are from memory. Delete the file and its one caller if they do not compile.
- `android.permission.ACCESS_LOCAL_NETWORK` for targetSdk 37.
- `SystemClock.currentNetworkTimeClock()`, the Wi-Fi RTT and scan calls, and every Compose call: known APIs, not checked against an SDK.
- Gradle plugin and library versions in the build files, and `compileSdk = 37`. There is no Gradle wrapper.
- All device behaviour: sensor rates, scan rates, RTT, the dwell.

## Ranging

| Method | State |
| --- | --- |
| UWB | Capability asked only. No ranging: it needs a cooperating peer and an exchange of session settings that nothing defines. |
| BLE Channel Sounding | The same. |
| Wi-Fi RTT | Ranges access points that report 802.11mc. |
| Wi-Fi NAN RTT | Not implemented. |
| Passive | BLE low-latency scan (RSSI, radio TxPower, advertised TxPower, PHY) and Wi-Fi scan results (BSSID, frequency, channel width, RSSI). |

The method is picked per Wi-Fi access point. BLE peers are always passive. Android's `ScanResult` does not say which advertising channel (37, 38, 39) was heard.

Each record has epoch ms from the network time clock when Android has one, else the device clock; the screen says which. Records are in memory only and lost when the app is closed.

## Calibration

Enter the TV diagonal (16:9, 21:9 or a custom ratio). W = D*16/sqrt(337)/12 ft and H = D*9/sqrt(337)/12 ft for 16:9. The frame is bottom-left (0,0), x right, y up, z into the room. Corners go bottom-left, bottom-right, top-right, top-left.

The still gate follows `calibrate.py`: 0.8 s still (under 0.25 m/s^2 and 0.12 rad/s), then 6 s. It aborts over 0.45 m/s^2 or 0.25 rad/s, on a sample gap over 0.25 s, or when the bursts of 0.25 m/s^2 or more could have carried the phone over 0.05 m. A corner needs 10 passive readings in all, not per device. Turn off Wi-Fi scan throttling in Developer Options first; otherwise Wi-Fi may give nothing in a 6 s dwell.

A typed distance is taken from the bottom-left corner: TxPower_cal = median RSSI there + 10*n*log10(d_ft/3.28084), with n = 2.0. **It stays on the phone**: it only changes the `dist_ft` of readings sent afterwards, and the collector's anchor solve does not use it.

## Sending

Connect before the first corner. Each corner is sent right after it passes, with `corner`, `w_ft` and `h_ft` (see [COLLECTOR.md](COLLECTOR.md)): up to 10 readings an address and 500 in all. An aborted or failed corner is discarded unsent. A corner that passes while disconnected is not sent later; start calibration again. Sending is not confirmed, so the app cannot tell whether the PC has all four. Live readings follow once all four have passed.

Sealed packets as in [BEACON.md](BEACON.md), one per WebSocket binary message, to 127.0.0.1:18872 by default. Only literal private, link-local or loopback IPv4 is taken. The key is typed each run and kept in memory only. The collector listens on the PC's loopback, so the phone needs a forwarded port (`adb reverse tcp:18872 tcp:18872`, which needs the owner's yes). A private address other than loopback is not tied to Wi-Fi.

`tier` is always 3, `dist_ft` and `std_ft` are uncalibrated (or TxPower_cal) signal-strength estimates.

## Gaps

- The collector accepts only tier 3 and radios `ble` and `wifi`, so RTT distances are not sent.
- The collector's anchors are held in memory and nothing reads them yet.
