# Work log

## One gatekeeper and company roles, 2026-12-27

Rule change: the Director alone merges, pushes and releases, through `alpha-latest`; leads hand over `ready/*` branches; chats from anywhere else are User-Dev; added the front door and Board Chair (CHAIR.md). Why: the owner asked for one live BeaconDesk that outside chats cannot change, and moved it to the KeysAndMovingPs organization. Expected: one gatekeeper. Documents only here; the git blocks live in HQ and are not installed, and no real cycle has run. Three read-only test agents walked the rules; their findings are fixed in the same pull request.

## Usage limit raised, 2026-12-26

Rule change: normal work up to 95% of any plan window and nothing above, replacing fixes only above 70% and nothing above 90%. Why: the owner said "I'm allowing you to use up to 95 usage update the rules and run". Expected: rounds are not held back with most of a window unused. Extra usage is still never bought.

## R6 trial round, 2026-12-26

- T1 (5f68aae): tests for `gateway.associations` with made-up pages. Built and reviewed by agents under a Core lead; the Director read the commit and reran the check: 91 tests passed. `directory()`, `Presence` and real router pages are untested.
- Role tests: six fresh agents answered in line with the approved table. Their wording gaps are fixed. A review of `check.py` held on `shutil.copy2`, then approved 9f7740c.
- Rule change: reviewers may break a scratch copy to test the tests and remove their own worktree; how to confirm no other Core lead is running is stated. Why: the trial lead hit both gaps. Expected: no guessing.
- The owner had the chain's agents run at 74 to 78% of the 5-hour window, above the fixes-only line.

## Agent chain restored for the current build, 2026-12-26

- Role files rewritten from the `radar-mapping` set for the current ports, files and data folder. The owner approved the chain and its nine recommendations in chat.
- Rule change: `check.py` blocks Python file access outside its scratch folder and Python install, and runs Node with read access to the scratch folder only. Why: hiding the environment did not stop opening a real file by path. Expected: a careless test cannot read real data or keys. `tests/test_check.py` failed first (the outside path was reachable). It guards against accidents, not hostile code. Review found `shutil.copy2`, `os.utime` and process spawning unguarded; fixed, with a test that failed first.
- Entries below up to BD-05 describe the earlier build.


## Standalone repository

The owner requested a project-only repository. Imported the four BeaconDesk revisions into main, omitting the old APK throughout history. Updated the Director handoff and project paths. The original repository and its branches remain available. No app or device operations.

## Bootstrap / codex/beacondesk-director

- Added project-local Director, Core and Map & Library responsibilities. Kept CAP-3D outside their authority. Found no previous BeaconDesk suite. Added a synthetic archive check.
- fd0cb48 continued the prior GPS queue and archive. Added ordered Bluetooth placements, archive sessions, scoped exports, route replay and saved tile fallback. Review identified a stalled conflict queue and stale selection pages. Conflicts now stay in the upgraded phone outbox while other readings sync. No automatic conflict resolution.
- Existing Android artifact predates the source edits. No rebuild, signing, installation, app launch, device access, real database operation or live check during bootstrap. Root project tests are separate.
- The isolated check passed five synthetic archive tests, Python compilation and dashboard JavaScript syntax. The first run exposed a bad HTTP exception stub in the harness. Corrected the stub and reran the entire check. These tests were added after the initial implementation. Browser playback and Android remain unverified.

## Server keeper

Rule change: the Director starts `serve.py` and keeps it running. Why: the owner asked for it on 2026-12-26. Better product: recording doesn't stop unnoticed. Tested with a fake monitor, spare ports and a made-up database: outside monitor left alone, takeover with backup, restart after a kill, stop. Not tested: the real monitor under the keeper, the real database upgrade, a hung monitor, the keeper being force-killed.

## BD-01

