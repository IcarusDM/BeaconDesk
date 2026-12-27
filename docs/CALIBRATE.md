# TV four-corner calibration

`calibrate.py` is a pure module: screen size, a stillness gate and anchor positions from readings taken with the phone at the four screen corners. It uses `locate.solve` (see [LOCATE.md](LOCATE.md)). `collector.py`'s `anchors()` calls it; nothing shows the result yet.

## Frame

Feet. Bottom-left corner of the screen is (0, 0, 0), x right, y up, z out into the room. Corners are 0 bottom-left, 1 bottom-right, 2 top-right, 3 top-left. The phone is held 1.5 in forward of the bezel, so each corner reading is taken at z = 0.125 ft. This differs from `locate.py`'s own helpers, whose origin is the screen centre.

`screen_size(diagonal_in, aspect="16:9")` also takes `"21:9"`, or use `screen_size(width_ft=..., height_ft=...)`.

## Capturing a corner

`StillGate` takes `sample(t, accel, rate)`: seconds, linear acceleration magnitude (m/s^2) and angular rate magnitude (rad/s). Call `packet()` for radio packets.

1. 0.8 s with acceleration under 0.25 and rate under 0.12 starts the capture.
2. It lasts 6 s. It aborts above 0.45 m/s^2 or 0.25 rad/s, after a gap over 0.25 s in the samples, or when the bursts so far could carry the phone over 0.05 m. A burst is any sample at 0.25 m/s^2 or more; its speed (acceleration times time) is assumed to last all 6 s, because the samples have no direction and a steady glide reads the same as rest. At 20 Hz one such sample is enough to abort. Such bursts add up over the capture, so noise spikes can abort it too.
3. At the end it passes with at least 10 packets (the default), otherwise it fails.

Use one gate per attempt.

## Anchor positions

`solve_anchors(readings, width_ft, height_ft, tx_power=None, n=2.0)` returns `{address: Anchor}`. A `Reading` is `(address, corner, tier, rssi, dist_ft, std_ft)`.

| Tier | Source | Distance | Std when none is stated |
| --- | --- | --- | --- |
| 1 | UWB | measured | 0.5 ft |
| 2 | Channel sounding | measured | 1.5 ft |
| 3 | Wi-Fi RTT | measured | 4 ft |
| 4 | RSSI | log-distance model | 1 ft plus the effect of 6 dB (10 dB uncalibrated) |

- Calibration: `tx_power_from_truth(rssi, distance_ft)` gives `rssi + 10*n*log10(distance_ft/3.28084)`. Pass the result as `tx_power={address: value}`. Without it, -59 dBm at 1 m is assumed.
- An address is `moving` and dropped when repeats at one corner vary too much: over 8 dB standard deviation, or over the larger of 1.5 ft and 3 stated std.
- Only the best (lowest-numbered) tier with a usable value for an address is solved, weighted 1/std^2. A lower tier never fills a missing corner or outvotes it. `Anchor.tier` is the tier used.
- `ok` has a position and per-axis 1-sigma `std`. `ambiguous` and `moving` have neither. No position is behind the wall.

## What a position needs

`locate`'s std is a straight-line estimate and is far too small for four nearly coplanar corners. So each std is also at least a third of the largest offset, along that axis, of any position whose misfit is within 9 (chi-square) of the best fit. The position is withheld if a std then exceeds 25 ft or half the mean distance to the corners.

Made-up Monte Carlo: 65 in screen, targets up to 4 ft left or right, 2 ft below to 3 ft above, and 0.5 to 10 ft out; Gaussian noise equal to the stated std; 2000 targets per tier.

| Tier | Noise | `ok` before | beyond 3 std before | `ok` now | beyond 3 std now |
| --- | --- | --- | --- | --- | --- |
| UWB | 0.5 ft | 1888 | 2.4% | 1888 | 0% |
| Sounding | 1.5 ft | 465 | 26.7% | 136 | 0% |
| Wi-Fi RTT | 4 ft | 0 | - | 0 | - |
| RSSI, calibrated | 6 dB | 0 | - | 0 | - |

"Beyond 3 std" is a share of the `ok` answers, on any axis. Channel sounding usually gives no position, and Wi-Fi RTT and signal strength gave none at all in this test. That is the honest result for this geometry. The figures hold only for this noise model; biased or larger real errors can still give a wrong position.

## Limits

- Tested with made-up data only. No phone, TV or radio was used, and the thresholds are untuned.
- The four corners are a few feet apart and in one plane. From signal strength alone the position is withheld in nearly all cases, and a reported one could be many feet out: all four readings can share an error (antenna, body, wrong TxPower) that the stated std does not include.
- Distance from the wall is weakly measured near the screen plane.
- A device that moves between corners, but not while one corner is read, is not detected as moving.
- **The gate cannot guarantee the phone stayed within 0.05 m.** Movement gentler than 0.25 m/s^2 is invisible: 0.2 m/s^2 for under a second already exceeds 0.05 m. A glide that began before the capture, and does not brake during it, also passes.
