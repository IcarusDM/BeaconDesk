# Handoff to the next Director

The project lives at LemonSPY/BeaconDesk on main. Start at this repository root. Original IDs in the bootstrap log refer to the old repository. Use git log for local SHAs.

BD-02 is integrated: a2328d6 and 72a48e0 on base e82803d, plus this record. No file locks or pending reviews. Worktrees ../bd-work/R1-C1, R1-M1, R1-int and R2-P1 are on integrated branches and hold nothing outstanding.

Server: an outside old monitor was running when the keeper first started. It stopped on its own about 03:00 and the keeper started this repository's monitor. The owner approved the switch. No database upgrade ran. A hash-checked copy without key files is in backups/pre-switch-2026-12-26/.

First next action: the Director updates the phone, after the owner's yes. Order matters.

1. Restart the monitor so it loads the new receiver.py: `python serve.py stop`, then `python serve.py` in the background, then `python serve.py status`. The new app cannot sync with a monitor started before this merge; it keeps its points and shows "PC not verified".
2. On the phone, stop the receiver.
3. Confirm the existing signing key is present, without reading it: `Test-Path "$env:LOCALAPPDATA\BeaconDesk\receiver-debug.jks"`. If False, stop: Build.ps1 would create a new one.
4. From the main checkout, in PowerShell: `.\Pixel\Build.ps1`.
5. With the Pixel connected and authorized: `python Pixel\connect.py` (USB) or `"Wireless Pixel.cmd"`. It installs over the old app, forwards port 18770 and pairs with the same key. It also opens the dashboard in the browser.
6. If install reports a signature mismatch, stop. Never uninstall: that erases the queued points and key.
7. Clear an old dashboard forward with `adb reverse --remove tcp:18769` (an error that none exists is fine; adb may be at `$env:USERPROFILE\Downloads\platform-tools\adb.exe`).
8. On the phone, tap Start Bluetooth receiver. Expect "PC connected".

Not proven: no device was used. See ROADMAP.md for what source tests cannot show and for the optional key rotation.

Evidence: `python -I -S -B check.py` passed (23 Python tests, 8 UI cases). Java compiled and the manifest linked in scratch only; a JVM client and the real aiohttp receiver completed the signed exchange on a random loopback port with a made-up key.
