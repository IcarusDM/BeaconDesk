# How readings reach the dashboard

## Collection

monitor.py owns the two loopback listeners and their cleanup. collectors.py handles receiver-specific validation. Each accepted radio measurement reaches Inventory.record in inventory.py. Library in library.py provides the original journal, session ID, sample uniqueness, GPS batches and backup worker. Receiver in receiver.py checks the Android proof and selected Bluetooth session before accepting a targeted reading.

| Input | Endpoint | What counts as one sample |
| --- | --- | --- |
| PC BLE | BLE address | A valid advertisement callback, including repeats. Keep local name, company and service hints. |
| Pixel BLE | BLE address | Version 1.8 and later share the most recent scan result per advertiser per upload. Replay key is receiver tick per address. A focused address uses the session-specific path below. |
| Focused Pixel BLE | PC endpoint | Session and address must match. A selection and elapsed phone tick identify each sample. The focused address skips the general batch. |
| Windows Wi-Fi | Wi-Fi BSSID | BSS timestamp per access point. The same cached result can appear on many polls. |
| Pixel Wi-Fi | Wi-Fi BSSID | Boot and elapsed time per access point. Older reports approximate acquisition to a second. |
| Gateway | LAN address | An online wired entry or active association per poll. Wired clients can have no dBm. |
| Pixel cellular | Mode, band and channel | Whole-second report time, level and serving flag. Multiple towers can share one channel. |

The per-installation salt and protocol scope the radio identifier. The latest MAC, BSSID and receiver-specific details live in radio_details. The loopback inventory returns these fields. Earlier samples can lack details until a fresh reading arrives. Raw identifiers are excluded from group keys. Names, timestamps, GPS fixes and grouping decisions are private local data. Signal strength, vendor fields, service codes and names are observations or classification clues. None constitutes ownership evidence.

## Storage and grouping

A transaction inserts a measurement, updates the endpoint and increments the receiver summary. A stable duplicate ID skips all three changes. A delayed valid sample contributes to history and first seen. Only a newer sample replaces a receiver's latest signal. The dashboard polls summaries every three seconds and requests up to 60 raw readings per endpoint and receiver separately. Time filters apply to last seen. They leave stored counts intact.

A new endpoint starts in its own group. Membership is a separate column. Link and split change one endpoint, including every source that heard it. Names belong to groups. Cellular keys are ineligible for device edits. Address reuse and rotation remain sources of uncertainty.

## Radio evidence

Inventory.observe validates and normalizes the MAC. The Android placeholder address, broadcast address and all-zero address are rejected. An SSID or company is descriptive only. The first and last sighting, signal trace and counts are independent of names. Receiver summaries retain the newest details by observation time. The registry lookup is a prefix allocation hint and cannot resolve randomized addresses.

Windows reads BSS announcements and bounded information elements. wifi_info.py decodes RSN and WPA security suites, checks the lengths of each list and treats incomplete data conservatively. Android adds SSID, capability string, width and standard after its seven original AP fields. The receiver accepts the previous four- and seven-element formats too. The UI presents each source’s own evidence and labels the receiver when showing a peer’s security fallback. Raw credentials are outside the reporting contract.

The PC actively scans without a service filter. The Pixel requests low-latency callbacks with a wildcard filter, including extended PHYs when supported. Reports contain company IDs, advertised service identifiers, name, transmit power and connectability when available. The phone keeps up to 1,024 pending addresses, sends up to 96 recent advertisers per signed exchange and discards results older than 30 seconds. Windows logs valid callbacks, including repeats. Compare unique addresses heard in the same interval. Sample totals depend on the collection strategy. Silent devices, classic-only Bluetooth, rotating addresses and OS filtering limit coverage.

During a verified session the phone monitors time since the last BLE callback independently of upload health. A long gap triggers a scanner restart with a 30, 60, then 120 second delay in quiet conditions. A failed scan can fall back to legacy advertising on adapters that reject extended mode. The dashboard reports unique addresses heard in the last minute for each receiver even when the display period changes.

## Adding a collector

Define the address namespace, receiver label, time unit, signal bounds and replay key. Pass physical addresses through Inventory.observe. Document which fields survive normalization. Add a fixture for delayed input, cached duplicates, receiver disagreement and ambiguous identities. Update filters, source status, tests and these docs in the same change.

## Current boundaries

The PC logs decoded BLE observations, Wi-Fi access point reports and gateway snapshots. The Pixel reports Wi-Fi, cellular and nearby BLE, including an optional focused stream. GPS points live in the trip journal. PC Wi-Fi records the presence of a Remote ID frame. Decoding aircraft locations, alert delivery, route playback and measurement controls are outside this dashboard release. Raw packet payloads and rotating-address fingerprinting are outside the current observation model.
