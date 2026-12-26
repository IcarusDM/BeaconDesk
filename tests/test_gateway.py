"""Gateway page parsing and presence, using made-up router pages only."""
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


class CleanupTests(unittest.TestCase):
    def only(self, **cells):
        (result,) = gateway.associations(page(row(**cells))).values()
        return result

    def test_whitespace_runs_become_one_space(self):
        self.assertIs(self.only(state=" \n Not \t\n  Connected \r\n")["online"], False)
        self.assertEqual(self.only(ip="\n  192.0.2.10 \t")["ip"], "192.0.2.10")
        self.assertEqual(self.only(drops="1 \n\t 2")["drops"], "1 2")

    def test_nonbreaking_space_is_a_space(self):
        self.assertEqual(self.only(radio="2.4&nbsp;GHz")["band"], "2.4 GHz")
        self.assertEqual(self.only(radio="5\xa0GHz")["band"], "5 GHz")
        self.assertIs(self.only(state="Not&nbsp;&#160;Connected")["online"], False)

    def test_entities_are_decoded(self):
        self.assertEqual(self.only(drops="1&amp;2")["drops"], "1&2")

    def test_tags_are_removed(self):
        self.assertIs(self.only(state='<span class="s">Connected</span>')["online"], True)
        self.assertEqual(self.only(ip="<a\nhref='#'>192.0.2.10</a>")["ip"], "192.0.2.10")

    def test_tags_separate_words(self):
        self.assertIs(self.only(state="Not<br>Connected")["online"], False)
        self.assertEqual(self.only(radio="2.4<br/>GHz")["band"], "2.4 GHz")

    def test_escaped_brackets_are_text_not_tags(self):
        self.assertEqual(self.only(drops="&lt;1&gt;")["drops"], "<1>")

    def test_address_cell_is_cleaned_before_matching(self):
        result = gateway.associations(page(row(mac="\n <b>00:00:5e:00:53:0a</b>&nbsp; ")))
        self.assertEqual(list(result), ["00:00:5E:00:53:0A"])


class AddressTests(unittest.TestCase):
    def test_only_a_whole_address_is_accepted(self):
        good = "00:00:5e:00:53:0a"
        for name, bad in (
                ("extra digit", good + "0"), ("trailing text", good + " (made up)"),
                ("leading text", "id " + good), ("leading digit", "0" + good),
                ("seven pairs", good + ":0b"), ("five pairs", good[:-3]),
                ("short pair", good[1:]), ("long pair", "00:000:5e:00:53:0a"),
                ("not hex", good[:-1] + "g"), ("dashes", good.replace(":", "-")),
                ("dots", good.replace(":", ".")), ("no separators", good.replace(":", "")),
                ("two addresses", good + " 00:00:5e:00:53:0b"), ("empty", "")):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, "Incomplete client row"):
                    gateway.associations(page(row(mac=bad)))


def device(mac="00:00:5e:00:53:0a", **fields):
    rows = "".join(f'<tr><th scope="row">{key}</th>\n <td class="v">{value}</td></tr>'
                   for key, value in fields.items())
    return f"<tr><th>MAC Address</th><td>{mac}</td></tr>{rows}"


def listing(*devices):
    return "<html><body><table>" + "".join(devices) + "</table></body></html>"


class DirectoryTests(unittest.TestCase):
    def test_fields(self):
        full = device(**{"IPv4 Address / Name": "192.0.2.10 / <b>made-up&nbsp;desk</b>",
                         "Connection Type": "Wi-Fi  5 GHz<br>Name: made-up-net",
                         "Last Activity": "made-up\ntime", "Status": "on", "Mesh Client": "No"})
        wired = device("00:00:5e:00:53:0b", **{"IPv4 Address / Name": "192.0.2.11",
                       "Name": "made-up box", "Connection Type": "Ethernet LAN-1", "Status": "off"})
        self.assertEqual(gateway.directory(listing(full, wired)), {
            "00:00:5E:00:53:0A": dict(ip="192.0.2.10", name="made-up desk", link="Wi-Fi",
                                      lastActivity="made-up time", online=True, mesh="No",
                                      connection="Wi-Fi 5 GHz"),
            "00:00:5E:00:53:0B": dict(ip="192.0.2.11", name="made-up box", link="Wired",
                                      lastActivity="", online=False, mesh="",
                                      connection="Ethernet LAN-1")})

    def test_later_table_does_not_change_the_last_device(self):
        later = ('<table><tr><th>Status</th><td>off</td></tr>'
                 '<tr><th>Name</th><td>made-up other</td></tr></table></body>')
        for name, fields, online in (("has a status", {"Status": "on"}, True),
                                     ("has none", {}, False)):
            with self.subTest(name):
                text = listing(device(**fields)).replace("</body>", later)
                (result,) = gateway.directory(text).values()
                self.assertEqual((result["online"], result["name"]), (online, ""))

    def test_entry_without_address_is_skipped(self):
        # The address must be in the first cell, not anywhere later in the entry.
        bad = device("unknown", **{"Name": "00:00:5e:00:53:0c"})
        self.assertEqual(list(gateway.directory(listing(bad, device()))), ["00:00:5E:00:53:0A"])

    def test_unusable_pages(self):
        for name, text in (("no devices", listing()), ("no address", listing(device("none"))),
                           ("cut off", listing(device()).replace("</html>", ""))):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, "Missing inventory"):
                    gateway.directory(text)


class PresenceTests(unittest.TestCase):
    def test_first_reading_is_silent_and_leaving_needs_two_misses(self):
        presence = gateway.Presence()
        nothing = (set(), set())
        self.assertEqual(presence.update({"a", "b"}), nothing)
        self.assertEqual(presence.update({"a"}), nothing)
        self.assertEqual(presence.update({"a"}), (set(), {"b"}))
        self.assertEqual(presence.update({"a"}), nothing)
        self.assertEqual(presence.update({"a", "b"}), ({"b"}, set()))

    def test_return_after_one_miss_is_not_a_join(self):
        presence = gateway.Presence()
        presence.update({"a"})
        self.assertEqual(presence.update(set()), (set(), set()))
        self.assertEqual(presence.update({"a"}), (set(), set()))
        self.assertEqual(presence.update(set()), (set(), set()))
        self.assertEqual(presence.update(set()), (set(), {"a"}))


if __name__ == "__main__":
    unittest.main()