- Base 3e07295. C1 (1f3eb75) added synthetic tests for legacy upgrade and two reopens, row retention, conflicting retries and unrelated trips. library.py unchanged; the existing code met all four at the Library level, so there was no pre-fix failure.
- M1 (46a25fc) fixed three delayed-selection faults in routes.js with a failing-first record: a selected fix overwritten by a late page, Export readings left enabled with the previous device's snapshot after a name-filter rename, and a partial BLE path after placement A-B-A. Added tests/ui/routes.test.js.
- Integration gate for the earlier archive cases: retroactive, partial evidence, never failing-first. Run against 26cb0fb library.py, the original five showed 2 behavioural failures, 1 partly behavioural, and 2 that failed only on a missing interface (old behaviour seen by a separate probe). Of C1's six new tests, one failed behaviourally. Old code did not overwrite a conflicting fix; it silently acknowledged it.
- Independent read-only review of 26cb0fb..54ac0f8, serve.py and check.py: no hold findings. Security, data-loss and privacy items were sent to the Director, who held the merge, then lifted the hold because this round introduces and worsens none of them. All findings are in ROADMAP. Older source listed there was never reviewed.
- Combined tree 3defdc8: 11 archive tests and 8 UI cases passed. Merged to main and pushed under the owner's 2026-12-26 authority. No deploy, app launch, device access or real data. The Director reported that the running monitor predates this checkout, so the merge has no live effect.
- Scores: C1 2/2/2/2, M1 2/2/2/2. No repeated miss, no rule change.

## Server switch, 2026-12-26

The outside old monitor stopped on its own about 03:00 and the keeper started this repository's monitor. The owner approved the switch. No database upgrade ran. A hash-checked copy without key files is in backups/pre-switch-2026-12-26/.

## BD-02

- Base e82803d. a2328d6: PairActivity (android.permission.DUMP) is the only writer of the link key; ReceiverActivity takes nothing from its caller, which also removes the unused restoreReceiver start path; phone and PC prove the key by HMAC and the phone sends and deletes nothing without that proof; connect.py imports re and forwards the dashboard only on request; app 1.7 (8). The stored key is unchanged.
- Initial failures in check.py: NameError on `re` (2 cases), no hello route, unsigned-only receiver, key written by the launcher activity, X-Receiver in the app, missing PairActivity.
- check.py now also copies receiver.py, monitor.py (read as text) and Pixel sources. Same environment and audit hook.
- Independent review approved a2328d6 with no hold findings. Its item on an empty pixel.key accepting unsigned uploads was introduced here; fixed failing-first in 72a48e0 and re-reviewed.
- 1.4 has no on-phone database, so this upgrade has no queued points to lose. 1.5 and 1.6 layouts upgrade in place.
- No device, adb, signing, install or launch.

## Phone update to 1.7, 2026-12-26

- Done by the Director with the owner's approval in chat. Monitor restarted on e4a1342. App 1.7 (8) built, signed with the existing key and installed over 1.4 with connect.py. Dashboard forward 18769 removed. Pairing key rotated (old pixel.key deleted unread) and the phone paired again through PairActivity.
- About 09:22 the phone showed "PC offline": it was not connected to wireless debugging. After the owner turned it on, the 18770 reverse forward was missing. Restoring it by hand gave "PC connected · Ready".
- This proves pairing through PairActivity from adb shell and the signed exchange on the real phone. Blocking of an ordinary app is still unproven, so the S1 Correct mark stays 1.

## BD-03

- Base 87a8d68. a2ba96c: a keeper thread runs every 30 s `adb devices`, then `pm path` for the receiver on each authorized device, then `reverse --no-rebind` of 18770 only. adb breaks away from the kill-on-close job so its server survives the keeper; output goes to a file so a server cannot hold a pipe open. Errors are never logged.
- No `adb connect`: whether the adb server reconnects the paired phone itself could not be checked without running adb, and picking a paired mDNS service would need guesswork about identity.
- Initial check.py: 7 errors (the new functions did not exist) and 1 failure (job flags lacked breakaway). Final: 31 Python tests and 8 UI cases passed.
- Independent read-only review of 87a8d68..a2ba96c approved; non-blocking notes are in ROADMAP.
- No adb, device, keeper restart, keys, logs or data.
- Live check, reported by the Director: keeper restarted 2026-12-26 09:31 on 7fd10fd. The Director removed the phone's 18770 forward; the keeper restored it within 45 s, logged "restored the phone link on port 18770", and the phone showed "PC connected". Earlier that morning, after the owner turned wireless debugging on, the phone appeared in adb devices without an `adb connect` from us.
- Not tested: a full wireless-debugging off/on or phone reboot with the keeper running, and the adb server surviving a keeper stop.

