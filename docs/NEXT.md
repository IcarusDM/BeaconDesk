# Current plan

## Goals, in order (owner, 2026-12-26)

1. Close the check's gaps and independently review `aa698f6..3a0ddb4`, which has no review record.
2. Back up before every database upgrade, and prove a data copy and restore (the real run needs the owner's yes).
3. Field-test the map against transmitters at known positions (needs the owner).
4. Stop the phone losing queued data (needs a phone install: ask).

## Standing owner decisions (2026-12-26)

- Plan usage: normal work up to 95% of any window, nothing above it. Never buy extra usage.
- Core merges to `main` and pushes after the check and a full diff read, with review for sensitive work.
- Phone builds and installs, server stop and restart, and real data stay ask-first. The Director starts the server if it is down.
- Weekly release, Sunday 18:00.
- `radar-mapping` stays unmerged, for reference.
- Both `%LOCALAPPDATA%` data folders are real and off-limits.
- The Map & dashboard lead starts only when there is map or screen work.

## Next round: R9

D1 (goal 2: every path that upgrades an old database saves a copy first) and G3 (review the rebuild, `5c73645..aa698f6`). See [ROADMAP](ROADMAP.md). F4 and F7 wait for a map round.

R8 is done: F3, F1 and S3 merged at a2d05fd.

## Round R6 (trial, done)

| ID | Lead | State | Files | Done test |
| --- | --- | --- | --- | --- |
| T1 | Core | integrated | `tests/test_gateway.py` (new), `check.py` (add `gateway.py` to the copied sources only) | Made-up router pages cover `associations()`: a good table, a short row, an unknown state, an empty table and a cut-off page. No change to `gateway.py`. The check passes. |
