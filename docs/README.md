# BeaconDesk on Windows

Start with [the vision](VISION.md) and [the build plan](ROADMAP.md). Those files describe the identity model and the decisions for the next review. [Signal flow](SIGNALS.md) covers the code and the rules for adding an input.

## Run

Use Python 3.12 on Windows. Install the two runtime packages with `python -m pip install -r requirements.txt`. Double-click **Start.cmd** for a foreground session. Closing that window ends the foreground scan.

For background operation, start `python serve.py` in this checkout. Use `python serve.py status` to check the keeper and dashboard, and `python serve.py stop` to stop the supervised instance. Use one launch method at a time. Open [the local dashboard](http://127.0.0.1:18869/). The Android report listener uses 18870 and supervision uses 18899. All three bind to loopback.

The development build writes history.db, rotating snapshots and its own pixel.key under %LOCALAPPDATA%\BeaconDesk-dev. It starts a fresh inventory. Use `python portable.py export` for a private local data copy. The pairing key is separate. Restore with the development service stopped. Raw history grows as the collectors run. Before a newer version changes an older database's tables, the monitor saves `history.before-upgrade.db` beside it and does not upgrade if that fails. A retried upgrade keeps that copy and saves the database as it is then to `history.before-upgrade.retry.db`; check file times before recovering from either.

## Read the inventory

- The default minute window controls which receiver rows qualify. Each group shows the strongest matching receiver's latest dBm and the newest matching sighting. The sample total covers the lifetime of matching receivers. Use All history to find inactive devices.
- Choose a row and switch receivers to inspect independent traces. The line follows successive readings, with the newest sample at the right. Pages follow arrival order. Hover over a time for the date. Pause freezes the display while collection continues.
- Rename changes the group label. Link radio moves the selected endpoint and all its readings to the chosen group. Unlink radio gives that endpoint a new group. A label belongs to the group and goes away when its last member leaves.
- A retry badge means that source is backing off. The other collectors keep working. Windows Wi-Fi and gateway readings can be cached. The gateway parser targets the home gateway configured in gateway.py.

## Reuse the installed Pixel app

The installed app has one receiver connection. Starting the PC server leaves its current pairing alone. The Pixel indicator stays on Waiting until a signed or supported legacy report reaches this instance.

**Connect Pixel.cmd** intentionally switches the authorized phone's reverse tunnel and session key to this checkout. Use it when handing the Pixel to this build. It uses the installed app by default. The optional `python Pixel/connect.py --install` requires a locally built, signed APK. Tap Start receiver in the installed app. To switch back, pair with the desired checkout again.

Version 1.8.1 scans nearby Bluetooth LE advertisers whenever the receiver is connected. **Focus on Pixel** adds a fresh reading stream for the selected PC address while the rest of the scan continues. Clearing the focus keeps general scanning active. Version 1.7 supports a single selected address only. The GPS route control remains independent.

To rebuild this version, run `powershell -NoProfile -File Pixel/Build.ps1` from the checkout on the Windows build machine. The script uses the configured Android SDK, builds under Pixel/build and signs with the existing local key. The APK, SDK outputs and signing material are excluded from Git. A replacement install needs the matching signing identity.

For a Pixel already paired to this checkout, `python serve.py run --restore-link` fills in a missing ADB reverse mapping. Reconnect with Connect Pixel.cmd to explicitly replace another build’s mapping. The phone's Wi-Fi scan refresh depends on Android’s cache and permissions.

The app checks scan health after successful reports. When no advertiser arrives for 30 seconds it retries, with increasing gaps up to two minutes in a quiet area. The PC shows a separate BLE address count for each receiver over the last 60 seconds.

## Compare the two receivers

**PC + Pixel** requires matching PC and Pixel sources on one endpoint inside the current filters. Select All receivers and a long enough time window for the Pixel Wi-Fi cache. Choose a shared row to compare latest signal, age, sample totals and advertised security. The source selector switches between separate observations. A linked group with one PC endpoint and a different Pixel endpoint cannot pass the shared-radio filter on that basis alone.

Search accepts names, vendor prefixes, MAC addresses with or without separators, service IDs and security labels such as WPA3. Under Wi-Fi, BSSID is the access point radio address. Under LAN, MAC and IP refer to a client reported by the home gateway. Nearby access point security and client security are separate questions.

Look for advertised authentication, ciphers, management frame protection, channel, width, band and radio standard in the detail panel. Windows and Android can report different fields for the same access point. The app labels missing or incomplete announcements as unknown and shows advertised capabilities, rather than a negotiated client session.

MAC addresses, access point names, vendor clues and local client details are now stored on the PC and visible on the loopback dashboard. Private archive exports include these fields. The optional Wireshark manufacturer registry lookup downloads a prefix list. The actual MAC lookup runs locally.

## Verification

- `python check.py` runs the offline suite against scratch copies. This includes archive recovery, pairing, replay, ID normalization, grouping, delayed samples and history paging.
- `python -m pip install playwright` adds the optional browser driver. With Chrome installed, run `python tests/smoke.py`. It uses a disposable database with synthetic observations, a signed phone upload and replay, and tests the actual dashboard and edits at desktop and phone widths.
- After startup check the source badges, select a real endpoint and check that the sample time advances. A successful signed test covers the protocol. A physical Android scan is a separate hardware check.



## Survey map

Select **Map** on the dashboard or **Show on map** in a radio's details. Pick 24 hours, 7 days or 30 days. Click the receiver count to see the radios heard during a coarse survey. Click a radio to inspect its observations and **Open readings** to return to the original signal history.

On the paired Pixel start the receiver and tap **Record my GPS route**. Wait for a clear fix. Walk a safe loop around a stationary transmitter from several directions, pausing at five or more separated points. Tap **Finish GPS route** to stop. Repeat the survey later to establish its usual area. The phone can queue GPS points while offline. Matching radio measurements must also reach the PC.

The blue circle shows the Pixel's accuracy. A diamond and ring indicate an estimated stationary transmitter and model uncertainty. **Shared movement** compares observations along a route. Select a suggested group or recurring place to filter its members. **Needs review** shows the reasons for a score. Suggestions never update the saved device groups.

The server PC places itself on the map from Windows Location. To pin it, hold the paired Pixel beside the PC and tap **Set server location here** (app 1.10), or click **Set server location** on the dashboard and then the spot on the map. The phone app (1.9) shows GPS quality and the next spot to walk to.

Drag to pan. Use the wheel, arrows, fit and zoom controls. In **Layers**, enable individual overlays or use offline tiles only. The map loads visible imagery from [USGS The National Map](https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer) when online, and close views from [Esri World Imagery](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9). The tile numbers reveal the approximate area being viewed. Device IDs and measurements stay on this PC. See [Map evidence](MAP.md) for accuracy rules, confidence and scoring.

## Website

The public website shows the pages listed in [site/icarus.yml](site/icarus.yml); see [the website feed](site/README.md).

## Working with agents

Open a chat at the repository root and say "get to work on BeaconDesk"; [CHAIR.md](../CHAIR.md) starts the [Director](../DIRECTOR.md). Rules are in [CLAUDE.md](../CLAUDE.md), current goals in [NEXT](NEXT.md), releases in [RELEASE](RELEASE.md). `check.py` needs Node 22.13 or later.