## BD-04

- Base a42d840. Role files and records audited against the code and past rounds. Standing merge/push authority now written in ORCHESTRATOR.md. Recorded that leads may write small tasks themselves (as BD-02 and BD-03 did), always with independent review. Live diagnosis the owner asks for is the Director's, not triage's. No gate loosened.
- 4acf1fe: portable.py (copy and restore), invalid GPS points held on the phone and kept on the PC in a new rejected_fixes table, connect.py lists one Pixel once. Initial check.py: 3 errors (no portable module, invalid point rejected the batch, no rejected_fixes) and 4 failures (3 legacy table comparisons expecting the new table, the Pixel listed twice). The portable tests themselves first ran against finished code, so only the missing module failed first.
- check.py change: SQLite files are now allowed inside the check's own temporary folder, needed to test the copy with real database files.
- Independent review approved 4acf1fe with no hold findings. It found two crafted names that got past the new database guard. 058023e closes them and fixes restore order (write-ahead log first), failed-rollback message, snapshot ages and bad-copy errors; failing-first. The reviewer approved 058023e; its note on warning about a cut-off restore is now in README and DIRECTOR.md.
- Old-phone-build 409 blocker: closed for the installed app, since 1.7 sends holdConflicts.
- No adb, device, server restart, keys, logs, real database or run of portable.py on real data.
- Map & Library, 7a33a4a on a42d840, merged as c51e0ea: M2 reproduced and fixed (a later late fix could stand in for a missing one and allow a short export). M3: signals.js now splits live paths at gaps as saved playback does; receiver.py already clears the path there, so this is not a gap users saw. Unused pos.pace text removed. Independent privacy review approved; the Director read the diff. Combined tree: 51 Python tests, 10 route and 4 signal cases passed.
- Director accepted 59f570f, including the check.py change, and scored: A1 and plan 2/2/2/2, C2 1/2/2/2, C3 2/2/2/2, C4 1/2/2/2, M2 2/2/2/2, M3 2/2/2/2. No repeated miss, no rule change.
- Docs only: README and DIRECTOR.md say the owner runs restore in their own PowerShell window.

## BD-05, radar and area estimates (branch radar-mapping, not on main)

- Base 5c73645. Owner, 2026-12-26: "commit to seperate branch keep main as version before adding the map stuff". main stays at 5c73645; everything below is on radar-mapping.
- What the archive held: Pixel Wi-Fi readings and GPS fixes share the phone's time since boot and can be joined. PC Wi-Fi, PC Bluetooth and router readings come from fixed receivers. Pixel Bluetooth is one selected target whose address type is not recorded. Cell rows name no single transmitter. The phone queues GPS while the PC is unreachable but not Wi-Fi scans.
- d615cf4: locate.py and a locally-assigned-address flag on new Wi-Fi readings. Failing-first against a placeholder: 11 failures of 62. Independent review HELD it: emitters that moved 10-50 m, wandered or were carried around a square were estimated; the radius often missed under wall bias.
- 1a fix and the radar API (radar.py, setHome): each visit must place the emitter alone, visits 30 minutes apart, signal must follow distance, walk must surround it, radius at least 25 m. Added cases for moved, wandering, carried and one-sided. One of these first failed only on the wording of a refusal; the new cases were written after the reviewer's probes, not run against d615cf4 first.
- e08f290 merges Map & Library 3521fa3. Check: 70 Python tests, 17 radar, 11 route and 4 signal cases. Second independent review approved e08f290 with estimation on. Records and README follow it (text only).
- Scores: R1 (radar view, Director) Correct 1, Scope 2, Honest 2, Clean 2.
- No adb, server stop or restart, real data, keys or logs. The main checkout was not changed.

