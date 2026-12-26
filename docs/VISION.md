# BeaconDesk

Open the dashboard and answer three questions. What is transmitting now? Have we seen it before? What evidence connects those readings?

One observation describes one receiver hearing one signal at one time. An endpoint represents an advertised radio address within a protocol. A device is a working group of endpoints. A cellular channel is shared spectrum and stays outside the device count.

## How trust works

- Match normalized BLE addresses across PC and Pixel readings. Match Wi-Fi BSSIDs across scanners. Keep gateway client identities separate from access points.
- Never infer one physical object from a shared SSID, vendor, signal strength or timing. Rotating addresses can produce extra rows. Reused addresses can describe different objects over time.
- Explain every classification. A name or service offers a clue. A person can name a group, link another endpoint and undo that link without rewriting the original observations.
- Show receiver, sample time, dBm and history together. Signal strength depends on the receiver and surroundings. Keep different receivers' traces separate.
- Keep data on this PC. Filtering changes the view. Replayed measurements with stable sample IDs count once.

## Development rule

Update the relevant files under docs in the same commit as each feature. Record the input contract, identity consequences, display behavior, verification and remaining gaps. Keep product Markdown under docs; `CLAUDE.md`, `AGENTS.md` and the role files stay at the root.


## Spatial evidence

The map distinguishes where a receiver heard a radio, where a stationary signal may originate and which radios were repeatedly heard together. Give each result its own shape and uncertainty. When a radio moves, rotates addresses or lacks coverage, preserve the underlying readings. Require repeated surveys for a usual area. A movement group is a suggestion to review and a flag describes observations without assigning motives.
