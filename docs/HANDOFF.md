# Handoff to the next Director

The project now lives at LemonSPY/BeaconDesk on main. Start at this repository root. The initial four project revisions were copied as source-only commits. Original IDs in the bootstrap log refer to the old repository. Use git log for local SHAs. No merge into the old repository is planned. The Android package needs a local build with the original signing identity.

Core and Map & Library completed one source-review pass. Start fresh leads only once the prior roles are closed. Follow docs/NEXT.md. No worker worktrees or outstanding file locks from bootstrap. Use the single check in CLAUDE.md after inspecting its source.

Remaining evidence includes Windows startup, migration on a private local copy, Android compilation with the existing local signing environment, offline replay, device reconnection and actual browser playback. These require separate local authorization where applicable. Do not use connect.py for verification. The remote issue search was unavailable. No owner approval for deployment or device operations.

The bootstrap command passed five synthetic database cases, Python compilation and browser script syntax. It does not compile Java or exercise a browser. The baseline came with no BeaconDesk tests. The initial regression cases followed the edits and lack pre-fix failure evidence. Keep the integration gate closed until Core accounts for the missing evidence and independent review.
