# PC collector

`collector.py` receives the sealed packets of [BEACON.md](BEACON.md) on this PC.

**State: source only.** Its packet, WebSocket and loop handling are tested with fake streams. It has never been run, and no socket has been opened.

## Use (needs the owner's yes)

    python collector.py KEY_FILE

`KEY_FILE` holds the key typed into the app: an even number of at least 32 hex characters, whitespace ignored. Keep it outside the repository. The key is never printed.

| Input | Where |
| --- | --- |
| UDP datagram, one packet each | 127.0.0.1:18871 |
| WebSocket binary message, one packet each | 127.0.0.1:18872, any path |

It listens on 127.0.0.1 only and has no option to change that. A LAN listener is not approved. So the app's UDP over Wi-Fi does not reach it. A phone needs a forwarded TCP port and a WebSocket sender, and **the Beacon app has no WebSocket sender yet**.

## Checks

- Tag compared in constant time before decrypting.
- Exact JSON keys (no duplicates), types and bounds. `tier` must be 3. The three calibration keys below come together or not at all.
- `t_ms` no older than 60 s, no more than 10 s ahead of the PC clock, and at least 10 s after the collector started, so a packet accepted before a restart cannot be sent again. **Readings from roughly the first 10 s after a start are dropped** and counted as `stale`. A device whose clock is further out is counted as `stale` or `future` and dropped.
- Each nonce is remembered while its packet could still be accepted.
- A WebSocket request with an `Origin` header is refused (403), so web pages cannot use the port.

## Limits

1024 bytes a message; 4 connections; a new connection has 10 s to get a packet accepted, then is closed 120 s after its last accepted one; when all 4 slots are taken, the oldest connection with nothing accepted makes way for a new one (if all 4 have had a packet accepted, the new one is refused); 500 packets a second (burst 1000), and the same for frames on one connection; 1024 `(node_id, addr)` pairs of 64 readings each.

A program on this PC that keeps opening connections can still push out a new one before its first packet arrives.

Packets that fail the tag are not rate limited, so junk from a program on this PC costs processor time.

## Calibration

A packet may add three keys, all or none, for a reading taken with the sender at a TV corner:

| Key | Meaning |
| --- | --- |
| `corner` | 1 bottom-left, 2 bottom-right, 3 top-right, 4 top-left |
| `w_ft`, `h_ft` | screen width and height in feet, 0.1 to 100 |

These pass the same checks and are counted as `accepted`, but are kept apart from live readings: at most 4 nodes (the least recently heard is dropped), 128 addresses a corner and 64 readings each, in memory only.

A corner heard again after more than 5 s of silence is a new scan and replaces the old one, so a sender must send a corner in one go. A different screen size clears that node's corners. Nothing else expires them: after moving the sender or the screen, scan all four again.

`Collector.anchors(node_id)` returns `{(radio, addr): calibrate.Anchor}`, or `{}` until all four corners are held. It hands every reading to `calibrate.solve_anchors` as its RSSI tier (4; the wire calls the same thing 3), using `rssi` only. Nothing calls it yet.

No TxPower is sent, so `calibrate.py`'s -59 dBm at 1 m and wide uncalibrated uncertainty apply, to Wi-Fi too. From signal strength alone it withholds the position in nearly all cases (see [CALIBRATE.md](CALIBRATE.md)).

## Readings

Held in memory only and lost on exit. Every 10 seconds, if they changed, counts are printed; no ids, addresses or signal values.

`Collector.recent(max_age_ms=10000)` returns `{(node_id, addr): [Reading, ...]}`, oldest first, for later solving. It is not thread safe: call it from the thread that runs `Server.step`. Nothing calls it yet.

`node_id` and a `bd-` `addr` are claims, not identities: anyone with the key can send any `node_id`, and anyone nearby can advertise any `bd-` id. `dist_ft` and `std_ft` are the sender's uncalibrated estimates from signal strength, kept as received; recompute from `rssi`. They are not positions.
