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
5. May the Director restart the monitor so F3 (cross-site map tile requests, merged in R8) takes effect? Blocks F3 being live. Recommendation: yes, now.
6. May the phone app be built and installed, so F1 reaches the Pixel? Blocks F1 being live. Recommendation: yes, together with question 4.

## Next action

R8 is done: F3, F1 and S3 merged and recorded in [LOG](LOG.md). F3 takes effect at the next monitor start. F1 is source only: building and installing the phone app needs the owner's yes. The Core lead suggests D1, then G3. Finding 2 (question 4) is still open; findings 4 and 8 belong to the Map & dashboard lead.
