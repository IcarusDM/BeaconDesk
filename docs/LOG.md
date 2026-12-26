# Work log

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
