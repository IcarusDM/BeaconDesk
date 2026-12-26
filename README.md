# BeaconDesk

A Windows dashboard for revisiting device readings and trips. Pixel GPS records opt-in routes with a local queue. The device library keeps Bluetooth, Wi-Fi and network observations by source and session. Calibrated Bluetooth playback shows both possible sides of the receiver baseline.

## Start a Director chat

Open this repository at the root. Ask the chat to read [CLAUDE.md](CLAUDE.md), [DIRECTOR.md](DIRECTOR.md) and the [handoff](docs/HANDOFF.md). [Next round](docs/NEXT.md) has the current plan and file owners; the [roadmap](docs/ROADMAP.md) has the build plan.

## Development

Run the offline check from the repository root with Python 3.10+ and Node installed.

~~~sh
python -I -S -B check.py
~~~

The check uses a temporary workspace and synthetic data; databases are in memory or inside that workspace. Windows runtime, browser interaction and Android builds require separate evidence.

## Radar

The Radar view draws estimated areas for fixed Wi-Fi access points and lists every other signal without a position. An area is an estimate from signal strength: walls, or a device that moved since it was last walked around, can put the device outside the circle. An area appears only after two walks, at least half an hour apart, that each went around the access point while GPS was recording and the phone could reach the PC. `python locate.py <history.db>` prints the same estimates and changes nothing; its output is private.

## Bring all data along

~~~sh
python portable.py export              # new zip in backups/ (Git ignores it)
python portable.py export E:\          # or a folder or .zip you choose
python portable.py restore <copy>      # on the other PC
~~~

The copy is **private** and not encrypted: history with locations and device names, settings including the ntfy alert topic, the saved database snapshots, saved imagery and the vendor list. Export works while the monitor runs. Restore needs it stopped (`python serve.py stop`, and close any monitor window). Restore refuses if history is already there; add `--set-aside` to keep the old files in a `replaced-<time>` folder. If a restore is cut off, do not start BeaconDesk until `history.db` and `history.db-wal` from that folder are back together.

Run `restore` yourself, in your own PowerShell window, not through an agent in the Claude desktop app: the app keeps a private copy of files newly written under `%LOCALAPPDATA%` by processes it starts, so a restore run from inside it may not reach your real data folder.

Not in the copy:

- Keys. The new PC makes its own `pixel.key`; pair the phone again.
- The phone app and its signing key. `connect.py` installs `Pixel/BeaconDesk-Receiver.apk`, so copy that file from the old PC. To build updates that install over the app, also move `receiver-debug.jks` from `%LOCALAPPDATA%\BeaconDesk` yourself. Without it the app must be uninstalled first, which loses points still queued on the phone.
- GPS points still on the phone. Let it sync before you move.
- `replaced-<time>` folders left by an earlier restore.
- Anything else you put in the repository's `backups/` folder.

The new PC also needs Python 3.10+ with `aiohttp` and `bleak`.

## Local components

- **Windows** uses monitor.py, receiver.py and library.py. `python serve.py` keeps the monitor running; Start.cmd launches it once. History, backups, imagery and pairing material belong in the local Windows profile.
- **Phone link** While `python serve.py` runs, it restores the `adb reverse` forward of port 18770 within about 30 s of an authorized device with the receiver appearing on adb. It never forwards the dashboard port, pairs, installs or launches.
- **Android** source lives in Pixel/. Build.ps1 expects local Android build tools and signing setup. Build locally before using a connection script. Connecting can install and launch the receiver. Every app on the phone can reach a forwarded port, so the phone dashboard is forwarded only with `python Pixel\connect.py --phone-dashboard`.
- **Dashboard** uses index.html, dashboard.js, signals.js and routes.js. Loading external aerial imagery shares visible tile coordinates with the provider.

Keep real device identifiers, records, maps, exports, credentials and compiled packages out of commits.
