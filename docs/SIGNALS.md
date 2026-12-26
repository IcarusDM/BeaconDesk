# How readings reach the dashboard

## Collection

monitor.py owns the two loopback listeners and their cleanup. collectors.py handles receiver-specific validation. Each accepted radio measurement reaches Inventory.record in inventory.py. Library in library.py provides the original journal, session ID, sample uniqueness, GPS batches and backup worker. Receiver in receiver.py checks the Android proof and selected Bluetooth session before accepting a targeted reading.

| Input | Endpoint | What counts as one sample |
| --- | --- | --- |
| PC BLE | BLE address | A valid advertisement callback, including repeats. Keep local name, company and service hints. |
| Pixel BLE | PC selection | Session and address must match. A selection plus phone tick identifies a sample on current builds. |
| Windows Wi-Fi | Wi-Fi BSSID | BSS timestamp per access point. The same cached result can appear on many polls. |
| Pixel Wi-Fi | Wi-Fi BSSID | Boot and elapsed time per access point. Older reports approximate acquisition to a second. |
| Gateway | LAN address | An online wired entry or active association per poll. Wired clients can have no dBm. |
| Pixel cellular | Mode, band and channel | Whole-second report time, level and serving flag. Multiple towers can share one channel. |

The per-installation salt and protocol scope the radio identifier. Raw radio addresses stay out of the inventory API. Bluetooth selection uses a runtime address lookup. Names, timestamps, GPS fixes and grouping decisions are private local data. Signal strength, vendor fields, service codes and names are observations or classification clues. None constitutes ownership evidence.

## Storage and grouping

A transaction inserts a measurement, updates the endpoint and increments the receiver summary. A stable duplicate ID skips all three changes. A delayed valid sample contributes to history and first seen. Only a newer sample replaces a receiver's latest signal. The dashboard polls summaries every three seconds and requests up to 60 raw readings per endpoint and receiver separately. Time filters apply to last seen. They leave stored counts intact.

A new endpoint starts in its own group. Membership is a separate column. Link and split change one endpoint, including every source that heard it. Names belong to groups. Cellular keys are ineligible for device edits. Address reuse and rotation remain sources of uncertainty.

## Adding a collector

Define the address namespace, receiver label, time unit, signal bounds and replay key. Pass physical addresses through Inventory.observe. Document which fields survive normalization. Add a fixture for delayed input, cached duplicates, receiver disagreement and ambiguous identities. Update filters, source status, tests and these docs in the same change.

## Current boundaries

The PC logs decoded BLE observations, Wi-Fi access point reports and gateway snapshots. The Pixel reports Wi-Fi, cellular and one targeted BLE stream. GPS points live in the trip journal. PC Wi-Fi records the presence of a Remote ID frame. Decoding aircraft locations, alert delivery, route playback and measurement controls are outside this dashboard release. Raw packet payloads and rotating-address fingerprinting are outside the current observation model.
