# Build plan

## Delivered in the first build — evidence and inventory

1. Start a separate loopback service and database. Retain the Android protocol, GPS acknowledgements and local backups.
2. Route PC Bluetooth, Windows Wi-Fi, gateway clients and Pixel reports through one observation store. Preserve timestamps and receiver provenance, reject invalid readings and deduplicate cached scans.
3. Build a live inventory with filters, source health, group evidence, manual corrections and per-source history. Verify replay, out-of-order samples, restart, UI and concurrent operation on Windows.

## Next — decisions for the next review

- Should a review queue suggest links? Start with labeled hardware, record false matches, and require explicit confirmation. Measure how often a rotating address splits a device.
- How long should raw samples live? Measure a day of storage first. Design retention and rollups with export and restore tests.
- What counts as an arrival? Compare per-source scan gaps before adding visit boundaries, baseline suppression and alerts.
- Reintroduce route playback, measurement sessions and Remote ID views after the inventory is reliable. Keep phone location, transmitter location and inferred positions distinct.
- Test reconnect after a phone reboot and address rotation on labeled hardware. The installed app has been paired and checked live over ADB.


## Receiver update

The Pixel 1.8.1 build adds background BLE discovery and access point capabilities. The dashboard compares PC and Pixel readings by endpoint, exposes advertised Wi-Fi security and radio identifiers, and supports a shared-radio filter. Hardware verification covered gateway clients, PC and Pixel Wi-Fi, focused BLE and broad BLE. Measure scan coverage with a fixed set of known transmitters before making device-count claims.
