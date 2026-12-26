# BeaconDesk on Windows

Start with [the vision](VISION.md) and [the build plan](ROADMAP.md). Those files describe the identity model and the decisions for the next review. [Signal flow](SIGNALS.md) covers the code and the rules for adding an input.

## Run

Use Python 3.12 on Windows. Install the two runtime packages with `python -m pip install -r requirements.txt`. Double-click **Start.cmd** for a foreground session. Closing that window ends the foreground scan.

For background operation, start `python serve.py` in this checkout. Use `python serve.py status` to check the keeper and dashboard, and `python serve.py stop` to stop the supervised instance. Use one launch method at a time. Open [the local dashboard](http://127.0.0.1:18869/). The Android report listener uses 18870 and supervision uses 18899. All three bind to loopback.

The development build writes history.db, rotating snapshots and its own pixel.key under %LOCALAPPDATA%\BeaconDesk-dev. It starts a fresh inventory. Use `python portable.py export` for a private local data copy. The pairing key is separate. Restore with the development service stopped. Raw history grows as the collectors run.

## Read the inventory

- The default minute window controls which receiver rows qualify. Each group shows the strongest matching receiver's latest dBm and the newest matching sighting. The sample total covers the lifetime of matching receivers. Use All history to find inactive devices.
- Choose a row and switch receivers to inspect independent traces. The line follows successive readings, with the newest sample at the right. Pages follow arrival order. Hover over a time for the date. Pause freezes the display while collection continues.
- Rename changes the group label. Link radio moves the selected endpoint and all its readings to the chosen group. Unlink radio gives that endpoint a new group. A label belongs to the group and goes away when its last member leaves.
- A retry badge means that source is backing off. The other collectors keep working. Windows Wi-Fi and gateway readings can be cached. The gateway parser targets the home gateway configured in gateway.py.

## Reuse the installed Pixel app

The installed app has one receiver connection. Starting the PC server leaves its current pairing alone. The Pixel indicator stays on Waiting until a signed or supported legacy report reaches this instance.

**Connect Pixel.cmd** intentionally switches the authorized phone's reverse tunnel and session key to this checkout. Use it when handing the Pixel to this build. It uses the installed app by default. The optional `python Pixel/connect.py --install` requires a locally built, signed APK. Tap Start receiver in the installed app. To switch back, pair with the desired checkout again.

Select a live PC Bluetooth endpoint and use **Listen on Pixel**. The Android app listens for that address only. A device using a new address needs a fresh selection. Pixel Wi-Fi and cellular reports are independent. Location batches are acknowledged by the existing journal.

## Verification

- `python check.py` runs the offline suite against scratch copies. This includes archive recovery, pairing, replay, ID normalization, grouping, delayed samples and history paging.
- `python -m pip install playwright` adds the optional browser driver. With Chrome installed and this build stopped, run `python tests/smoke.py`. It uses a disposable database with synthetic observations, a signed phone upload and replay, and tests the actual dashboard and edits at desktop and phone widths.
- After startup check the source badges, select a real endpoint and check that the sample time advances. A successful signed test covers the protocol. A physical Android scan is a separate hardware check.

The rebuilt dashboard replaces the previous navigation and map panels. The first build focuses on identity and sample history. Earlier UI source and its test fixtures remain in the parent revision. See the roadmap for outstanding work.
