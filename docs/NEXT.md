# Round BD-02 (integrated)

Base e82803d. Sole Core lease. Usage at planning 50% of 5-hour, 41% weekly. Owner, 2026-12-26: "fix the phone security problem, then update the phone app". Director scope: only the PC's adb pairing path may set the key or redirect the link; fix `import re` in connect.py; independent review of all of Pixel/ before the owner installs over app 1.4. HOLD only for data loss or a security hole this update introduces or was meant to close. Core may merge and push. The Director builds and installs.

| ID | Lead | State | Paths | Result |
| --- | --- | --- | --- | --- |
| S1 | Core | integrated | Pixel/, receiver.py, monitor.py, check.py, tests/test_pixel.py | a2328d6, 72a48e0. Pairing limited to adb; PC proves the key before the phone sends; app 1.7 (8). |
| P1 | Core | integrated | Pixel/connect.py | In a2328d6. |

Core wrote both itself in ../bd-work/R2-P1 (no builder), with a separate read-only reviewer. No active file locks. The install is pending with the Director; steps are in HANDOFF.md.

## Proposed for a later round

| ID | Lead | State | Exclusive paths | Acceptance |
| --- | --- | --- | --- | --- |
| M2 | Map & Library | proposed | routes.js, tests/ui/ | Reproduce or rule out a second late fix being missed because loadTrip judges completeness by row count, then omitted from an export. |
| M3 | Map & Library | proposed | signals.js, tests/ui/ | Live mirrored BLE paths split at gaps in pathLayer. |

Standing owner decisions (chat, 2026-12-26): Core may merge to main and push to origin once the check and independent review pass. No deploys, phone installs, app launches, device access, live checks, or real database or log reads without asking.