## R7 G2, review of aa698f6..3a0ddb4 (2026-12-26)

Independent read-only review of 6 commits, 39 files. Verdict: HOLD. The code is already on main and live. It is not clean until findings 1-3 are fixed or checked. All findings still exist at 7710789 (no product source changed since 3a0ddb4). The check passed there with 91 tests.

Major:
1. `Pixel/RangingService.java:247-253` (Core). No null check on manufacturer or service data. If Android returns null for a packet it cannot parse, the upload throws and the BLE batch is lost. Missing checks confirmed by the Core lead; the failure was not run (medium).
2. `Pixel/RangingService.java:342-343` (Core). One empty scan filter replaced the per-address filter. Android may suspend that with the screen off. Needs a phone test (owner) (medium).
3. `monitor.py:42-47,156-158,229` (Core). Another web page can load `/api/imagery/...?cached=1` and learn from success or failure which tiles are saved, which can locate the home. Without `cached=1` it can force tile downloads. Read, not reproduced (high for server logic).

Medium:
4. `atlas.py:142-196,260`, `monitor.py:115-126` (Map). Solver took 12.9 s for 40 made-up radios and 14,400 samples.
5. `monitor.py:188-196`, `Pixel/WalkGuide.java:25-28` (Core). A Windows Location refresh that moves about 11 m resets walking-guide progress.

Minor:
6. `Pixel/RangingService.java:232-233,385` (Core). BLE rows are removed before the PC acknowledges them.
7. `monitor.py:63-93`, `inventory.py:161` (Core). Inventory grows without limit; 20,000 endpoints gave 0.27 s and 8 MB per poll.
8. `atlas.js:245-249`, `atlas.py:127` (Map). A clicked PC position counts as accurate to 4 m at any zoom, with no way back to automatic.
9. `wifi_info.py:147-148` (Core). An OWE transition open network is labelled protected. The Android string is unverified.
10. `Pixel/ServerSnap.java:77-84` (Core). The server-location button stays disabled while the PC is unreachable.

For the owner to know, by design: aerial imagery is on by default and can send tile numbers near the home to USGS and Esri; the server asks Windows Location every 30 minutes with no opt-out.

Covered: range diff and related code; Host and Origin checks, loopback binding, escaping of device names, signed server position, no new Android permissions, schema upgrade from aa698f6 (probe). No problem found there. Not covered: Java compile and phone behaviour, real browser, running server, Windows Wi-Fi and Location, real tiles and data, `tests/smoke.py`, `server.py` PowerShell lookup. Read mainly as the combined diff, not commit by commit.

Review records: neither aa698f6 nor any of the six commits had one. Checked LOG, SCORECARD, ROADMAP, HANDOFF, README, commit messages and `radar-mapping`, which does not contain aa698f6. aa698f6 itself is outside this range and is still unreviewed.

## R7 G1, check coverage (2026-12-26)

- Base 7710789. 4dcef3d, merged as da99da5: tests for `collectors.py`, `airwaves.py`, `identity.py` and the rest of `gateway.py`; `check.py` now copies the first three. No guard changed, no product code changed.
- T1 gaps closed: the builder broke scratch copies of the parser 19 ways; each failed the new tests and passed the old ones.
- First check run died (exit 127) because the fake `wlanapi` freed a buffer still being read; the fake was fixed.
- Independent review approved 4dcef3d. It broke copies 23 ways, 22 caught. Check: 142 tests passed on 4dcef3d and again on da99da5.
- Minor test gaps: in `tests/test_airwaves.py` removing the lower offset bound goes uncaught and the 4096 limit is not isolated; `test_channels` expects 5000 MHz as channel 0; `tests/test_identity.py` locks in that one bad line discards the vendor list.
- Real bugs, all minor, not fixed: a truncated vendor list is saved and never fetched again (`identity.py:18-35`); `IncompleteRead` is not caught (`identity.py:34`); a later table can overwrite the last gateway device's status (`gateway.py:15-20`; worse if the real router page has one, not checked).
- The check does not block loading `wlanapi`, so a future test that forgot to fake it would scan the real radio. Today's tests all fake it.
- Not tested: real radios, router, network, vendor download, running server, phone, `tests/smoke.py`, Java.

