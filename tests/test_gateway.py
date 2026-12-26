"""Wi-Fi association table parsing, using made-up router pages only."""
import unittest

import gateway

HEADINGS = ("MAC Address", "Authentication State", "IP", "Radio", "C5", "C6", "C7", "C8",
            "C9", "Signal", "Drops", "Deauth")


def row(mac="00:00:5e:00:53:0a", state="Connected", ip="192.0.2.10", radio="5 GHz",
        signal="-41 dBm", drops="3", deauth="1"):
    return [mac, state, ip, radio, "x4", "x5", "x6", "x7", "x8", signal, drops, deauth]


def table(*rows):
    head = "<tr>" + "".join(f"<th>{h}</th>" for h in HEADINGS) + "</tr>"
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>\n" for cells in rows)
    return f"<table>{head}\n{body}</table>"


def page(*rows):
    return f"<html><body>{table(*rows)}</body></html>"


class AssociationTests(unittest.TestCase):
    def rejects(self, text, reason):
        with self.assertRaisesRegex(ValueError, reason):
            gateway.associations(text)

    def test_good_table(self):
        good = page(
            row(mac="00:00:5e:00:53:0a", radio="<b>Radio&nbsp;2.4 GHz</b>",
                signal=" -41 dBm (made up)"),
            row(mac="00:00:5E:00:53:0B", state="Not Connected", ip="192.0.2.11",
                radio="unknown", signal="-70dBm", drops="0", deauth="7"))
        # A later table is not part of the client table.
        good = good.replace("</body>", "<table><tr></tr><tr><td>other</td></tr></table></body>")
        self.assertEqual(gateway.associations(good), {
            "00:00:5E:00:53:0A": dict(ip="192.0.2.10", online=True, band="2.4 GHz",
                                      signal="-41", drops="3", deauth="1"),
            "00:00:5E:00:53:0B": dict(ip="192.0.2.11", online=False, band="Wi-Fi",
                                      signal="-70", drops="0", deauth="7")})

    def test_known_states(self):
        for state, online in (("CONNECTED", True), ("Disconnected", False),
                              ("Authenticated", False), ("Unauthenticated", False)):
            with self.subTest(state=state):
                result = gateway.associations(page(row(state=state)))
                self.assertIs(result["00:00:5E:00:53:0A"]["online"], online)

    def test_short_or_malformed_row(self):
        second = row(mac="00:00:5e:00:53:0b")
        for name, bad in (("short", second[:11]), ("long", [*second, "extra"]),
                          ("bad address", row(mac="not-a-mac"))):
            with self.subTest(name):
                # One bad row rejects the whole page, not just that row.
                self.rejects(page(row(), bad), "Incomplete client row")

    def test_unknown_state(self):
        self.rejects(page(row(), row(mac="00:00:5e:00:53:0b", state="Dozing")),
                     "Unknown association state")

    def test_empty_table(self):
        self.rejects(page(), "Empty client table")

    def test_missing_table(self):
        self.rejects("<html><body>Made-up sign-in page</body></html>", "Missing client table")

    def test_cut_off_page(self):
        whole = page(row(), row(mac="00:00:5e:00:53:0b"))
        for name, text in (("inside a row", whole[:whole.index("00:00:5e:00:53:0b") + 40]),
                           ("after the table", whole[:whole.index("</body>")])):
            with self.subTest(name):
                self.rejects(text, "Missing client table")


if __name__ == "__main__":
    unittest.main()
