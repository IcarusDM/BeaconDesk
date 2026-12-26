# Roadmap

Core maintains this queue. Data safety and portability come first, then faithful replay, then analysis.

## Build plan

"Owner" means an explicit yes in chat before that step. "Install" means a new phone build, installed only with the owner's yes.

| # | What and why | Owner files | Acceptance | Needs |
| --- | --- | --- | --- | --- |
| 1 | Done in BD-04: copy and restore of all PC data, invalid GPS points held, one Pixel listed once. | portable.py, library.py, Pixel/connect.py | Synthetic tests in the check. | nothing |
| 2 | Prove the copy on real data. It has only seen synthetic data. | none | An export while the monitor runs, then a restore into an empty data folder on the new PC shows the same trips and devices. | Owner |
| 3 | Every path that upgrades an old database saves a copy first. Today only the keeper does; Start.cmd and connect.py do not. | library.py, monitor.py, serve.py | A synthetic old database opened without the keeper is saved before any table changes. | none |
| 4 | Copies that happen without anyone remembering, off this disk. | portable.py, serve.py | A dated verified copy appears on schedule; a failure is visible; nothing is deleted without a rule the owner chose. | Owner picks where and how many |
| 5 | Held and rejected GPS points can be seen and recovered. Today they sit unreadable on the phone; the PC keeps only the invalid ones, not conflicts. | Pixel/, receiver.py, library.py | Counts are visible and the points can be exported or retried. | Install |
| 6 | The phone never loses its queue by itself: a damaged outbox.db is kept, not deleted; route recording resumes after Android restarts the service. | Pixel/ | Android evidence for both. | Install |
| 7 | Done in BD-04: an appended trip is confirmed complete before export (M2), and live paths are split at gaps (M3). | routes.js, signals.js | UI cases in tests/ui/. | nothing |
| 8 | Drop the legacy raw-key header now that app 1.7 is installed. | receiver.py | An unsigned request is refused in tests; the phone still shows "PC connected" at the next agreed check. | none to build; Owner for the check |
| 9 | Keep the server responsive as history grows: history queries off the event loop, more room under the phone body limit, monitor.log rotation while running. | library.py, monitor.py | Synthetic large-history timing; a worst-case batch fits. | none |
| 10 | A phone view of the dashboard. It has no login, so a forwarded port is open to every app on the phone. | Core: monitor.py, serve.py. Map: dashboard files. | A request without the owner's credential gets nothing. Independent review. | Owner; maybe Install |
| 11 | Offline geometry and timeline fixtures: missing pages, clock shifts, crossings, overlaps, uncertainty gates, saved imagery at different scales. | tests/ | Cases in the check. | none |
| 12 | Deeper analysis. Deferred until the owner accepts recording quality. | | | Owner |

## Radar and mapping (branch radar-mapping)

| Stage | What | Needs |
| --- | --- | --- |
| 1 | Built in BD-05: area estimates for fixed Wi-Fi access points, radar API, radar view. Not on main, never run on real data. | Owner says when it goes to main; then a monitor start |
| 2 | Phone keeps Wi-Fi scans in its outbox like GPS and asks for scans itself. Today readings are lost whenever the PC is unreachable, so only walks within its reach can map anything. Also send the network name, so phone-only hotspots can be excluded. | Install, Owner |
| 3 | Phone Bluetooth scan with GPS and address type, so fixed beacons can be told from private addresses. | Install, Owner |
| 4 | Calibration and a check of real areas against known access points; wall bias. | Owner |

Backlog from BD-05:

