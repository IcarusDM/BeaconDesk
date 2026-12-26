"""What this PC knows about itself: its own radio addresses and where Windows thinks it is."""

import asyncio
import json
import re
import subprocess

import atlas

LOCATE = """
Add-Type -AssemblyName System.Device
$w = New-Object System.Device.Location.GeoCoordinateWatcher('High')
$null = $w.TryStart($false, [TimeSpan]::FromSeconds(15))
for ($i = 0; $i -lt 30 -and $w.Position.Location.IsUnknown; $i++) { Start-Sleep -Milliseconds 500 }
$p = $w.Position.Location
if (-not $p.IsUnknown) { @{lat=$p.Latitude; lon=$p.Longitude; accuracy=$p.HorizontalAccuracy} | ConvertTo-Json -Compress }
$w.Stop()
"""


def _run(command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=45,
                              stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_addresses(listing):
    return {m.replace("-", ":").upper() for m in re.findall(r"(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2}", listing)}


def parse_location(text):
    """A Windows fix as an automatic anchor, or None."""
    try:
        found = json.loads(text)
        spot = atlas.valid_anchor(found["lat"], found["lon"])
        accuracy = float(found["accuracy"])
    except (ValueError, KeyError, TypeError):
        return None
    if not spot or not 0 < accuracy < 5000:
        return None
    return dict(spot, accuracy=accuracy, auto=True)


async def addresses():
    return parse_addresses(await asyncio.to_thread(_run, ["getmac", "/fo", "csv", "/nh"]))


async def location():
    return parse_location(await asyncio.to_thread(
        _run, ["powershell", "-NoProfile", "-NonInteractive", "-Command", LOCATE]))
