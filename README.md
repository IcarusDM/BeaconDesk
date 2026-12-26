# BeaconDesk

A Windows dashboard for revisiting device readings and trips. Pixel GPS records opt-in routes with a local queue. The device library keeps Bluetooth, Wi-Fi and network observations by source and session. Calibrated Bluetooth playback shows both possible sides of the receiver baseline.

## Start a Director chat

Open this repository at the root. Ask the chat to read [CLAUDE.md](CLAUDE.md), [DIRECTOR.md](DIRECTOR.md) and the [handoff](docs/HANDOFF.md). [Next round](docs/NEXT.md) lists project priorities and file owners.

## Development

Run the offline check from the repository root with Python 3.10+ and Node installed.

~~~sh
python -I -S -B check.py
~~~

The check uses a temporary workspace and synthetic data. Windows runtime, browser interaction and Android builds require separate evidence.

## Local components

- **Windows** uses monitor.py, receiver.py and library.py. Start.cmd launches the monitor. History, backups, imagery and pairing material belong in the local Windows profile.
- **Phone link** While `python serve.py` runs, it restores the `adb reverse` forward of port 18770 within about 30 s of an authorized device with the receiver appearing on adb. It never forwards the dashboard port, pairs, installs or launches.
- **Android** source lives in Pixel/. Build.ps1 expects local Android build tools and signing setup. Build locally before using a connection script. Connecting can install and launch the receiver. Every app on the phone can reach a forwarded port, so the phone dashboard is forwarded only with `python Pixel\connect.py --phone-dashboard`.
- **Dashboard** uses index.html, dashboard.js, signals.js and routes.js. Loading external aerial imagery shares visible tile coordinates with the provider.

Keep real device identifiers, records, maps, exports, credentials and compiled packages out of commits.
