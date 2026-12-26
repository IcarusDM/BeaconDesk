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
5. May the Director restart the keeper and the monitor, so F3 (cross-site map tile requests, R8) and D1 (copy before upgrade, R9) take effect? Blocks both being fully live. Recommendation: yes, now.
6. May the phone app be built and installed, so F1 reaches the Pixel? Blocks F1 being live. Recommendation: yes, together with question 4.
7. Should any feature the rebuild removed come back, such as arrival alerts, Remote ID or export (R9 G3 finding 3)? Blocks G4. Recommendation: choose after W1.
8. May the Director measure one day of real database growth (R9 G3 finding 1)? Blocks only the severity rating, not W1. Recommendation: yes, sizes only.

## Next action

R9 is done: D1 merged (37632b5) and G3 recorded in [LOG](LOG.md) with a HOLD on code that is already live. D1 applies at the next monitor start; its keeper part needs a keeper restart (question 5 covers the monitor only, so ask for both). The Core lead suggests W1 next. Finding 2 of R7 (question 4) is still open; findings 4 and 8 belong to the Map & dashboard lead.
