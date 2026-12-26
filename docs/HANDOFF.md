# Handoff to the next Director

The project lives at LemonSPY/BeaconDesk on main. Start at this repository root. The initial four project revisions were copied as source-only commits. Original IDs in the bootstrap log refer to the old repository. Use git log for local SHAs. No merge into the old repository is planned. The Android package needs a local build with the original signing identity.

BD-01 is integrated. Base 3e07295, combined code tree 3defdc8, with the record commit on top. C1 is 1f3eb75 and M1 is 46a25fc. No file locks, pending reviews or unanswered Director questions. Worktrees ../bd-work/R1-C1, R1-M1 and R1-int remain on integrated branches and hold nothing outstanding. Builder outputs sit in ../bd-scratch, outside Git.

First next action: read the release blockers and backlog in docs/ROADMAP.md, then decide whether to start the proposed BD-02 in docs/NEXT.md. Use the single check in CLAUDE.md after inspecting its source.

Evidence: `python -I -S -B check.py` passed on the combined tree (11 archive tests, 8 UI cases). The earlier archive cases have retroactive, partial pre-fix evidence only, not failing-first; see LOG. Independent review now covers 26cb0fb..54ac0f8, serve.py, check.py and this round's changes. 65e609e and 26cb0fb as whole diffs and several older files remain unreviewed and open for the release gate.

Remaining evidence includes Windows startup, migration on a private local copy, Android compilation with the existing local signing environment, offline replay, device reconnection and actual browser playback. These require separate local authorization where applicable. Do not use connect.py for verification. The remote issue search was unavailable. No owner approval for deployment or device operations.

2026-12-26: the Director runs `serve.py` (DIRECTOR.md). A monitor that predates this checkout was still running; the keeper watches it and takes over only if it stops. Until then this repository's Python and dashboard files are not what is being served.
