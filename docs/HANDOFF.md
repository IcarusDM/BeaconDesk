# Handoff

The project is LemonSPY/BeaconDesk (private). Start at the repository root.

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
5. May the Director restart the keeper and the monitor, so F3 (cross-site map tile requests, R8), D1 (copy before upgrade, R9), W1 and F9 (R10), F4, F5 and F7 (R11) take effect? Blocks them being fully live. The new map screen is already live against the old server Python: a click on the map says how accurate it is, but that is not stored, and the point counts as 4 m even after the restart. Set the PC position again after the restart if it was clicked before it. Recommendation: yes, now.
6. May the phone app be built and installed, so F1 reaches the Pixel? Blocks F1 being live. Recommendation: yes, together with question 4.
7. Should any feature the rebuild removed come back, such as arrival alerts, Remote ID or export (R9 G3 finding 3)? Blocks G4. Recommendation: choose now that W1 is in.
8. May the Director measure one day of real database growth (R9 G3 finding 1)? Shows whether the W1 limit is enough; blocks nothing. Recommendation: yes, sizes only.

## Next action

R12 is done: D3 (790e903), F8 (56b0441) and F13 (2e5eb26) merged; see [LOG](LOG.md). Question 5 now also covers these; their Python applies at the next monitor start and the D3 keeper wait after a keeper restart. Still open from F13: a held fix can outlast a real move, and is lost at a monitor start. New small follow-ups: F15 to F18. R12 scores are not yet in the SCORECARD.

R11 is done: F4 and F7 (9092cea) and F5 (cd7cbd3) merged; see [LOG](LOG.md). Their Python, and W1 and F9 from R10, apply at the next monitor start (question 5; D1's keeper part also needs a keeper restart, so ask for both). Finding 2 of R7 (question 4) is still open. Small follow-ups are F11 to F14 in [ROADMAP](ROADMAP.md). The Map & dashboard lead's own list of minor open items was not handed to Core and is still to be added.
