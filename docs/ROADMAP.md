# Build plan

## Delivered in the first build — evidence and inventory

1. Start a separate loopback service and database. Retain the Android protocol, GPS acknowledgements and local backups.
2. Route PC Bluetooth, Windows Wi-Fi, gateway clients and Pixel reports through one observation store. Preserve timestamps and receiver provenance, reject invalid readings and deduplicate cached scans.
3. Build a live inventory with filters, source health, group evidence, manual corrections and per-source history. Verify replay, out-of-order samples, restart, UI and concurrent operation on Windows.

## Next — decisions for the next review

- Should a review queue suggest links? Start with labeled hardware, record false matches, and require explicit confirmation. Measure how often a rotating address splits a device.
- How long should raw samples live? Measure a day of storage first. Design retention and rollups with export and restore tests.
- What counts as an arrival? Compare per-source scan gaps before adding visit boundaries, baseline suppression and alerts.
- Add route playback controls and calibration against a known test transmitter. Keep receiver positions, estimated transmitters and inferred movement distinct.
- Test reconnect after a phone reboot and address rotation on labeled hardware. The installed app has been paired and checked live over ADB.


## Receiver update

The Pixel 1.8.1 build adds background BLE discovery and access point capabilities. The dashboard compares PC and Pixel readings by endpoint, exposes advertised Wi-Fi security and radio identifiers, and supports a shared-radio filter. Hardware verification covered gateway clients, PC and Pixel Wi-Fi, focused BLE and broad BLE. Measure scan coverage with a fixed set of known transmitters before making device-count claims.

## Aerial map and survey analysis

Delivered GPS matching, imagery, position uncertainty, coarse receiver sightings, typical areas, shared movement groups and recurring places. Independent positioning and movement modules have synthetic tests. Dashboard checks exercise both the inventory and map. Live checks verified the GPS queue, weak fix handling and imagery. The next field test requires an outdoor multi-angle survey with known transmitter positions to measure actual field error.

## Agent queue

Ordered by the goals in [NEXT](NEXT.md). States: proposed, ready, doing, review, queued, integrated.

| ID | State | What | Owner | Needs |
| --- | --- | --- | --- | --- |
| T1 | integrated | Tests for the router client table (trial). | Core | nothing |
| G1 | integrated | Run tests for `collectors.py`, `airwaves.py`, `identity.py` and the rest of `gateway.py`. | Core | nothing |
| G2 | integrated | Independent review of `aa698f6..3a0ddb4`. | Core | nothing |
| D1 | integrated | Every path that upgrades an old database saves a copy first. | Core | nothing |
| D2 | integrated | Prove export and restore on real data (done on this PC 2026-12-27; a second PC is untested). | Director | nothing |
| S1 | proposed | Drop the legacy `X-Receiver` raw-key header once no phone app at 1.6 or older is installed. | Core | owner confirms the phone |
| S2 | proposed | Rotate `monitor.log` while running, not only at monitor start. Lives in `serve.py`, so it applies only after a keeper restart; Windows will not rename a log the monitor holds open. | Core | nothing |
| M1 | proposed | Offline UI tests in `tests/ui/`; today the dashboard scripts are only syntax-checked. | Map | nothing |
| G3 | integrated | Review `5c73645..aa698f6` (the rebuild), which has no review record. | Core | nothing |
| F1 | integrated | Null checks in the phone's BLE batch (R7 finding 1). | Core | phone build: owner |
| F2 | proposed | Check and fix BLE scanning with the screen off (finding 2). | Core | phone test: owner |
| F3 | integrated | Refuse cross-site imagery requests (finding 3). | Core | nothing |
| F4 | integrated | Solved radio fits are remembered, so a reload does not solve them again (finding 4). The first load is still about 13 s (F11). | Map | nothing |
| F5 | integrated | Small Windows Location moves must not reset the walking guide (finding 5). | Core | nothing |
| F6 | proposed | Findings 6, 7, 9, 10. | Core | phone parts: owner |
| F7 | integrated | Finding 8, clicked PC position. | Map | nothing |
| S3 | integrated | The check refuses to load `wlanapi` (raise on the `ctypes.dlopen` event for that name only). | Core | nothing |
| F8 | integrated | Vendor list bugs in `identity.py` and the last-device status bug in `gateway.py`, plus the minor R7 test gaps. | Core | nothing |
| W1 | integrated | Limit how often PC Bluetooth readings are stored per device (G3 finding 1). Suggested first in the next round. | Core | nothing; measuring real growth: owner |
| F9 | integrated | Cached phone readings counted twice; repeated router traceback (G3 findings 4, 5). | Core | nothing |
| G4 | proposed | Decide which features the rebuild removed should return (G3 finding 3). | Director | owner |
| D3 | integrated | Limit the keeper's wait on a stalled pre-upgrade copy; take a fresh copy if older code ran between a cut-off upgrade and its retry. | Core | nothing |
| F10 | proposed | The phone's "Cached signal only" cell fallback is stored on every report (R10). | Core | phone parts: owner |
| F11 | proposed | The first map load after a start is still about 13 s; a full solver cache would add about 67 MB (measured on made-up entries). | Map | nothing |
| F12 | proposed | Clicked position, screen (R11 review): the hint does not mention the 35 m limit, so a zoomed-out click can replace a good point with one that estimates leave out; "Use automatic location" deletes the saved point with no confirmation or undo. | Map | nothing |
| F13 | integrated | Home point, server (R11 review): no test of the 35 m gate to the phone or of the clear path; a huge integer `accuracy` gives a 500, not a 400; a good held fix can outlast a real move while later fixes are rough; the held fix is lost at a monitor start. | Core | nothing |
| F14 | proposed | The phone never clears a stored home point, so its guide stays on it when the server stops sending one (R11 review). | Core | phone parts: owner |
| F15 | proposed | No test would catch `accuracy` or the time-usable flag being dropped from the F4 solver cache key (Map lead). | Map | nothing |
| F16 | proposed | No test would notice the "Use automatic location" button missing from `index.html` (Map lead). | Map | nothing |
| F17 | integrated | R12 review, minor: `parse_location` does not catch `OverflowError`, so a huge number from Windows Location would end the `locate` task. | Core | nothing |
| F18 | proposed | R12 review, minor: a good vendor download is dropped if it cannot be written; the "incomplete local copy" status is shown nowhere; the 10,000-entry and final-newline rules are unchecked against the real list. | Core | checking the real list: owner |
| F19 | integrated | R15 review, from reading code only: if `getmac` output cannot be decoded, `server.parse_addresses` gets None and the `locate` task ends before its first fix. | Core | nothing |
| F20 | proposed | R14 review, minor: corner 1 has no in-app way to stop its automatic restart; a `rank()` error would end the collector's scan thread silently; a phone and PC clock mismatch shows no reason; the screen can turn while the TV size is typed; the collector keeps old corners after "Start calibration again". | Core | the "beacondesk" chat holds these files |
| H1 | integrated | HQ git blocks installed in the main checkout and tried on Windows (2026-12-27, HQ 27b4115). Without the flag, `main` can still be moved back to a commit already on `origin/main`. | Director | nothing |
| H2 | proposed | Check what each chat app supports: nested lead chats, renaming, closing and ignoring input. | Director | nothing |
