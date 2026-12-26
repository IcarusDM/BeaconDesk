import unittest

from wifi_info import android, windows


def rsn(*auth, flags=0):
    prefix = bytes.fromhex("000fac")
    cipher = prefix + bytes([4])
    data = bytes([1, 0]) + cipher + bytes([1, 0]) + cipher + bytes([len(auth), 0])
    data += b"".join(prefix + bytes([a]) for a in auth) + bytes([flags, 0])
    return bytes([48, len(data)]) + data


class WiFiTests(unittest.TestCase):
    def test_transition_and_frame_protection(self):
        both = windows(rsn(2, 8, flags=128), 16, 10, 94)
        self.assertIn("WPA2", both["security"])
        self.assertIn("WPA3", both["security"])
        self.assertEqual(["PSK", "SAE"], both["auth"])
        self.assertEqual("Supported", both["pmf"])
        self.assertEqual("Required", windows(rsn(8, flags=192), 16, 10, 94)["pmf"])
        self.assertIn("OWE", windows(rsn(18), 16, 10, 94)["security"])

    def test_partial_security_info_is_never_labeled_open(self):
        frame = rsn(2)
        for length in range(len(frame)):
            self.assertNotEqual("Open", windows(frame[:length], 16, 7, 0)["security"])
        self.assertEqual("Open", windows(bytes([0, 0]), 0, 7, 85)["security"])
        self.assertNotEqual("Open", windows(bytes([0, 0]), 16, 7, 85)["security"])

    def test_phone_and_windows_security(self):
        phone = android("[RSN-PSK+SAE-CCMP][ESS][MFPC]", 2, 6)
        self.assertEqual(windows(rsn(2, 8), 16, 10, 90)["security"], phone["security"])
        self.assertEqual(80, phone["width"])
        self.assertNotIn("WPA2", android("[RSN-SAE-CCMP][ESS]", 1, 6)["security"])
        self.assertEqual("Unknown", android("", 0, 0)["security"])
        self.assertEqual("Open", android("[ESS]", 0, 1)["security"])