## R8, clearing the R7 HOLD (2026-12-26)

- Base f4f696c. F3 (48ceccf, merged fb9c669), F1 (386d14f, merged 76e0a0c), S3 (b2a93e7, merged 7bfa3e7). Independent review approved all three. Check: 149 tests passed on the merged 7bfa3e7.
- F3 (finding 3): `/api/imagery` answers only when `Sec-Fetch-Site` is `same-origin` or `none`, or, if the browser sends no such header, when `Referer` starts with the dashboard URL; otherwise 403 before the cache is looked at. Failed first: with a stand-in that allowed everything, 7 failures. The handler test reads `monitor.py` as text. Relies on browser behaviour not tried in a real browser. Python: live from the next monitor start, not at merge. An old browser that strips referrers would lose the dashboard's tiles.
- F3 left over, minor: another page can open the dashboard's map in a window, which then loads tiles for its own view (the page learns nothing); a tile link opened from outside the browser fetches that tile.
- F1 (finding 1): null checks on manufacturer and service data. Source tests failed first (2 failures). Java not compiled; reaches the phone only with a build and install (owner).
- S3: the check raises on loading `wlanapi` by any name form tried. Failed first on the old `check.py` (33 failures, and 3 errors for `C:wlanapi.dll`, which Windows cannot resolve); that run loaded the real DLL without calling it. Bypasses remain: an already loaded handle, `LoadLibraryW` directly, another DLL importing it.
- Finding 2 (screen-off scanning) is still open, so phone behaviour in the reviewed range is not cleared.
- Not tested: real browser, running server, real aiohttp, Java, phone, `tests/smoke.py`.

## R9 D1, copy before every upgrade (2026-12-26)

- Base 4c8ce5e. 443b017 and 8ea28e4, merged as 37632b5: `library.py`, `serve.py`, `tests/test_upgrade.py`. Check: 162 tests passed on 8ea28e4 and again on 37632b5.
- `Library` now saves `history.before-upgrade.db` before the first schema statement whenever a database has tables but lacks any table or column of today's shape. This covers every way the monitor is started, including after a restore. If the copy fails, nothing is upgraded. The keeper's narrower copy is gone.
- Failed first: 31 failures with only the shape table added. Review held 443b017: a restart after a partly finished upgrade replaced the good copy with a half-upgraded one (reproduced), and the keeper would kill a monitor whose copy took over about 40 s. Fixed in 8ea28e4 (failed first: 10 failures, 1 error) with a mark in `user_version` and a keeper that waits while its monitor copies. Re-review approved.
- An upgrade that only adds indexes or the trigger saves no copy: it rewrites no data. A later data change not tied to a new table or column would need its own rule.
- Python: applies at the next monitor start. The keeper's wait applies only after the keeper itself restarts (owner).
- Left over, minor: a copy that stalls but stays alive is never killed (`serve.py` `copying`); if a cut-off upgrade is followed by older code and then retried, the earlier copy is kept and lacks the newer rows; the single slot is replaced by the next real upgrade.
- Not tested: real or large database, copy duration, real keeper and monitor, real full disk, `portable.py` export or restore.

## R9 G3, review of 5c73645..aa698f6 (2026-12-26)

Verdict on the range: **HOLD**, on finding 1. Line numbers are at 37632b5. No finding was fixed this round.

