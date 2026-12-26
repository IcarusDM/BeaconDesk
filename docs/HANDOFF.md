# Handoff to the next Director

The project lives at LemonSPY/BeaconDesk on main. Start at this repository root. Original IDs in the bootstrap log refer to the old repository. Use git log for local SHAs.

BD-02 is integrated: a2328d6 and 72a48e0 on base e82803d, plus this record. No file locks or pending reviews. Worktrees ../bd-work/R1-C1, R1-M1, R1-int and R2-P1 are on integrated branches and hold nothing outstanding.

Server: an outside old monitor was running when the keeper first started. It stopped on its own about 03:00 and the keeper started this repository's monitor. The owner approved the switch. No database upgrade ran. A hash-checked copy without key files is in backups/pre-switch-2026-12-26/.

Phone update, 2026-12-26, done by the Director with the owner's approval: the monitor was restarted on e4a1342; app 1.7 (8) was built, signed with the existing key and installed over 1.4 with connect.py; the dashboard forward (18769) was removed; the pairing key was rotated (old pixel.key deleted unread, new one made by the monitor) and the phone paired again. After wireless debugging was turned back on and the 18770 forward restored by hand, the phone showed "PC connected · Ready".

BD-03 (a2ba96c on base 87a8d68): the keeper now restores the 18770 forward by itself. No locks or pending reviews; worktree ../bd-work/R3-K1 holds nothing outstanding.

The keeper was restarted 2026-12-26 09:31 on 7fd10fd. After the Director removed the phone's 18770 forward, the keeper restored it within 45 s and the phone showed "PC connected".

First next action: with the keeper running, turn wireless debugging off and on (or reboot the phone) and check that "PC connected" returns. If it does not, check whether adb reconnected the phone at all. Also still untested: the adb server surviving a keeper stop. Phone access needs the owner's yes.

Still unproven: that an ordinary app is blocked from PairActivity.

Evidence: `python -I -S -B check.py` passed (31 Python tests, 8 UI cases). Java compiled and the manifest linked in scratch only; a JVM client and the real aiohttp receiver completed the signed exchange on a random loopback port with a made-up key.
