# Handoff

The project is KeysAndMovingPs/BeaconDesk (private). Start at the repository root.

## R15, first Director cycle under one gatekeeper (2026-12-27)

- Cost card (before the round): about 3% of the 5-hour window and 1% of the weekly window, 20 minutes, no owner time, confidence medium. Usage at 09:37Z: 5-hour 14%, weekly 10%. Fits.
- Scope: F17 only, one builder and one reviewer, no lead. Files: `server.py`, `tests/test_location.py`. No overlap with R13/R14.
- HQ git blocks were installed in the main checkout on 2026-12-27 by the Board Chair, from HQ 27b4115 (ROADMAP H1). Found while trying them on Windows: without the flag, `main` can still be moved back to any commit already on `origin/main`.

## State at 2026-12-26

- `main` was `3a0ddb4` before the agent chain was set up. Phone app source is 1.10 (versionCode 12). What is installed on the phone was not checked.
- The server was running from the main checkout: `serve.py run --restore-link`.
- The rebuild (`aa698f6` and after) removed the earlier role files. `radar-mapping` holds that earlier chain, its records and an unmerged radar view. Its ports (18769, 18770) and data folder are the old build's.
- SCORECARD and LOG entries up to BD-05 describe the old build.

## Waiting on the owner

1. Is `%LOCALAPPDATA%\BeaconDesk` (old data and the APK signing key) still needed? The rebuild does not read or export its history (R9 G3 finding 2). Blocks nothing. Recommendation: keep it.
2. A real export and restore to prove the data copy. Blocks goal 2's last step. Recommendation: after the backup work lands.
3. Field test with known transmitters. Blocks goal 3.
4. May the Director test on the phone whether Bluetooth scanning continues with the screen off (R7 finding 2)? Blocks F2. Recommendation: yes, together with the next phone build.
5. Answered: the owner said yes on 2026-12-26, and the Director restarted the keeper and the monitor at 16:52. `serve.py status` showed both up, so the server Python merged through R12 is running. A PC position clicked on the map before the restart still counts as 4 m: set it again.
6. May the phone app be built and installed, so F1 reaches the Pixel? Blocks F1 being live. Recommendation: yes, together with question 4.
7. Should any feature the rebuild removed come back, such as arrival alerts, Remote ID or export (R9 G3 finding 3)? Blocks G4. Recommendation: choose now that W1 is in.
8. Answered: the owner said yes on 2026-12-26, sizes and file ending only. Baseline at 2026-12-26 21:39: `history.db` 150,921,216 bytes, `-wal` 4,214,792, `-shm` 32,768. The second reading is due about 21:43 on 2026-12-27. Vendor list (F18): 3,211,537 bytes, ends with a newline, not rewritten by the 16:52 restart; entries were not counted.

## Next action

R12 is done: D3 (790e903), F8 (56b0441) and F13 (2e5eb26) merged; see [LOG](LOG.md). They are running since the restart (question 5). Still open from F13: a held fix can outlast a real move, and is lost at a monitor start. New small follow-ups: F15 to F18.
R11 is done: F4 and F7 (9092cea) and F5 (cd7cbd3) merged; see [LOG](LOG.md). Their Python, and W1 and F9 from R10, are running since the restart (question 5). Finding 2 of R7 (question 4) is still open. Small follow-ups are F11 to F14 in [ROADMAP](ROADMAP.md). The Map & dashboard lead's own list of minor open items was not handed to Core and is still to be added.
