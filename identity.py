import re
import socket
import time
import urllib.request
from http.client import HTTPException
from bleak.backends._manufacturers import MANUFACTURERS

prefixes = {}
registry = "Loading vendor list"
source = "https://www.wireshark.org/download/automated/data/manuf"
names = {}
MINIMUM_ENTRIES = 10000  # the real list is several times longer; fewer means cut off


def read_registry(data):
    """Return the vendor entries and whether the list looks whole."""
    lines = data.decode("utf8", errors="replace").splitlines()
    ended = data.endswith(b"\n")
    if not ended:
        lines = lines[:-1]  # a cut line could name the wrong prefix or maker
    entries = {}
    for line in lines:
        if not line or line.startswith("#"):
            continue
        fields = line.split(None, 2)
        if len(fields) < 2:
            continue
        address, _, bits = fields[0].partition("/")
        try:
            size = int(bits or 24)//4
        except ValueError:
            continue
        entries[address.replace(":", "")[:size].upper()] = fields[-1].strip()
    return entries, ended and len(entries) >= MINIMUM_ENTRIES


def load_registry(root):
    global registry
    path = root / "manuf"
    entries, whole = {}, False
    try:
        if path.exists():
            entries, whole = read_registry(path.read_bytes())
        if not whole:
            with urllib.request.urlopen(source, timeout=15) as response:
                data = response.read()
            fresh, complete = read_registry(data)
            if complete:
                path.write_bytes(data)
                entries, whole = fresh, True
    except (OSError, ValueError, HTTPException):
        pass
    prefixes.update(entries)
    if whole:
        registry = "Wireshark MAC registry · local copy"
    elif entries:
        registry = "Wireshark MAC registry · incomplete local copy"
    else:
        registry = "Vendor list unavailable"


def vendor(address):
    digits = re.sub(r"[:.\s-]", "", address).upper()
    if not re.fullmatch("[0-9A-F]{6}([0-9A-F]{6})?", digits):
        return "Enter a MAC address or its first six digits"
    if int(digits[:2], 16) & 2:
        return "Locally assigned / possibly private"
    for size in (9, 7, 6):
        if digits[:size] in prefixes:
            return prefixes[digits[:size]]
    return "No registered prefix match"


def hostname(ip, mac):
    now = time.monotonic()
    cached = names.get((ip, mac))
    if cached and cached[0] > now:
        return cached[1]
    try:
        value = socket.gethostbyaddr(ip)[0].rstrip(".")
        if value == ip:
            value = ""
    except OSError:
        value = ""
    names[ip, mac] = (now + (600 if value else 90), value)
    return value


def advertisement(d, ad):
    d["companies"] = [MANUFACTURERS.get(i, f"Company ID {i}") for i in ad.manufacturer_data]
    d["services"] = sorted(set(ad.service_uuids) | set(ad.service_data))


# Name matches are hints. Vendor allocations alone cannot identify a model.
rules = [
    ("Tracker", r"air[\s-]?tag|smart[\s-]?tag|tile (mate|pro|slim)|chipolo|tracker|find my"),
    ("Drone", r"\bdrone\b|\buav\b|mavic|dji[ _-]?(mini|air|avata|phantom|fpv)|quadcopter"),
    ("Camera", r"camera|webcam|\bcam\b|wyze.?cam|gopro|doorbell|ipcam|reolink|blink mini|tapo.?c\d"),
    ("Headset", r"headset|gaming headset"),
    ("Headphones", r"headphones?|earbuds?|airpods?|galaxy buds|wh-1000|wf-1000|powerbeats"),
    ("Microphone", r"microphone|\bmic\b|yeti|fifine"),
    ("Speaker", r"speaker|echo (dot|show)|homepod|soundbar"),
    ("TV", r"roku|chromecast|smart.?tv|\btv\b"),
    ("Phone", r"iphone|pixel \d|galaxy [saz]\d|android"),
    ("Computer", r"desktop|laptop|macbook|thinkpad"),
    ("Input device", r"keyboard|mouse|controller|gamepad"),
    ("Watch", r"watch|fitbit"),
    ("Printer", r"printer|officejet|laserjet"),
    ("Network equipment", r"router|access point|gateway"),
]


def identify(name, services=()):
    for kind, pattern in rules:
        if re.search(pattern, name, re.I):
            return kind, "Name match"
    codes = {s[:8].lower() for s in services}
    for code, kind in (("0000feaa", "Beacon"), ("0000184d", "Microphone control"),
                       ("00001850", "Audio device"), ("00001812", "Input device"),
                       ("0000180d", "Heart rate sensor")):
        if code in codes:
            return kind, "Advertised service " + code[-4:]
    return "Unclassified", "Limited identification data"


def describe(k, d, known):
    lan = "ip" in d
    maker = vendor(d["mac"]) if lan else ", ".join(d["companies"])
    kind, clue = identify(d["name"], d.get("services", []))
    if kind == "Unclassified" and k in known:
        kind, _ = identify(known[k])
        if kind != "Unclassified":
            clue = "Nickname match"
    if d.get("router"):
        kind, clue = "Gateway", "Windows default route"
    trusted = k in known
    score = 0 if trusted else 40
    reasons = ["Trusted by you" if trusted else "Unrecognized +40"]
    if not trusted:
        if lan and d["state"] == "Connected":
            score += 20
            reasons.append("Connected +20")
        if d.get("near"):
            score += 15
            reasons.append("Sustained proximity +15")
        if kind in ("Tracker", "Camera", "Drone"):
            score += 25
            reasons.append("Possible " + kind.lower() + " +25")
    return dict(**d, maker=maker, kind=kind, clue=clue, score=score, reasons=reasons)
