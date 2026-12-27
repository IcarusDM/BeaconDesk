# Current plan

## Goals, in order (owner, 2026-12-26)

1. Close the check's gaps and independently review `aa698f6..3a0ddb4`, which has no review record.
2. Back up before every database upgrade, and prove a data copy and restore (the real run needs the owner's yes).
3. Field-test the map against transmitters at known positions (needs the owner).
4. Stop the phone losing queued data (needs a phone install: ask).

## Standing owner decisions (2026-12-26)

- Plan usage: normal work up to 95% of any window, nothing above it. Never buy extra usage.
- The Director alone merges to `main`, through `alpha-latest`, after the check and a full diff read, with review for sensitive work (2026-12-27).
- Weekly board meeting; daily brief optional. Outside chats are User-Dev; local git blocks to be built (2026-12-27).
- Phone builds and installs, server stop and restart, and real data stay ask-first. The Director starts the server if it is down.
- Weekly release, Sunday 18:00.
- `radar-mapping` stays unmerged, for reference.
- Both `%LOCALAPPDATA%` data folders are real and off-limits.
- The Map & dashboard lead starts only when there is map or screen work.

## Round R13: beacon app and 3D locator (owner request, 2026-12-26)

The owner asked for this ahead of the goals above: one beacon APK for the Pixel 10 Pro and an Echo Show 5, and a console argument that tests 3D triangulation, efficient and tuned for fast-moving devices. The owner wants to avoid later app updates, so keep the app thin and put solving and tuning on the PC.

| ID | Task | Files | Done test |
| --- | --- | --- | --- |
| L1 | 3D solver and tracker, standard library only. Weighted nonlinear least squares over anchor ranges (weight 1/sigma^2), outlier rejection, constant-velocity Kalman filter in 3D, result carries its uncertainty. `python locate.py --simulate` runs seeded, made-up moving targets and prints error, lag, losses and solve time per speed. | `locate.py`, `tests/test_locate.py`, `docs/LOCATE.md`, `check.py` (add `locate.py` to the subjects only) | Check passes. Tests cover: exact ranges recover a point; fewer than four or coplanar anchors are reported as ambiguous, not as a point; the mirror root behind the TV wall is dropped; a fast target stays tracked. |
| B1 | New app in `Beacon/`, package `local.beacondesk.beacon`, minSdk 28, built against the installed android-35 platform. Asks for permissions, runs a foreground service, starts after boot, opens its screen at startup where Android allows it, advertises over BLE as a beacon, scans BLE and Wi-Fi, sends JSON packets `{node_id, t_ms, tier, radio, addr, rssi, dist_ft, std_ft, ch}` to a PC address the user enters. Authenticated; nothing is sent until set up. Source only: no build or install. | `Beacon/**`, `tests/test_beacon.py`, `check.py` (subjects), `docs/BEACON.md` | Check passes, including packet format and permission list tests. Say that Java was not compiled. |

State on 2026-12-27: L1, B1, the collector (`collector.py`, loopback only), the TV calibration maths (`calibrate.py`) and the Ranger app source (`Ranger/`, [RANGER.md](RANGER.md)) are reviewed, merged and pushed. The Ranger app was signed with a new debug key (`D:\BeaconDeskBuild\android-home\ranger-debug.jks`) and installed on the Pixel with the owner's yes, with port 18872 forwarded; it has not been tried, and the collector has never run. The beacon Java compiles but is not packaged. The Echo is a Show 8, not the Show 5 named in the request. This round was run from the setup chat after the owner stopped the chat that planned it.

Left: try the Ranger app and collector; package and install the beacon (ask); decide on a LAN listener (ask); UWB and Channel Sounding sessions, which need a cooperating peer nothing defines yet; Wi-Fi NAN RTT; showing solved positions. From TV corners alone, signal strength almost never yields a position. The owner's doorway locator request (no-save server mode, doorway calibration, live phone position, arrow to the server) is not planned yet.

Spec notes: TV plane axes are x right, y up, z out into the room; keep z >= 0. W = D*16/sqrt(337)/12 ft, H = D*9/sqrt(337)/12 ft. RSSI distances are estimates and always carry their uncertainty.

## R15 (2026-12-27)

F17 done. R16 merged `ready/core-R14-targets` (not built or installed; question 10 in HANDOFF).

R17 did F19. Without the owner only small items are left (M1, F15, F16, F11, F12, S2); the goals wait on the owner. Leave R13/R14 files to the "beacondesk" chat.

## Before R13

Paused after R12 (merged at fc542c5). What matters next waits on the owner: see "Waiting on the owner" in [HANDOFF](HANDOFF.md). Without the owner, only small items remain (F17, F18 and the other minor entries in [ROADMAP](ROADMAP.md)). The first weekly release is due 2027-01-03.

## Round R6 (trial, done)

| ID | Lead | State | Files | Done test |
| --- | --- | --- | --- | --- |
| T1 | Core | integrated | `tests/test_gateway.py` (new), `check.py` (add `gateway.py` to the copied sources only) | Made-up router pages cover `associations()`: a good table, a short row, an unknown state, an empty table and a cut-off page. No change to `gateway.py`. The check passes. |
