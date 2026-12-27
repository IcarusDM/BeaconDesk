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
- Exact JSON keys (no duplicates), types and bounds. `tier` must be 3.
- `t_ms` no older than 60 s, no more than 10 s ahead of the PC clock, and not before the collector started. A device whose clock is further out is counted as `stale` or `future` and dropped.
- Each nonce is remembered while its packet could still be accepted.
- A WebSocket request with an `Origin` header is refused (403), so web pages cannot use the port.

## Limits

1024 bytes a message; 4 connections; 5 s to finish the opening request; a connection is closed 120 s after its last accepted packet; 500 packets a second (burst 1000), and the same for frames on one connection; 1024 `(node_id, addr)` pairs of 64 readings each.

Packets that fail the tag are not rate limited, so junk from a program on this PC costs processor time.

## Readings

Held in memory only and lost on exit. Every 10 seconds, if they changed, counts are printed; no ids, addresses or signal values.

`Collector.recent(max_age_ms=10000)` returns `{(node_id, addr): [Reading, ...]}`, oldest first, for later solving. It is not thread safe: call it from the thread that runs `Server.step`. Nothing calls it yet.

`node_id` and a `bd-` `addr` are claims, not identities: anyone with the key can send any `node_id`, and anyone nearby can advertise any `bd-` id. `dist_ft` and `std_ft` are the sender's uncalibrated estimates from signal strength, kept as received; recompute from `rssi`. They are not positions.