1. Major if the advertisement rate is high (Core). `collectors.py:50`: every PC Bluetooth advertisement is stored. The old build kept at most one row per device every 2 s. Reproduced with made-up data: 10,000 repeats made 10,000 rows of about 526 bytes, 1.2 ms per write on the event loop. At an assumed 20 a second that is about 0.9 GB a day, more with backups; a full disk stops recording. The real rate was not measured.
2. Medium (owner). `serve.py:32`: the data folder moved from `BeaconDesk` to `BeaconDesk-dev` with no migration, and `portable.py export` looks only in the new one. Old files are not deleted.
3. Medium (owner). Removed and not replaced: unknown-device and arrival alerts, join and leave history, Remote ID decoding (the phone still sends it, `Pixel/RadioStats.java:119`), trip GeoJSON and reading export, route playback (`library.py:289` `query()` has no caller outside tests), starting a measurement session, the 24-hour and 7-day cleanup, the `routes.js` and `signals.js` tests, and the old list of known risks.
4. Minor (Core). `collectors.py:236,284`: a cached phone reading can be counted twice when the rounded age shifts by a second.
5. Minor (Core). `collectors.py:152`: with no matching router a traceback is logged about every 25 s, and `monitor.log` rotates only at monitor start.

Map and screen files: no new finding. Device names are escaped, GPS, Bluetooth and Wi-Fi stay distinct, nothing derives position from signal strength. No new privacy or network exposure found.

R7 findings at this commit: 1 and 3 fixed (1 not compiled); 2 and 4 to 10 still present.

Covered: the changed Python, new dashboard files, changed tests, deleted `presence.py`, `routes.js`, `signals.js` and its test, main doc changes; check passed at aa698f6 (55 tests). Partly read: `dashboard.css` (added lines), deleted `routes.test.js` (searched only), old `dashboard.js`, `index.html`, `signals.css`, some deleted records. Not covered: Java compile, phone, real browser, running server, real radios and router, `tests/smoke.py`.

## R10 Core, W1 and F9 (2026-12-26)

