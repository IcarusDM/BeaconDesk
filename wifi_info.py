"""Decode only the security and channel announcements in a local BSS result."""

import re

CIPHERS = {
    1: "WEP-40",
    2: "TKIP",
    4: "CCMP-128",
    5: "WEP-104",
    8: "GCMP-128",
    9: "GCMP-256",
    10: "CCMP-256",
}
AUTH = {
    1: "Enterprise",
    2: "PSK",
    3: "FT Enterprise",
    4: "FT PSK",
    5: "Enterprise SHA256",
    6: "PSK SHA256",
    8: "SAE",
    9: "FT SAE",
    11: "Suite B",
    12: "Suite B 192",
    13: "FT Enterprise 192",
    18: "OWE",
    24: "SAE EXT",
    25: "FT SAE EXT",
}
STANDARDS = {
    4: "802.11a",
    5: "802.11b",
    6: "802.11g",
    7: "Wi-Fi 4",
    8: "Wi-Fi 5",
    9: "802.11ad",
    10: "Wi-Fi 6",
    11: "Wi-Fi 7",
}
ANDROID_PHY = {1: "Legacy", 4: "Wi-Fi 4", 5: "Wi-Fi 5", 6: "Wi-Fi 6", 7: "802.11ad", 8: "Wi-Fi 7"}
WIDTH = {0: 20, 1: 40, 2: 80, 3: 160, 4: "80+80", 5: 320}


def suites(data, legacy):
    oui = bytes.fromhex("0050f2" if legacy else "000fac")
    if len(data) < 8 or data[:2] != bytes([1, 0]):
        return None

    def decode(code, names):
        if code[:3] == oui:
            return names.get(code[3], "Unknown")
        return "Vendor specific"

    pos = 6
    lists = []
    for mapping in (CIPHERS, AUTH):
        count = int.from_bytes(data[pos : pos + 2], "little")
        pos += 2
        if count < 1 or pos + 4 * count > len(data):
            return None
        lists.append([decode(data[i : i + 4], mapping) for i in range(pos, pos + 4 * count, 4)])
        pos += 4 * count
    ciphers, auth = lists
    versions = []
    if legacy:
        versions.append("WPA")
    else:
        if any(
            "PSK" in v or v in ("Enterprise", "FT Enterprise", "Enterprise SHA256", "Suite B")
            for v in auth
        ):
            versions.append("WPA2")
        if any("SAE" in v or "192" in v for v in auth):
            versions.append("WPA3")
        if "OWE" in auth:
            versions.append("Enhanced Open (OWE)")
    result = dict(
        security=" / ".join(versions) or "RSN",
        auth=auth,
        ciphers=ciphers,
        groupCipher=decode(data[2:6], CIPHERS),
    )
    if not legacy and len(data) >= pos + 2:
        flags = data[pos]
        result["pmf"] = "Required" if flags & 64 else "Supported" if flags & 128 else "Not advertised"
    return result


def windows(fields, cap, phy, quality):
    info = dict(quality=quality, standard=STANDARDS.get(phy, "Unknown"), privacy=bool(cap & 16))
    pos = 0
    policies = []
    while pos + 2 <= len(fields):
        tag, n = fields[pos : pos + 2]
        pos += 2
        if pos + n > len(fields):
            break
        data = fields[pos : pos + n]
        pos += n
        if tag == 48:
            policies.append(suites(data, False))
        elif tag == 221 and data.startswith(bytes.fromhex("0050f201")):
            policies.append(suites(data[4:], True))
        elif tag == 61 and n >= 2:
            info["width"] = 40 if data[1] & 4 else 20
        elif tag == 192 and n >= 3 and data[0]:
            width = {1: 80, 2: 160, 3: "80+80"}.get(data[0])
            if data[0] == 1 and data[2]:
                width = 160 if abs(data[1] - data[2]) == 8 else "80+80"
            if width:
                info["width"] = width
        elif tag == 255 and data[:1] == bytes([35]):
            info["standard"] = "Wi-Fi 6"
        elif tag == 255 and data[:1] == bytes([108]):
            info["standard"] = "Wi-Fi 7"
    valid = [p for p in policies if p]
    if valid:
        for policy in valid:
            info.update(policy)
        for field in ("ciphers", "auth", "security"):
            entries = dict.fromkeys(
                v for p in valid for v in (p[field].split(" / ") if field == "security" else p[field])
            )
            info[field] = " / ".join(entries) if field == "security" else list(entries)
    elif policies or pos != len(fields) or not fields:
        info["security"] = "Unknown"
    elif cap & 16:
        info["security"] = "Protected · legacy or unknown"
    else:
        info["security"] = "Open"
    return info


def android(caps, width, standard):
    flags = caps.upper()
    labels = []
    if "WPA-" in flags:
        labels.append("WPA")
    if (
        "WPA2" in flags
        or "RSN" in flags
        and ("PSK" in flags or "EAP" in flags and "WPA3" not in flags and "SUITE_B_192" not in flags)
    ):
        labels.append("WPA2")
    if "SAE" in flags or "WPA3" in flags or "SUITE_B_192" in flags:
        labels.append("WPA3")
    if "OWE" in flags:
        labels.append("Enhanced Open (OWE)")
    if "WEP" in flags:
        labels.append("WEP")
    if not labels:
        labels.append("Open" if re.fullmatch(r"(?:\[(?:ESS|WPS|IBSS)\])+", flags) else "Unknown")
    return dict(
        security=" / ".join(labels),
        capabilities=caps[:384],
        pmf="Required" if "MFPR" in flags else "Supported" if "MFPC" in flags else "Unknown",
        auth=[s for s in ("PSK", "SAE", "EAP", "OWE") if s in flags],
        ciphers=[s for s in ("CCMP", "GCMP", "TKIP") if s in flags],
        width=WIDTH.get(width),
        standard=ANDROID_PHY.get(standard, "Unknown"),
    )
