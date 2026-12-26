# Handoff

The project is LemonSPY/BeaconDesk (private). Start at the repository root.

## State at 2026-12-26

- `main` was `3a0ddb4` before the agent chain was set up. Phone app source is 1.10 (versionCode 12). What is installed on the phone was not checked.
- The server was running from the main checkout: `serve.py run --restore-link`.
- The rebuild (`aa698f6` and after) removed the earlier role files. `radar-mapping` holds that earlier chain, its records and an unmerged radar view. Its ports (18769, 18770) and data folder are the old build's.
- SCORECARD and LOG entries up to BD-05 describe the old build.

## Waiting on the owner

1. Is `%LOCALAPPDATA%\BeaconDesk` (old data and the APK signing key) still needed? Blocks nothing. Recommendation: keep it.
2. A real export and restore to prove the data copy. Blocks goal 2's last step. Recommendation: after the backup work lands.
3. Field test with known transmitters. Blocks goal 3.
4. May the Director test on the phone whether Bluetooth scanning continues with the screen off (R7 finding 2)? Blocks F2. Recommendation: yes, together with the next phone build.

## Next action

R7 is done: G1 merged (da99da5), G2 recorded in [LOG](LOG.md) with a HOLD on code that is already live. The Director chooses the next round; the Core lead suggests F3, then F1 and S3 (none needs the owner to write; F1 needs the owner to build the phone app), then G3. Findings 4 and 8 belong to the Map & dashboard lead. Question 4 below is new.
