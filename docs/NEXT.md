# Round BD-03 (integrated)

Base 87a8d68. Sole Core lease. Usage at planning 5% of 5-hour, 42% weekly. Owner, 2026-12-26: the PC should restore the phone's connection whenever the phone reappears on wireless debugging.

| ID | Lead | State | Paths | Result |
| --- | --- | --- | --- | --- |
| K1 | Core | integrated | serve.py, check.py, tests/test_serve.py | a2ba96c. The keeper restores the 18770 forward; separate read-only review approved. Keeper restarted and a removed forward restored on the phone; full off/on or reboot not tested. |

No active file locks. Core wrote it in ../bd-work/R3-K1 (no builder).

# Round BD-02 (integrated)

Base e82803d. Sole Core lease. Usage at planning 50% of 5-hour, 41% weekly. Owner, 2026-12-26: "fix the phone security problem, then update the phone app". Director scope: only the PC's adb pairing path may set the key or redirect the link; fix `import re` in connect.py; independent review of all of Pixel/ before the owner installs over app 1.4. HOLD only for data loss or a security hole this update introduces or was meant to close. Core may merge and push. The Director builds and installs.

| ID | Lead | State | Paths | Result |
| --- | --- | --- | --- | --- |
| S1 | Core | integrated | Pixel/, receiver.py, monitor.py, check.py, tests/test_pixel.py | a2328d6, 72a48e0. Pairing limited to adb; PC proves the key before the phone sends; app 1.7 (8). |
| P1 | Core | integrated | Pixel/connect.py | In a2328d6. |

Core wrote both itself in ../bd-work/R2-P1 (no builder), with a separate read-only reviewer. The Director installed app 1.7 on 2026-12-26; pairing and the signed link are proven on the phone, app-blocking is not.

## Proposed for a later round

| ID | Lead | State | Exclusive paths | Acceptance |
| --- | --- | --- | --- | --- |
| M2 | Map & Library | proposed | routes.js, tests/ui/ | Reproduce or rule out a second late fix being missed because loadTrip judges completeness by row count, then omitted from an export. |
| M3 | Map & Library | proposed | signals.js, tests/ui/ | Live mirrored BLE paths split at gaps in pathLayer. |

Standing owner decisions (chat, 2026-12-26): Core may merge to main and push to origin once the check and independent review pass. No deploys, phone installs, app launches, device access, live checks, or real database or log reads without asking.
