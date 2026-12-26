# Radio map evidence

## Match observations to receiver locations

The paired Pixel records GPS only during an explicit phone survey. The location, error, speed and timestamp describe the phone. GPS fixes and received signals use different time units. atlas.py converts them and finds the closest fix within two seconds of each actual Pixel observation. It adds a movement allowance for any time difference using at least one meter per second. Cached Wi-Fi scans use acquisition time. Untimed legacy samples cannot enter a fit. PC observations have no calibrated anchor. The gateway cannot establish radio coordinates and cellular channels can be shared by multiple towers.

| Available evidence | Result |
| --- | --- |
| No matched fix, or error above 250 meters | Keep the radio in the list with an explanation of the missing coverage. |
| Error above 35 meters and at most 250 meters | Show the Pixel reception area and timed reading count. Exclude those points from the position and movement solvers. |
| Matched readings at up to 35 meters of adjusted uncertainty | Show receiver sightings and a signal trace. A stationary radio estimate still requires enough distinct viewing positions. |
| Accepted stationary fit | Draw a diamond, uncertainty ring and optional survey footprint. Inspect the radius, quality and number of separated positions. |
| Consistent estimates from two or more surveys | Draw a usual area combining the retained fits and their uncertainty. One walk cannot define a usual area. |

The dashboard reads a local SQLite snapshot off the receiver event loop. The time picker supports one, seven and thirty days. Processing keeps up to 60,000 recent GPS points and 160,000 observations. The view announces when the selection was clipped. A stopped survey stays visible until it ages out of the chosen time range.

## Stationary position

atlas.py uses local coverage density and median RSSI in small spatial patches to suppress uneven sampling. positioning.py converts receiver coordinates into local meters. It checks separated viewing positions and survey area. At least five non-collinear sites are required. A robust log-distance model searches over location, power level and signal-loss slope. It drops samples with large residuals before a second fit. A flat signal, narrow path, implausible spread or inadequate angular coverage leaves the estimate unresolved.

The uncertainty radius depends on receiver error, spatial sampling, survey size and other candidate locations that fit nearly as well. Estimates with radii above 140 meters are excluded. Quality is a heuristic. Walls, reflections, antenna orientation and varying transmit power can all bias a fit.

atlas.py keeps solved fits in memory and reuses one only when the receiver positions, errors, levels and fixed PC reading given to the solver are exactly the same, so the map comes out as it would without the cache. New data re-solves only the fits whose inputs changed, and a restart clears the cache. It holds 32,768 fits, enough for at least 1,100 radios in one load; beyond that limit a reload can cost as much as it did without it.

Separate visits yield independent estimates. The ordinary area combines the retained uncertainty circles into an outer polygon. Distant estimates are excluded with a median-distance test. If independent estimates from a new and an earlier survey differ by more than 90 meters and twice their combined radii, review shows the prior area and displacement. Movement, changes in the surroundings and reused addresses can all explain a shift.

## Fixed PC receiver

The server locates itself with Windows Location at start and every 30 minutes, and shows that point with its error ring. A Windows fix worse than 35 m is shown only: it joins no fit and is not sent to the phone. Its own adapter addresses are labelled Server (this PC) in the inventory and map. A later Windows fix within 35 m of the one held, or within its own error if larger, leaves the point exactly where it was, so jitter does not restart the walking guide. A fix with under half the held error, or the first of 35 m or better after a rougher one, replaces it anyway; a restart starts from the first new fix.

In Pixel 1.10, **Set server location here** listens to Android's fused location for 15 seconds while the phone is held beside the PC, averages the best fixes and sends the result in a signed upload. The server saves it with its error, only when that is 35 m or better, and it replaces any earlier point.

**Set server location** stores one point in anchor.json beside the database. It is not part of the archive export. A click is good to about eight screen pixels at its zoom and never better than 4 m; a point rougher than 35 m is shown but joins no fit and is not sent to the phone. Points clicked before this carry no accuracy and count as 4 m. **Use automatic location** removes a placed point, including one the phone measured, and returns to the Windows location. For each radio the Pixel surveyed, the PC readings from the same period join the position fit as one extra fixed receiver. It also counts as a viewing direction, so it can close a side the walk missed. It never creates an estimate on its own: the five-position and coverage rules still apply to the walk. The radio is assumed stationary.

The two antennas hear at different strengths. Readings taken within the same ten seconds while the Pixel is within 15 m of the PC give the difference. With three or more radios compared, the median difference is removed and the PC may still disagree by 5 dB at no cost. Before that it may disagree by 10 dB. A fit that fails with the PC reading falls back to the walk alone.

## Phone walking guide

While a route records, the app shows GPS as waiting (over 35 m), usable (over 15 m) or good, and points to the next of sixteen spots: eight at 30 m and eight at 60 m around the PC, or around the first good fix when no PC position is set. A spot counts when a fix of 20 m or better comes within 10 m, or within the fix's own error if larger. The guide runs on the phone, so it keeps working out of Wi-Fi range. It does not know about fences or buildings; use Skip. The phone learns the PC position from a signed reply.

## Links and review

patterns.py matches sightings within three seconds on the same trip. A scan with over twelve nearby radios cannot create a pair. The movement test checks gaps, plausible speed and locations at least 120 meters apart. Stationary estimates stay outside shared movement scoring.

Scores start at 40, add up to 30 for separated shared sightings and add 15 for movement across surveys. Crowding, widespread presence and separate sightings reduce the score. The dashboard shows each reason. Purple dashed segments use only shared observations and break at survey boundaries or long gaps. No line joins two unrelated final positions. Edges at 60 or more create temporary connected groups. A path through another radio can link two members indirectly. No score can modify identity, names or manual links.

Recurring receiver places require separate surveys or a gap of at least ten minutes. A single radio heard at four widely separated places for at least a minute across two surveys can also trigger review. Nearby travel, public transit and equipment carried by the surveyor can cause these observations. Scores describe shared radio evidence and cannot establish ownership or intent.

## Map and testing

atlas.js uses Web Mercator with map-relative pan, zoom and a scale bar. The desktop reuses the existing USGS local tile cache. Cached USGS tiles stop at level 16. Levels 17 to 19 come from Esri World Imagery over a USGS level 16 base, and their native detail varies by area. Esri terms apply to those tiles. Level 20 magnifies level 19. Cached-only mode, route, estimate outlines, usual areas, movement links and recurring zones are independent layers. The filter for overlapping markers is visual only.

Run python check.py for the positioning, GPS alignment, outlier, movement and repeated-visit fixtures. Run python tests/smoke.py for a disposable synthetic walk that exercises the API, aerial-map fallbacks, estimate selection, zoom and navigation back to the readings. Validate absolute accuracy with a transmitter whose position is independently known before relying on model radii.
