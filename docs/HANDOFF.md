# Handoff

The project is KeysAndMovingPs/BeaconDesk (private). Start at the repository root.

## Owner-approved actions (2026-12-27)

- Owner's words, in the Director's chat: "I approve these three, one at a time, and ask me when you need me at the TV or with the phone": (1) question 10: compile, sign and install the new Ranger, forward port 18872, create the collector's key file, run `collector.py`; (2) question 3: the map field test; (3) question 2: a real export and restore, "You may stop and restart the server for it. Keep the old data with --set-aside, delete nothing, and don't upload the copy." And: "This does not start new development cycles."
- (1) done up to the owner's try at the TV. Built from b77411a (offline, detached worktree `../bd-work/ranger-build`), signed with the Ranger debug key, same certificate as the earlier APK, installed on the Pixel (2026-12-27 04:13 PC time), port 18872 forwarded. A collector started at 02:23 from older code was stopped and the current one started from this chat; its list holds 15 devices. The key file `D:\BeaconDeskBuild\collector.key` already existed and was reused, not read.
- (1) tried by the owner the same day: "All four passed". The collector's counts: 71 readings and 12 hellos accepted, none rejected. First attempt sent nothing because the 18872 forward had dropped from the Pixel; adding it again fixed it (the keeper restores only 18770). The collector was stopped afterwards. No positions were looked at or claimed.
- (2) setup given to the owner; the owner chose to "Skip to export", so the walk has not been done.
- (3) done on 2026-12-27. Server stopped 04:28:52, started again 04:30:01 (about 70 s not recorded), with `serve.py run --restore-link` in this chat's terminal tab "BeaconDesk server"; it now runs the current Python. Verified copy: `D:\BeaconDesk-backups\beacondesk-data-20261227.zip` (101 MB, private, not uploaded). Restored with `--set-aside`; old files are in `%LOCALAPPDATA%\BeaconDesk-dev\replaced-20261227-042932`. Nothing deleted.
- Proof: `history.db` and both snapshots have equal row counts per table before and after and pass `quick_check`; 957 images and `manuf` identical; `pixel.key` and `anchor.json` were not moved (neither is in the copy). Not proven: restore on a second PC.
- Size reading (part of question 8): `history.db` 150,921,216 bytes on 2026-12-26 21:39, 192,139,264 on 2026-12-27 04:28, about 41 MB in 7 hours. `C:` had about 5 GB free. The 21:43 reading is still due.

## R17, F19 (2026-12-27)

- Cost card (before the round): about 2% of the 5-hour window and under 1% of the weekly window, 10 minutes, no owner time, confidence high. Usage at 09:48Z: 5-hour 18%, weekly 11%. Fits.
- Scope: F19, one builder, files `server.py` and `tests/test_location.py`. No reviewer unless the diff touches something the gates name.
- S2 was not picked: it lives in `serve.py`, so it would not apply until a keeper restart (owner), and Windows will not rename a log the monitor holds open, so it needs a riskier rewrite of how output is collected.

- Completed: F19. 5d53161 (builder), 8026bd0 (alpha-latest), c425721 on `main`, pushed. A byte the codec cannot decode no longer loses the whole `getmac` or location output. Failed first: 1 error and 1 failure of 365.
- Check: 365 Python tests and the dashboard checks passed on 8026bd0 and c425721. No reviewer: the Director read the whole diff and it touches nothing the gates name. No failures or crashes.
- Actual cost: 5-hour 18% to 19%, weekly 11% unchanged, about 4 minutes to the push, no owner time.
- Python applies at the next monitor start (also F17 from R15). No restart was asked for or done.
- Not tested: real `getmac` or PowerShell, a localized Windows (the bug was never reproduced for real), the running monitor and its locate task.
- Open branches: the "beacondesk" chat's `build/bd-R13-*` and `build/bd-R14-targets`, untouched. Questions: unchanged (1-4, 6, 7, 9, 10).
- Still due: the second database size reading, about 21:43 on 2026-12-27 (question 8). No reminder exists.
- Next action: little of value is ready without the owner. Left are small Map items (M1, F15, F16, F11, F12) and S2. Recommendation: no further automatic cycle until a question above is answered, unless test coverage on the screen (M1, F15, F16) is wanted.

## R16, gate `ready/core-R14-targets` (2026-12-27)

- Cost card (before the round): about 5% of the 5-hour window and 1% of the weekly window, 20 minutes, no owner time, confidence medium. Usage at 09:43Z: 5-hour 16%, weekly 11%. Fits.
- Scope: gate 2faa59c (Core's work from the setup chat): one reviewer, no builder. Merging is not building, installing or running it. Asked for by the Board Chair after checking R15.

- Completed: R14 (top-15 targets, automatic rescan). 2faa59c (main c622cc8 merged into 216bb8e), a107e11 (alpha-latest), 9963b19 on `main`, pushed. The Director read the whole diff; one reviewer approved 2faa59c.
- Check: 363 Python tests and the dashboard checks passed on a107e11 and 9963b19 (reviewer: 362 on 2faa59c). Keeper and dashboard up afterwards. No failures or crashes.
- Live effect: source only. The server does not run `collector.py`, and nothing was built, installed or run.
- Tell the owner before the first run (reviewer): starting `collector.py` now scans this PC's Wi-Fi and Bluetooth, with no switch to turn it off (`bleak`'s scan is probably active, so it transmits), and anyone holding the Beacon key who can reach the port can ask for the list of nearby addresses.
- Not tested: Kotlin was not compiled in this cycle (the setup chat reports an `assembleRelease` by the earlier review; not verified here), any phone behaviour, reverse portrait, real `bleak`, Wi-Fi scan or sockets, the geometry with the TV on the floor.
- Actual cost: 5-hour 16% to 18%, weekly 11% unchanged, about 4 minutes to the records, no owner time.
- Open branches: `build/bd-R13-*`, `build/bd-R14-targets` and their worktrees belong to the "beacondesk" chat and were not touched.
- Still due: the second database size reading, about 21:43 on 2026-12-27 (question 8). No reminder exists.
- Next action: F19 or S2, small Core work that needs no owner and no R13/R14 file.

