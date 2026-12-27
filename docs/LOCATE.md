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

**Solver, `solve(ranges)`.** A `Range` is `(anchor, dist, std, t)`. The solver minimises the sum of `((predicted - dist) / std)^2` (weight 1/std^2) by Levenberg-Marquardt from a few starting points. Non-finite, negative or absurd input raises `ValueError`.

**Outliers.** With more than four ranges, a fit is suspect when a range is more than 3 std off or the total misfit is too high. It then leaves out one range, and if that is not enough two (one only above ten ranges). Every choice that fits is kept: the best one is reported, widened to cover the others. With four ranges nothing can be rejected, and a bad range that happens to agree with the rest cannot be detected by any count.

It answers `ambiguous`, with no position, when:

- there are fewer than four distinct anchors, or they lie on one line;
- the anchors are in one plane and there is no side constraint (`z_min=None`);
- two well separated positions fit, for example either side of a shelf-mounted plane of anchors;
- the ranges disagree and no explanation is clearly right;
- any axis would be less certain than 25 ft, or than half the mean distance to the anchors if that is less;
- the ranges only fit behind the wall.

Four TV corners all lie at z = 0, so every point has a mirror behind the wall. `z >= 0` drops it (listed in `Fix.dropped`). Near that plane, distance from the wall is poorly measured, and its uncertainty is widened accordingly.

**Tracker, `Tracker().update(range)`.** A Kalman filter with constant velocity in 3D. It starts from a `solve()` of recent ranges, one per anchor: those from the last 0.4 s, or as far back as 3 s when scans are slow, with the stated uncertainty widened for how far the target may have moved meanwhile. If four anchors are not heard within 3 s, or the answer would be too vague, it says so in `reason`. It then updates on each range as it arrives, one anchor at a time, with no matrix inverse. Doubt about speed is capped at 20 ft/s per axis. Four ranges that disagree are not widened; the tracker waits for a fifth anchor, so with only four anchors a fast target on slow scans can take several seconds to start, or longer.

The stated std is never smaller than one reading from each recently heard anchor would give. If the anchors themselves are too weak for that (the half-distance limit above), the status is `uncertain` and there is no position. A running track that grows doubtful for other reasons, such as slow scans, keeps reporting with its large std until 25 ft, so check `std` before using a position.

A reading more than 4 sigma from the prediction is refused. From the second refusal among the last 18 readings the stated uncertainty grows; at the sixth the track is dropped. A track is also dropped after a silence over 1.5 s or when an axis is less certain than 25 ft. Each drop is counted as a loss and the tracker starts again.

Every result carries its uncertainty (`std`, and for the tracker `velocity_std`). A distance from signal strength is a noisy estimate, never a measurement of exact position.

## The simulation

All data is made up. The target runs a loop of 10 ft radius at a steady ground speed, with a gentle rise and fall. Anchors report in turn. Two anchor layouts: `room` (six anchors spread around a 28 x 9 x 27 ft room) and `tv` (four TV corners, about 4.7 x 2.7 ft on a 65 inch set). Two noise models: `rssi` (25% of distance plus 1 ft, a fixed 8% bias per anchor, 3% long outliers) and `low` (0.3 ft, 1% outliers). The first 2 s of each row are not scored.

| Column | Meaning |
| --- | --- |
| `g` | Turning acceleration of the loop at that speed |
| `median_ft`, `p95_ft` | 3D distance between estimate and truth |
| `lag_ms` | Time shift that best lines the estimates up with the true path. `-` when standing still, when the median error is over 3 ft, or when the best shift is at the edge of the search |
| `losses` | Tracks dropped |
| `tracked%` | Share of readings for which a position existed. It says nothing about how good it was |
| `within3ft%` | Share of readings with a position within 3 ft of the truth: the usable share |
| `in2sig%` | Share of positions where every axis is within twice its own stated std. About 87% or more is expected of an honest filter; lower means overconfident |
| `update_us`, `worst_us` | Median and slowest time for one reading on this PC; the slowest includes a fresh solve with outlier search |

**A fast target stays tracked only with low noise.** With `rssi` noise at 30 ft/s the median error is about 9 ft on a loop of 10 ft radius, about as useless as always answering the loop's centre. A position existing is not the same as the target being followed.

To tune, change `--accel`: higher follows fast turns with less lag but is noisier when still; lower smooths more but falls behind and overstates its certainty.

## Limits

- Synthetic only. No radio, phone or TV hardware has been tested.
- Real signal-strength error is correlated over time, depends on antenna direction and bodies in the way, and can be much worse than the `rssi` model. Real scan rates are lower and uneven.
- With only the four TV corners and signal-strength noise, the baseline is too small for useful position: positions are mostly withheld, and one that is given can be many feet out. Spread anchors around the room, in more than one plane.
- Anchor positions are assumed exact, and all reading times on one clock.
- The filter assumes near-constant velocity. Jumps and dead stops are tested with low noise, not in the simulation table.
- Slow scans give positions on and off, with large uncertainty.
