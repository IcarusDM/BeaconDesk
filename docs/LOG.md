# Work log

## Standalone repository

The owner requested a project-only repository. Imported the four BeaconDesk revisions into main, omitting the old APK throughout history. Updated the Director handoff and project paths. The original repository and its branches remain available. No app or device operations.

## Bootstrap / codex/beacondesk-director

- Added project-local Director, Core and Map & Library responsibilities. Kept CAP-3D outside their authority. Found no previous BeaconDesk suite. Added a synthetic archive check.
- fd0cb48 continued the prior GPS queue and archive. Added ordered Bluetooth placements, archive sessions, scoped exports, route replay and saved tile fallback. Review identified a stalled conflict queue and stale selection pages. Conflicts now stay in the upgraded phone outbox while other readings sync. No automatic conflict resolution.
- Existing Android artifact predates the source edits. No rebuild, signing, installation, app launch, device access, real database operation or live check during bootstrap. Root project tests are separate.
- The isolated check passed five synthetic archive tests, Python compilation and dashboard JavaScript syntax. The first run exposed a bad HTTP exception stub in the harness. Corrected the stub and reran the entire check. These tests were added after the initial implementation. Browser playback and Android remain unverified.

## Server keeper

Rule change: the Director starts `serve.py` and keeps it running. Why: the owner asked for it on 2026-12-26. Better product: recording doesn't stop unnoticed. Tested with a fake monitor, spare ports and a made-up database: outside monitor left alone, takeover with backup, restart after a kill, stop. Not tested: the real monitor under the keeper, the real database upgrade, a hung monitor, the keeper being force-killed.
