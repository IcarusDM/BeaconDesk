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

Separate visits yield independent estimates. The ordinary area combines the retained uncertainty circles into an outer polygon. Distant estimates are excluded with a median-distance test. If independent estimates from a new and an earlier survey differ by more than 90 meters and twice their combined radii, review shows the prior area and displacement. Movement, changes in the surroundings and reused addresses can all explain a shift.

## Links and review

patterns.py matches sightings within three seconds on the same trip. A scan with over twelve nearby radios cannot create a pair. The movement test checks gaps, plausible speed and locations at least 120 meters apart. Stationary estimates stay outside shared movement scoring.

Scores start at 40, add up to 30 for separated shared sightings and add 15 for movement across surveys. Crowding, widespread presence and separate sightings reduce the score. The dashboard shows each reason. Purple dashed segments use only shared observations and break at survey boundaries or long gaps. No line joins two unrelated final positions. Edges at 60 or more create temporary connected groups. A path through another radio can link two members indirectly. No score can modify identity, names or manual links.

Recurring receiver places require separate surveys or a gap of at least ten minutes. A single radio heard at four widely separated places for at least a minute across two surveys can also trigger review. Nearby travel, public transit and equipment carried by the surveyor can cause these observations. Scores describe shared radio evidence and cannot establish ownership or intent.

## Map and testing

atlas.js uses Web Mercator with map-relative pan, zoom and a scale bar. The desktop reuses the existing USGS local tile cache. Aerial coverage tops out at level 16 in this build. Further zoom magnifies the imagery. Cached-only mode, route, estimate outlines, usual areas, movement links and recurring zones are independent layers. The filter for overlapping markers is visual only.

Run python check.py for the positioning, GPS alignment, outlier, movement and repeated-visit fixtures. Run python tests/smoke.py for a disposable synthetic walk that exercises the API, aerial-map fallbacks, estimate selection, zoom and navigation back to the readings. Validate absolute accuracy with a transmitter whose position is independently known before relying on model radii.
