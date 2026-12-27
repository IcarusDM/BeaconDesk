# Releases

A release is a checked, tagged and written-up point on `main`, **weekly on Sunday at 18:00** PC time (owner, 2026-12-26). The first is due **2027-01-03**. There have been no releases or tags before.

Merging is not releasing, but the running server serves the main checkout, so merged work can be live before its release.

## The week

Saturday 18:00: freeze, fixes and docs only; unfinished work moves to the next week. Sunday 18:00: release. A week with a failing check or a major fault is held, and the Director says why.

## Steps (Director)

1. `main` is clean, pushed, and `python -I -S -B check.py` passes on it.
2. Every merged change has its review where one is required.
3. Write `docs/releases/<date>.md`: what changed, what was checked, what was not (Java build, real data, phone, browser, imagery) and known faults.
4. Commit, then `git tag -a r<YYYY-MM-DD>` on that commit, then push `main` and the tag.

No GitHub release page, APK build or phone install without the owner's yes. A phone change that needs installing is listed as "built by nobody yet, not on the phone".

Upgrade the PC before the phone. The database upgrade is one-way: old code cannot write to an upgraded database.

## Due 2027-01-03

Goals 1 and 2 of [NEXT](NEXT.md): close the check gaps, review the unreviewed commits, back up before every database upgrade.
