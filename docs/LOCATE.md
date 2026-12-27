# 3D locator

`locate.py` turns distance estimates from fixed anchors into a 3D position and follows a moving target. It needs Python 3.12 and nothing else. It reads and writes no files and uses no network or threads.

```powershell
python locate.py --simulate
python locate.py --simulate --seed 7 --speeds 0,15,30 --accel 60
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--seed` | 1 | Same seed, same results (timing columns aside) |
| `--seconds` | 30 | Simulated time per row |
| `--rate` | 10 | Readings per anchor per second |
| `--speeds` | 0,4,10,20,30 | Target ground speed, ft/s |
| `--diagonal` | 65 | TV diagonal, inches |
| `--accel` | 40 | Acceleration the tracker expects, ft/s^2 |

## Frame and units

Feet and seconds. Origin at the TV screen centre, x right, y up, z out into the room, z >= 0. For diagonal D inches, width is `D*16/sqrt(337)/12` ft and height `D*9/sqrt(337)/12` ft.

## Model

**Solver, `solve(ranges)`.** A `Range` is `(anchor, dist, std, t)`. The solver minimises the sum of `((predicted - dist) / std)^2` (weight 1/std^2) by Levenberg-Marquardt from a few starting points. With more than four ranges it leaves out one that is more than 3 std off, if that improves the fit enough. Non-finite, negative or absurd input raises `ValueError`.

It answers `ambiguous`, with no position, when:

- there are fewer than four distinct anchors, or they lie on one line;
- the anchors are in one plane and there is no side constraint (`z_min=None`);
- two well separated positions fit, for example either side of a shelf-mounted plane of anchors;
- any axis would be less certain than 25 ft;
- the ranges only fit behind the wall.

Four TV corners all lie at z = 0, so every point has a mirror behind the wall. `z >= 0` drops it (listed in `Fix.dropped`). Near that plane, distance from the wall is poorly measured, and its uncertainty is widened accordingly.

**Tracker, `Tracker().update(range)`.** A Kalman filter with constant velocity in 3D. It starts from a `solve()` of the latest range from each anchor within 0.4 s, then updates on each range as it arrives, one anchor at a time, with no matrix inverse. A reading more than 4 sigma from the prediction is refused. The track is dropped and counted as a loss after 8 refusals in a row, a silence over 1.5 s, or an axis less certain than 25 ft; it then starts again.

Every result carries its uncertainty (`std`, and for the tracker `velocity_std`). A distance from signal strength is a noisy estimate, never a measurement of exact position.

## The simulation

All data is made up. The target runs a loop of 10 ft radius at a steady ground speed, with a gentle rise and fall. Anchors report in turn. Two anchor layouts: `room` (six anchors spread around a 28 x 9 x 27 ft room) and `tv` (four TV corners, about 4.7 x 2.7 ft on a 65 inch set). Two noise models: `rssi` (25% of distance plus 1 ft, a fixed 8% bias per anchor, 3% long outliers) and `low` (0.3 ft, 1% outliers). The first 2 s of each row are not scored.

| Column | Meaning |
| --- | --- |
| `g` | Turning acceleration of the loop at that speed |
| `median_ft`, `p95_ft` | 3D distance between estimate and truth |
| `lag_ms` | Time shift that best lines the estimates up with the true path; rough when errors are large |
| `losses` | Tracks dropped |
| `tracked%` | Share of readings that had a position |
| `in2sig%` | Share of positions within twice the combined reported std. Low means the tracker was overconfident |
| `update_us`, `worst_us` | Median and slowest time for one reading on this PC; the slowest includes a fresh solve |

To tune, change `--accel`: higher follows fast turns with less lag but is noisier when still; lower smooths more but falls behind and overstates its certainty.

## Limits

- Synthetic only. No radio, phone or TV hardware has been tested.
- Real signal-strength error is correlated over time, depends on antenna direction and bodies in the way, and can be much worse than the `rssi` model. Real scan rates are lower and uneven.
- With only the four TV corners and signal-strength noise, the baseline is too small for useful position: expect errors of many feet and lost tracks. Spread anchors around the room, in more than one plane.
- Anchor positions are assumed exact, and all reading times on one clock.
- The filter assumes near-constant velocity. Abrupt stops and reversals are not in the simulation.
