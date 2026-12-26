# Handoff to the next Director

The project lives at LemonSPY/BeaconDesk. Start at the repository root.

**main is 5c73645**, the version before the map work. The owner asked to keep it that way (2026-12-26). The main checkout is what the keeper serves.

**radar-mapping** holds all of BD-05: area estimates (locate.py), the radar API (radar.py, monitor.py), the radar view and these records. Independent review approved e08f290; later commits are text only. `python -I -S -B check.py` passed there (70 Python tests, 17 radar, 11 route, 4 signal cases). Nothing on it has run against real data, a live server or real imagery. Worktree ../bd-work/R5-C1.

First next action: ask the owner whether and when radar-mapping goes to main. After that and a monitor start, set a home location and check the radar with them. Areas need two walks around an access point, 30 minutes apart, with GPS recording and the phone connected to the PC; only Wi-Fi readings taken after that start record the address type, so older walks place nothing.

Then: the Claude desktop app's private copy of new %LOCALAPPDATA% files. On 2026-12-26 the owner checked and found no private copy of the data folder under Packages\*\LocalCache\Local, so it is not affecting data now. Check again before the first export. Then, with the owner's yes, prove the data copy on real data (ROADMAP build plan 2).

The Director was to stop the server after this session's final report. Phone: app 1.7 (8), unchanged.

Still untested: a full wireless-debugging off/on or phone reboot with the keeper running, and the adb server surviving a keeper stop. Still unproven: that an ordinary app is blocked from PairActivity.