- Base 17f1f26. a9fb0c9 (W1) and a3548c7 (F9), merged as 3d95de8: `collectors.py`, `inventory.py`, `tests/test_collectors.py`, `tests/test_inventory.py`. Independent review approved a3548c7. Check: 174 tests passed on a3548c7 (builder and reviewer) and on 3d95de8.
- W1: at most one `PC BLE` history row per device every 2 s (monotonic clock; a failed write does not count). Current signal, name, kind, evidence, metadata and the walking guide still update on every advertisement. Stored rows are real readings as received; no row is deleted or changed.
- No longer kept: PC advertisements within 2 s of the last stored one for that device get no history row and are not counted, so their signal variation is lost from history. The map's 10 s PC averages use fewer samples.
- F9: a cell reading, or an access point row without a tick (a shape the current phone source does not send), is dropped if a stored one is within 2 s with the same device, source, signal, serving flag and frequency. This can drop a real reading or a neighbour cell identical in all of those. A repeat arriving more than about 2 s late is still stored twice.
- F9: an identical traceback is logged once until that collector works again.
- Failed first (builder's record): W1 3 failures of 168, F9 6 failures of 174. Two test cases and one fake were corrected during F9.
- Left over, minor: the phone's "Cached signal only" cell fallback (`Pixel/RadioStats.java:108`) sends age 0, so every report is still stored (F10). Each advertisement still costs one write transaction on the event loop. A PC clock set far back can drop a matching cell reading. Tests do not catch removal of the frequency or legacy/cell filter in the new query.
- Python: applies at the next monitor start.
- Not tested: real Bluetooth, Wi-Fi, router, phone, advertisement rate and disk growth, real `aiohttp` errors, running server, `tests/smoke.py`, Java.

## R11 Core, F4, F7 and F5 (2026-12-26)

- Base dc725bb. F4 (78050d3) and F7 (35028a0) with the `monitor.py` line (63ac4b8), merged as 9092cea. F5 (bf41b1c), merged as cd7cbd3. Independent review approved 63ac4b8 and bf41b1c. Check: 187 Python tests on 63ac4b8 and 9092cea; 197 on bf41b1c and cd7cbd3; `atlas.js` checks passed on each. main never held F7 without the line.
- F4: solved radio fits are kept in memory and reused when the solver's inputs are identical. The first load is still about 13 s.
- F7: a clicked PC position carries the accuracy of its zoom; rougher than 35 m joins no fit and is not sent to the phone. Use automatic location removes a placed point. Failed first: with the old line, 3 failures of 187 (accuracy 4 and 60 not stored, -1 accepted).
- F5 (finding 5): the PC keeps its automatic Windows fix unless a new one is farther than 35 m and its own error, has under half the held error, or is the first of 35 m or better. Server side only; no phone build needed. Failed first (builder's record): 20 errors without `settle`, then 2 failures with `locate()` unchanged.
- Python applies at the next monitor start; the screen files are live now. Until then a click's accuracy is dropped and the point counts as 4 m, also after the restart.
- Left over, minor: F11 to F14 in ROADMAP. "So jitter does not restart the walking guide" in MAP.md is broader than the code: a monitor start or a single fix more than 35 m off can still restart it.
- Not tested: real Windows Location jitter, so whether 35 m is the right threshold; real browser; running server; `monitor.py` as a whole (only `place()` and `locate()` are compiled and run); phone and Java; cache speed or memory on real survey volumes; `tests/smoke.py`.

## R12 Core, D3, F8 and F13 (2026-12-26)

- Base a47a027. D3 bf382e8 (merged 790e903), F8 f315f4a (merged 56b0441), F13 8562c8a (written by the Core lead, merged 2e5eb26). One independent reviewer approved all three. Check: 218 Python tests and the dashboard checks passed on a detached merge (reviewer) and on 2e5eb26.
- D3: the copy before an upgrade reports progress, and the keeper stops waiting after 300 s without any. A retried upgrade keeps the first copy and saves the current database to `history.before-upgrade.retry.db` (also in `portable.py` export and restore). A later start that finds the upgrade complete clears the mark. Failed first: 14 failures of 206.
- D3 left over, minor: a newer upgrade cut off, then an older version that upgrades and finishes, lets the next newer upgrade replace the original copy (rows are kept, the original layout is not); an old retry file stays after a later upgrade; a final flush over 300 s would be killed and repeated; a retry needs room for one more copy.
- F8: a vendor list is saved only if it ends with a newline and has at least 10,000 entries; a cut-off cached one is fetched again and used meanwhile; one odd line is skipped; cut downloads are caught; a later table no longer changes the last router device. `airwaves.py` unchanged: 5000 MHz as channel 0 left as is (standard not checked). Failed first: 10 failures, 2 errors.
- F13: a number too big for a float is refused (400 from a click, not placed from the phone, ignored in `anchor.json`) through `server.anchor_or_none`; the validators in `atlas.py` (Map's) are unchanged. Failed first: 8 errors of 202. The 35 m gate and clear-path tests are new coverage; on a broken copy both failed.
- F13 still open: a good held fix can outlast a real move while later fixes are rough, and the held fix is lost at a monitor start.
- Python applies at the next monitor start; the keeper's new wait only after a keeper restart (owner).
- Not tested: real or large database, copy and flush time, full disk, real keeper and monitor, running server, real vendor list and router page, Windows Location, phone, radios, `tests/smoke.py`, Java.

## R15, F17 (2026-12-27)

- First cycle under one gatekeeper. Builder 612164a, one reviewer, merged through `alpha-latest` as ac58f6c and pushed. 346 Python tests and the dashboard checks passed.
- The HQ git blocks were in place: commits, the merge and the push on `main` went through with the Director's flag. A refusal without the flag was not tried in this cycle.

## R16, R14 targets (2026-12-27)

- `collector.py` lists the 15 devices the PC hears strongest and Ranger records only those; a moved corner restarts by itself; the bottom corners are scanned upside down. Merged through `alpha-latest` as 9963b19. Source only.

## R17, F19 (2026-12-27)

- `server._run` replaces undecodable bytes and never returns None. Merged through `alpha-latest` as c425721. S2 left: it needs a keeper restart to take effect.