## R15, first Director cycle under one gatekeeper (2026-12-27)

- Cost card (before the round): about 3% of the 5-hour window and 1% of the weekly window, 20 minutes, no owner time, confidence medium. Usage at 09:37Z: 5-hour 14%, weekly 10%. Fits.
- Scope: F17 only, one builder and one reviewer, no lead. Files: `server.py`, `tests/test_location.py`. No overlap with R13/R14.
- HQ git blocks were installed in the main checkout on 2026-12-27 by the Board Chair, from HQ 27b4115 (ROADMAP H1). Found while trying them on Windows: without the flag, `main` can still be moved back to any commit already on `origin/main`.

- Completed: F17. 612164a (builder), 768d58a (alpha-latest), ac58f6c on `main`, pushed. A huge number from Windows Location is now no fix. Failed first: 3 errors of 346 (lat, lon, accuracy). One reviewer approved.
- Check: 346 Python tests and the dashboard checks passed on 768d58a and ac58f6c (reviewer also on 612164a). The keeper and dashboard were up before and after. No failures or crashes.
- Actual cost: 5-hour 14% to 16% (the account's figure, which other chats share), weekly 10% unchanged, about 6 minutes to the push, no owner time.
- Python applies at the next monitor start. No restart was asked for or done.
- Not tested: real Windows Location, running monitor and its locate task, phone, Java, `tests/smoke.py`.
- Scores: in [SCORECARD](SCORECARD.md). Base bb41fe1, code tip ac58f6c.
- Open branches: `ready/core-R14-targets` (2faa59c) was handed over by the "beacondesk" chat during this cycle. NOT read, checked, reviewed or merged. It changes `collector.py`, `Ranger/`, docs and tests. `build/bd-R13-*` and `build/bd-R14-*` and their worktrees are that chat's.
- Due: the second database size reading (question 8, names, sizes and times only, in `%LOCALAPPDATA%\BeaconDesk-dev`) at about 21:43 on 2026-12-27. Not taken: too early. Note any restart or gap in the day. The earlier chat's reminder is cancelled, so no reminder exists.
- Next action: after the Board Chair has checked this cycle, gate `ready/core-R14-targets` (full diff read, check, review: it is networking and phone app).

## State at 2026-12-26

- `main` was `3a0ddb4` before the agent chain was set up. Phone app source is 1.10 (versionCode 12). What is installed on the phone was not checked.
- The server was running from the main checkout: `serve.py run --restore-link`.
- The rebuild (`aa698f6` and after) removed the earlier role files. `radar-mapping` holds that earlier chain, its records and an unmerged radar view. Its ports (18769, 18770) and data folder are the old build's.
- SCORECARD and LOG entries up to BD-05 describe the old build.

## Waiting on the owner

1. Is `%LOCALAPPDATA%\BeaconDesk` (old data and the APK signing key) still needed? The rebuild does not read or export its history (R9 G3 finding 2). Blocks nothing. Recommendation: keep it.
2. Answered: yes on 2026-12-27; done (see "Owner-approved actions"). Restore on a second PC is untested.
3. Field test with known transmitters. Blocks goal 3.
4. May the Director test on the phone whether Bluetooth scanning continues with the screen off (R7 finding 2)? Blocks F2. Recommendation: yes, together with the next phone build.
5. Answered: the owner said yes on 2026-12-26, and the Director restarted the keeper and the monitor at 16:52. `serve.py status` showed both up, so the server Python merged through R12 is running. A PC position clicked on the map before the restart still counts as 4 m: set it again.
6. May the phone app be built and installed, so F1 reaches the Pixel? Blocks F1 being live. Recommendation: yes, together with question 4.
7. Should any feature the rebuild removed come back, such as arrival alerts, Remote ID or export (R9 G3 finding 3)? Blocks G4. Recommendation: choose now that W1 is in.
8. Answered: the owner said yes on 2026-12-26, sizes and file ending only. Baseline at 2026-12-26 21:39: `history.db` 150,921,216 bytes, `-wal` 4,214,792, `-shm` 32,768. The second reading is due about 21:43 on 2026-12-27. Vendor list (F18): 3,211,537 bytes, ends with a newline, not rewritten by the 16:52 restart; entries were not counted.
9. Is the doorway locator request (2026-12-26) with the "beacondesk" chat? The earlier chat asked and had no answer. Blocks planning it. Recommendation: let that chat keep it, since it holds the locator files.
10. Answered: yes on 2026-12-27; done and tried (see "Owner-approved actions").

## Next action

R12 is done: D3 (790e903), F8 (56b0441) and F13 (2e5eb26) merged; see [LOG](LOG.md). They are running since the restart (question 5). Still open from F13: a held fix can outlast a real move, and is lost at a monitor start. New small follow-ups: F15 to F18.
R11 is done: F4 and F7 (9092cea) and F5 (cd7cbd3) merged; see [LOG](LOG.md). Their Python, and W1 and F9 from R10, are running since the restart (question 5). Finding 2 of R7 (question 4) is still open. Small follow-ups are F11 to F14 in [ROADMAP](ROADMAP.md). The Map & dashboard lead's own list of minor open items was not handed to Core and is still to be added.
