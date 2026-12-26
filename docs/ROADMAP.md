# Roadmap

Core maintains this queue. Decisions follow the owner's priority of preserving data ahead of analysis.

1. **Integrated (BD-01, C1), live evidence open** Archive upgrades and GPS outbox. Synthetic tests now cover upgrade plus two reopens, row retention, conflict retention and unrelated trips at the Library level. Require a red-first regression for each subsequent fix.
2. **Integrated (BD-01, M1), live evidence open** Device sessions, history cursor, saved receiver placements and export boundaries. Three delayed-selection fixes. Browser playback is unverified.
3. **Ready** Offline geometry and timeline fixtures for missing pages, clock shifts, crossings, overlapping endpoints, uncertainty gates and saved imagery at different scales.
4. **Installed 2026-12-26** Android app 1.7 over 1.4. Real archive upgrade evidence stays open and needs a separately authorized local session. Keep signing material private. Continue synthetic work independently.
5. **Deferred** Deeper analysis until the owner accepts recording quality.

## Release blockers for any phone or PC update

- Closed in source by BD-02: any app could set the link key, and the phone did not authenticate the PC. Pairing and the signed link work on the phone; that an ordinary app is blocked is not proven.
- Upgrade the PC before the phone. App 1.7 sends nothing to a monitor started before BD-02.
- Old-monitor rollback after upgrade: old code cannot insert into an upgraded database, so BLE estimates fail (reproduced synthetically). This includes starting the old CAP-3D monitor.
- Held conflicts and old phone builds: a sender without holdConflicts gets 409 on a conflict, loses the whole heartbeat and stalls its queue, unrelated trips included. The installed phone build has not been checked.

## Open for the release gate: never independently reviewed

65e609e and 26cb0fb as whole diffs; gateway.py, identity.py, presence.py and dashboard.js. All of Pixel/ was reviewed at a2328d6 in BD-02.

## Phone link: unproven and follow-ups (BD-02)

- Proven on the phone 2026-12-26: adb's shell pairs through PairActivity, and 1.7 completes the signed exchange with the new key. Not proven: that ordinary apps cannot start PairActivity (rests on the DUMP declaration in android-35 android.jar, protection signature|privileged|development, and AOSP's Shell manifest requesting it). Source tests cannot show this. An app the owner grants DUMP with `adb shell pm grant` could pair.
- Done 2026-12-26: pairing key rotated, since apps up to 1.6 sent it to whatever held phone port 18770.
- BD-03: the keeper restores the 18770 forward on authorized devices that have the receiver. Proven on the phone 2026-12-26: a removed forward came back within 45 s. The phone was also seen to reappear in adb devices with no `adb connect` once, before the keeper ran this code. Unproven: a full wireless-debugging off/on or phone reboot with the keeper running (no `adb connect` or mDNS step was added), and the adb server surviving a keeper stop or kill. An outer job around the keeper could still end that server.
- BD-03 review notes, not fixed: Windows may resolve `adb` from the checkout root first (as connect.py does); an adb call in flight when the keeper dies has nobody enforcing its timeout; a keeper that cannot join its own job inside a job forbidding breakaway would silently never restore the link.
- connect.py can list the same Pixel twice and prompt. adb shell swallows piped input, so the answer cannot be piped.
- A forwarded dashboard port (18769) lets any app on the phone fetch the page and its API key. Now off unless `--phone-dashboard`. The dashboard itself still has no phone authentication.
- Remove the PC's legacy raw-key header once no app before 1.7 is installed.
- Hello and upload use separate connections. An app grabbing the port in between would receive one batch, but cannot acknowledge it.
- Re-pairing while the service runs keeps the old key until Stop and Start.
- A corrupt outbox.db is deleted by Android's default handler, losing queued points (since 1.5).
- `am start` can fail with exit 0, so connect.py may report a pairing that did not happen.
- Route recording does not resume if Android restarts the service.
- Build.ps1 never clears its class folder.

## Backlog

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
- check.py runs library.py, parts of receiver.py and connect.py, and dashboard tests. airwaves.py and monitor.py are only compiled. Java and the manifest are read as text, never compiled.

No BeaconDesk release pipeline or project-specific CI was found. Root CAP-3D viewer and geography pipeline work are outside this queue.
