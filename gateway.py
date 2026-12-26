"""Read the home gateway's device list and Wi-Fi association table."""
import re
from html import unescape

BASE = "http://192.168.1.254/cgi-bin/"
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.I)


def clean(fragment):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def directory(page):
    result = {}
    for part in page.split("MAC Address</th>")[1:]:
        part = part.split("</table>", 1)[0]  # a later table is not this device
        address = MAC.search(part.split("</td>", 1)[0])
        if not address:
            continue
        fields = {key: clean(value) for key, value in re.findall(
            r'<th[^>]*>([^<]+)</th>\s*<td[^>]*>(.*?)</td>', part, re.S)}
        ip, _, name = fields.get("IPv4 Address / Name", "").partition("/")
        link = fields.get("Connection Type", "")
        result[address[0].upper()] = dict(
            ip=ip.strip(), name=name.strip() or fields.get("Name", ""),
            link="Wi-Fi" if link.startswith("Wi-Fi") else "Wired",
            lastActivity=fields.get("Last Activity", ""),
            online=fields.get("Status") == "on",
            mesh=fields.get("Mesh Client", ""), connection=link.split("Name:")[0].strip())
    if not result or "</html>" not in page:
        raise ValueError("Missing inventory")
    return result


def associations(page):
    if "Authentication State</th>" not in page or "</html>" not in page:
        raise ValueError("Missing client table")
    table = page.split("Authentication State</th>", 1)[1].split("</table>", 1)[0]
    result = {}
    for row in table.split("</tr>")[1:]:
        cells = [clean(v) for v in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if not cells:
            continue
        if len(cells) != 12 or not MAC.fullmatch(cells[0]):
            raise ValueError("Incomplete client row")
        if cells[1].lower() not in ("connected", "disconnected", "not connected", "authenticated", "unauthenticated"):
            raise ValueError("Unknown association state")
        band = re.search(r"[\d.]+ GHz", cells[3])
        result[cells[0].upper()] = dict(
            ip=cells[2], online=cells[1].lower()=="connected",
            band=band[0] if band else "Wi-Fi", signal=cells[9].split("dBm")[0].strip(),
            drops=cells[10], deauth=cells[11])
    if not result:
        raise ValueError("Empty client table")
    return result


class Presence:
    def __init__(self):
        self.current = None
        self.missing = set()

    def update(self, connected):
        if self.current is None:
            self.current = set(connected)
            return set(), set()
        joined = connected - self.current
        absent = self.current - connected
        left = self.missing & absent
        self.missing = absent - left
        self.current = connected | self.missing
        return joined, left
