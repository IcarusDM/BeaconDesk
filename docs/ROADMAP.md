# Roadmap

Core maintains this queue. Decisions follow the owner's priority of preserving data ahead of analysis.

1. **Integrated (BD-01, C1), live evidence open** Archive upgrades and GPS outbox. Synthetic tests now cover upgrade plus two reopens, row retention, conflict retention and unrelated trips at the Library level. Require a red-first regression for each subsequent fix.
2. **Integrated (BD-01, M1), live evidence open** Device sessions, history cursor, saved receiver placements and export boundaries. Three delayed-selection fixes. Browser playback is unverified.
3. **Ready** Offline geometry and timeline fixtures for missing pages, clock shifts, crossings, overlapping endpoints, uncertainty gates and saved imagery at different scales.
4. **Blocked** Android update and real archive upgrade evidence. Needs a separately authorized local session and the release blockers below. Keep signing material private. Continue synthetic work independently.
5. **Deferred** Deeper analysis until the owner accepts recording quality.

## Release blockers for any phone or PC update

- ReceiverActivity is exported and accepts a new sessionKey from any caller, and the phone does not authenticate the PC. A hostile app on the phone could read queued GPS and acknowledge it, which deletes it. Since 65e609e. Found by reading, attack not run.
- Upgrade the PC before the phone. A new APK against the old monitor gets 400 for 9-field points (they stay queued) and 7-field Wi-Fi rows are silently dropped.
- Old-monitor rollback after upgrade: old code cannot insert into an upgraded database, so BLE estimates fail (reproduced synthetically). This includes starting the old CAP-3D monitor.
- Held conflicts and old phone builds: a sender without holdConflicts gets 409 on a conflict, loses the whole heartbeat and stalls its queue, unrelated trips included. The installed phone build has not been checked.

## Open for the release gate: never independently reviewed

65e609e and 26cb0fb as whole diffs; gateway.py, identity.py, presence.py, dashboard.js, RemoteId*.java and most of ReceiverActivity.java beyond searches or partial reads.

## Backlog

High priority:

- Pixel/connect.py uses `re` without `import re` (since 65e609e), so pairing through this script fails before install.

Follow-ups:

- M1: loadTrip judges completeness by row count. A second late fix could be missed until the next refresh and omitted from an export (not reproduced).
- M1: signals.js pathLayer draws live mirrored paths without splitting at gaps (untested).
- One invalid GPS point rejects the whole batch, even with holdConflicts, so the phone would keep retrying it. Untested for unrelated trips.
- The upgrade is one-way. It takes no backup of its own (only the keeper saves one, and keeps it indefinitely; Start.cmd and connect.py migrate without it). It keeps legacy_positions, which any future per-device deletion must cover.
- The upgrade rewrites legacy route start and end times to phone-sequence order. Fixes are all kept.
- Held GPS points stay on the phone with no way to view, export or retry them.
- PC Wi-Fi network names are now archived with no expiry. Local, but in backups and device exports.
- Phone body limit is 24576 bytes against an estimated worst case of 22438. Exceeding it would retry one batch forever.
- History queries group and offset over all of a device's rows on the event loop every 3 seconds.
- signals.js reads pos.pace, which is no longer sent.
- monitor.log rotates only when the monitor starts.
- check.py tests only library.py and the dashboard tests. receiver.py, airwaves.py and monitor.py are only compiled. Java is untouched.

No BeaconDesk release pipeline or project-specific CI was found. Root CAP-3D viewer and geography pipeline work are outside this queue.
