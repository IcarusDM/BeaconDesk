# TV four-corner calibration

`calibrate.py` is a pure module: screen size, a stillness gate and anchor positions from readings taken with the phone at the four screen corners. It uses `locate.solve` (see [LOCATE.md](LOCATE.md)). Nothing calls it yet.

## Frame

Feet. Bottom-left corner of the screen is (0, 0, 0), x right, y up, z out into the room. Corners are 0 bottom-left, 1 bottom-right, 2 top-right, 3 top-left. The phone is held 1.5 in forward of the bezel, so each corner reading is taken at z = 0.125 ft. This differs from `locate.py`'s own helpers, whose origin is the screen centre.

`screen_size(diagonal_in, aspect="16:9")` also takes `"21:9"`, or use `screen_size(width_ft=..., height_ft=...)`.

## Capturing a corner

`StillGate` takes `sample(t, accel, rate)`: seconds, linear acceleration magnitude (m/s^2) and angular rate magnitude (rad/s). Call `packet()` for radio packets.

1. 0.8 s with acceleration under 0.25 and rate under 0.12 starts the capture.
2. It lasts 6 s. It aborts above 0.45 m/s^2 or 0.25 rad/s, above 0.05 m estimated displacement, or after a gap over 0.25 s in the samples.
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
- Every tier heard at a corner goes into the solve, weighted 1/std^2. `Anchor.tier` is the best one.
- `ok` has a position and per-axis 1-sigma `std`. `ambiguous` and `moving` have neither. No position is behind the wall.

## Limits

- Tested with made-up data only. No phone, TV or radio was used, and the thresholds are untuned.
- The four corners are a few feet apart and in one plane. From signal strength alone the position is usually withheld, and a reported one can be many feet out: all four readings can share an error (antenna, body, wrong TxPower) that the stated std does not include.
- Distance from the wall is weakly measured near the screen plane.
- A device that moves between corners, but not while one corner is read, is not detected as moving.
- The displacement estimate only has the size of the acceleration. It catches jolts and shoves; drift gentler than 0.25 m/s^2 is invisible.
