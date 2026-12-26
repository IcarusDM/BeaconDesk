# Handoff to the next Director

The project lives at LemonSPY/BeaconDesk on main. Start at this repository root. Original IDs in the bootstrap log refer to the old repository. Use git log for local SHAs.

BD-04 is integrated on base a42d840: Core 4acf1fe and 058023e, Map & Library 7a33a4a (merge c51e0ea), plus these records. It adds portable.py (data copy and restore), holds invalid GPS points, fixes the double Pixel listing and refreshes the role files and plan. No file locks or pending reviews. Worktrees ../bd-work/R1-C1, R1-M1, R1-int, R2-P1, R3-K1, R4-C1 and R4-M hold integrated work only.

Server: the keeper runs the main checkout and was not restarted. The running monitor predates this merge; library.py changes apply at the next monitor start, which adds the rejected_fixes table. No backup is made for that additive table.

Phone: app 1.7 (8), unchanged in BD-04.

First next action: check how the Claude desktop app's private copy of new %LOCALAPPDATA% files affects the running keeper and an export (ROADMAP follow-ups). Then, with the owner's yes, prove the data copy on real data (ROADMAP build plan 2); the owner runs any restore. Still untested: a full wireless-debugging off/on or phone reboot with the keeper running, and the adb server surviving a keeper stop. Still unproven: that an ordinary app is blocked from PairActivity.

Evidence: `python -I -S -B check.py` passed (51 Python tests, 10 route and 4 signal cases). portable.py has only seen synthetic data.
