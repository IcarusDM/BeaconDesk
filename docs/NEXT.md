# Next round BD-02 (proposed only, not started)

The Director has not approved or started this round. Record the exact base SHA and usage before assigning work. No active file locks.

| ID | Lead | State | Exclusive paths | Acceptance |
| --- | --- | --- | --- | --- |
| P1 | Core | proposed | Pixel/connect.py, its synthetic test, check.py only if needed to run it | High priority. Failing-first case for the missing `import re` (pairing through the script cannot complete), then the smallest fix. No device, adb or install. Independent review required. |
| M2 | Map & Library | proposed | routes.js, tests/ui/ | Reproduce or rule out a second late fix being missed because loadTrip judges completeness by row count, then omitted from an export. |
| M3 | Map & Library | proposed | signals.js, tests/ui/ | Live mirrored BLE paths split at gaps in pathLayer. |

Pixel/ is limited to one builder. P1 and Map tasks do not share paths. check.py today copies only library.py and the tests, so a test of connect.py needs that accounted for without weakening the check.

Standing owner decisions (chat, 2026-12-26): Core may merge to main and push to origin once the check and independent review pass. No deploys, phone installs, app launches, device access, live checks, or real database or log reads.

Open question: choose when to schedule a separately approved local upgrade review. Read the release blockers in ROADMAP.md first.