- A move followed by only a short new visit (under 8 places) is missed and the old area stays, drawn live while the device is heard anywhere. Refuse when the latest short visit contradicts the fit.
- The radar does not say on screen that walls or a move can put a device outside its circle (README does).
- UI: a late browser location still saves after leaving the Radar tab.
- The old Overview "Signal radar" draws dots at made-up angles; make them rings or remove it.
- Not built: added index and a read-only report of sizes, duplicates and junk. Nothing is deleted without the owner's yes.
- An emitter past the 20 s estimating budget drops out until a later pass; late GPS fixes are ignored until it has a new reading; one malformed row aborts a pass (logged, retried).
- The monitor.py radar and setHome branches have no runtime test.
- A drone position is its own broadcast, shown only while 90 s fresh; confirm with the owner that this fits "no positions of moving devices".

## Release blockers for any phone or PC update

- A phone build that does not send holdConflicts still loses its whole heartbeat on a conflict or invalid point and stalls. The installed 1.7 sends it.
- Upgrade the PC before the phone. App 1.7 sends nothing to a monitor started before BD-02.
- Old-monitor rollback after upgrade: old code cannot insert into an upgraded database, so BLE estimates fail (reproduced synthetically). This includes starting the old CAP-3D monitor.
- Not proven: that an ordinary app is blocked from PairActivity. It rests on the DUMP declaration in android-35 android.jar (signature|privileged|development) and AOSP's Shell manifest requesting it. An app the owner grants DUMP with `adb shell pm grant` could pair.

## Open for the release gate: never independently reviewed

65e609e and 26cb0fb as whole diffs; gateway.py, identity.py, presence.py and dashboard.js. All of Pixel/ was reviewed at a2328d6.

## Unproven on real hardware

- The keeper after a full wireless-debugging off/on or phone reboot (no `adb connect` or mDNS step exists), and the adb server surviving a keeper stop or kill. Needs the owner's yes for phone access.
- Real archive upgrade evidence. Needs a separately authorized local session.
- Browser playback.

## Follow-ups

- BD-04: the Claude desktop app keeps a private copy of files newly written under %LOCALAPPDATA% by processes it starts (reported by the Director). The Director starts the keeper from that app, so files it creates there (new imagery tiles, rotating snapshots, a new key) may not be the ones other programs see, and an export run outside the app could miss them. Not checked. Settle this before plan item 2.
- BD-04: a restore stopped by power loss between moves can leave the old database and its -wal in different folders. Do not start BeaconDesk until they are back together: the log moves first, so it is not deleted, but a database opened without it lacks its latest rows. An export needs about three times its size in free space. A killed export or restore can leave a private `.part` or `.restoring-` folder behind. The copy is not encrypted.
- BD-04: the phone calls every held point a "GPS conflict", invalid ones too.
- BD-03: Windows may resolve `adb` from the checkout root first (as connect.py does); an adb call in flight when the keeper dies has nobody enforcing its timeout; a keeper that cannot join its own job inside a job forbidding breakaway would silently never restore the link.
- The upgrade is one-way. It keeps legacy_positions, which any future per-device deletion must cover, as it must rejected_fixes.
- The upgrade rewrites legacy route start and end times to phone-sequence order. Fixes are all kept.
- PC Wi-Fi network names are archived with no expiry. Local, but in backups, exports and data copies.
- History queries group and offset over all of a device's rows on the event loop every 3 seconds.
- Phone body limit is 24576 bytes against an estimated worst case of 22438. Exceeding it would retry one batch forever.
- monitor.log rotates only when the keeper starts the monitor.
- connect.py: adb shell swallows piped input, so the phone choice cannot be piped. `am start` can fail with exit 0, so it may report a pairing that did not happen.
- Hello and upload use separate connections. An app grabbing the port in between would receive one batch, but cannot acknowledge it.
- Re-pairing while the phone service runs keeps the old key until Stop and Start.
- Build.ps1 never clears its class folder, and its tool paths are fixed to D:\BeaconDeskBuild.
- check.py runs library.py, portable.py, serve.py, parts of receiver.py and connect.py, and dashboard tests. airwaves.py and monitor.py are only compiled. Java and the manifest are read as text, never compiled.

No BeaconDesk release pipeline or project CI exists.
