"""Synthetic keeper tests. A fake adb stands in: no subprocess, device or network."""
import io
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import serve

PHONE, OTHER = "adb-SYNTH (2)._adb-tls-connect._tcp", "192.0.2.7:5555"
ADD = ("reverse", "--no-rebind", "tcp:18770", "tcp:18770")
FIND = ("shell", "pm", "path", "local.beacondesk.receiver")


class FakeAdb:
    def __init__(self, devices, installed=(PHONE,), failing=()):
        self.devices, self.installed, self.failing = devices, installed, failing
        self.forwarded, self.calls = set(), []

    def __call__(self, *args):
        self.calls.append(args)
        if args == ("devices",):
            rows = "".join(f"{serial}\t{state}\n" for serial, state in self.devices)
            return 0, "List of devices attached\n" + rows
        serial, command = args[1], args[2:]
        if serial in self.failing:
            raise subprocess.TimeoutExpired(["adb", "-s", serial], 1)
        if command == FIND:
            return (0, "package:/data/app/x/base.apk\n") if serial in self.installed else (1, "")
        if command == ADD and serial not in self.forwarded:
            self.forwarded.add(serial)
            return 0, ""
        return 1, ""


class PhoneLink(unittest.TestCase):
    def test_forwards_only_18770_to_the_device_with_the_app(self):
        adb = FakeAdb([(OTHER, "device"), (PHONE, "device")])
        self.assertEqual(1, serve.restore_phone_link(adb))
        self.assertEqual([("devices",), ("-s", OTHER, *FIND), ("-s", PHONE, *FIND), ("-s", PHONE, *ADD)],
                         adb.calls)

    def test_an_existing_forward_is_left_alone_and_a_lost_one_returns(self):
        adb = FakeAdb([(PHONE, "device")])
        self.assertEqual([1, 0], [serve.restore_phone_link(adb), serve.restore_phone_link(adb)])
        adb.forwarded.clear()
        self.assertEqual(1, serve.restore_phone_link(adb))

    def test_offline_and_unauthorized_devices_are_not_touched(self):
        adb = FakeAdb([(PHONE, "offline"), (OTHER, "unauthorized")])
        self.assertEqual(0, serve.restore_phone_link(adb))
        self.assertEqual([("devices",)], adb.calls)

    def test_a_hung_device_does_not_hide_the_phone(self):
        adb = FakeAdb([(OTHER, "device"), (PHONE, "device")], failing=(OTHER,))
        self.assertEqual(1, serve.restore_phone_link(adb))

    def test_errors_are_harmless_and_logs_name_no_device(self):
        adb = FakeAdb([(PHONE, "device")])
        out = io.StringIO()
        with redirect_stdout(out), patch.object(serve, "find_adb", lambda: "adb"):
            for error in (OSError(PHONE), subprocess.TimeoutExpired(["adb", PHONE], 1), ValueError(PHONE)):
                with patch.object(serve, "adb_run", side_effect=error):
                    serve.link_once()
            self.assertEqual("", out.getvalue())
            with patch.object(serve, "adb_run", lambda path, *args: adb(*args)):
                serve.link_once()
        self.assertIn("18770", out.getvalue())
        self.assertNotIn("SYNTH", out.getvalue())

    def test_no_adb_means_nothing_runs(self):
        with patch.object(serve, "find_adb", lambda: None), \
             patch.object(serve, "adb_run", side_effect=AssertionError("ran")):
            serve.link_once()

    def test_adb_runs_outside_the_job_without_pipes_or_secrets(self):
        seen = {}

        def run(command, **options):
            seen.update(options, command=command)
            options["stdout"].write(b"answer\n")
            return subprocess.CompletedProcess(command, 0)

        with patch.object(serve.subprocess, "run", run), \
             patch.dict(os.environ, {"SYNTHETIC_TOKEN": "x"}):
            self.assertEqual((0, "answer\n"), serve.adb_run("adb", "devices"))
        self.assertEqual(["adb", "devices"], seen["command"])
        self.assertNotIn("SYNTHETIC_TOKEN", seen["env"])
        self.assertNotIn(subprocess.PIPE, (seen["stdout"], seen["stderr"]))
        self.assertTrue(seen["timeout"])
        if os.name == "nt":
            self.assertTrue(seen["creationflags"] & subprocess.CREATE_BREAKAWAY_FROM_JOB)

    @unittest.skipUnless(os.name == "nt", "Windows job object")
    def test_job_kills_children_but_lets_adb_break_away(self):
        import ctypes
        flags = []

        class Call:
            def __init__(self, result=1):
                self.result = result

            def __call__(self, *args):
                if len(args) == 4:
                    flags.append(args[2]._obj.basic.flags)
                return self.result

        class Kernel:
            def __init__(self, *args, **kwargs):
                self.CreateJobObjectW, self.GetCurrentProcess = Call(), Call()
                self.SetInformationJobObject, self.AssignProcessToJobObject = Call(), Call()

        with patch.object(ctypes, "WinDLL", Kernel):
            serve.kill_child_with_me()
        self.assertEqual([0x2000 | 0x800], flags)
