# Current plan

Owner, 2026-12-26: "now lets start working on server and build plans and you get it built." Server means the BeaconDesk server on this PC (serve.py, monitor, data), not a hosted one. Data safety and portability come first. Also: "I want to store data and needs to able to bring all data olonh with it some how."

The prioritised plan is the build plan in [ROADMAP](ROADMAP.md). Earlier rounds are in [LOG](LOG.md).

## Round BD-05

Done on branch radar-mapping (base 5c73645), approved, not merged to main by the owner's word: "keep main as version before adding the map stuff". Next: see [HANDOFF](HANDOFF.md) and "Radar and mapping" in [ROADMAP](ROADMAP.md). No file locks.

## Round BD-04

Base a42d840. Sole Core lease. Usage at planning: 5-hour 0%, weekly 43%. Core wrote A1 and C2-C4 itself in ../bd-work/R4-C1; no file locks remain. Next: ROADMAP build plan 2 onward.

| ID | Lead | State | Paths | Acceptance |
| --- | --- | --- | --- | --- |
| A1 | Core | integrated | *.md, docs/ | Role files and records match the code and how rounds run. No gate loosened. |
| C2 | Core | integrated | portable.py, check.py, tests/test_portable.py, README.md | One verified copy of all PC data while the monitor runs; restore never overwrites; no keys. |
| C3 | Core | integrated | library.py, tests/test_archive.py | An invalid GPS point is held and kept; the rest of the batch syncs. |
| C4 | Core | integrated | Pixel/connect.py, tests/test_pixel.py | One Pixel on two wireless entries is listed once. |
| M2 | Map & Library | integrated | routes.js, tests/ui/ | A second late fix is not missed or left out of an export. |
| M3 | Map & Library | integrated | signals.js, tests/ui/ | Live mirrored BLE paths split at gaps. |

## Standing owner decisions

Chat, 2026-12-26: Core may merge to main and push to origin once the check and independent review pass. No deploys, phone installs, app launches, device access, live checks, or real database or log reads without asking. The one exception is the Director running serve.py ([DIRECTOR.md](../DIRECTOR.md#the-server-owner-2026-12-26)).
