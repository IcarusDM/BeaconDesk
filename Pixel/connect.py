"""Connect the local receiver APK to the current BeaconDesk session."""
import os
from pathlib import Path
import ipaddress
import re
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen

folder = Path(__file__).resolve().parent
adb = shutil.which("adb") or str(Path.home()/"Downloads"/"platform-tools"/"adb.exe")
url = "http://127.0.0.1:18869/"
package = "local.beacondesk.receiver"


def android(*args, serial=None, timeout=45):
    cmd = [adb] + (["-s", serial] if serial else []) + list(args)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Android command failed.")
    return result.stdout.strip()


def phones():
    """Each authorized Pixel once. Wireless debugging lists one phone by address and by mDNS name."""
    result = {}
    for line in android("devices").splitlines()[1:]:
        # An mDNS name can contain spaces; adb separates it from the state with a tab.
        serial, _, state = line.partition("\t")
        if state.strip()!="device":
            continue
        model=android("shell","getprop","ro.product.model",serial=serial)
        if "pixel" not in model.lower():
            continue
        hardware=android("shell","getprop","ro.serialno",serial=serial) or serial
        rank=2 if "._adb" in serial else 1 if ":" in serial else 0  # USB, address, mDNS
        if hardware not in result or rank<result[hardware][0]:
            result[hardware]=(rank,serial,model)
    return [(serial,model) for _,serial,model in result.values()]


def endpoint(prompt):
    while True:
        try:
            address, port = input(prompt).strip().split(":")
            ip = ipaddress.IPv4Address(address)
            if ip.is_private and not (ip.is_multicast or ip.is_loopback or ip.is_unspecified) and 1 <= int(port) <= 65535:
                return f"{ip}:{int(port)}"
        except ValueError:
            pass
        print("Use the private IPv4 address and port shown on your Pixel, including the colon.")


def wireless_pixel():
    print("No USB needed. Connect the Pixel to this PC's Wi-Fi.")
    print("On the Pixel open Settings > System > Developer options > Wireless debugging.")
    print("If Developer options is missing, tap Build number 7 times in About phone.")
    if input("Is this PC already listed under Paired devices? [y/N] ").strip().lower()!="y":
        print("On the Pixel tap Pair device with pairing code. Leave the popup open.")
        pairing=endpoint("1. IP:port from the PAIRING popup > ")
        subprocess.run([adb,"pair",pairing],check=True)
    print("Use IP address & port on the MAIN Wireless debugging screen now.")
    while True:
        address=endpoint("2. Connection IP:port > ")
        result=android("connect",address)
        print(result)
        for _ in range(4):
            if any(line.split()[:2]==[address,"device"] for line in android("devices").splitlines()):
                model=android("shell","getprop","ro.product.model",serial=address)
                if "pixel" not in model.lower():
                    raise RuntimeError("The device at this address is not reporting a Pixel model.")
                return [(address,model)]
            time.sleep(1)
        print("No authorized Pixel yet. Read the connection port again or press Ctrl+C to exit.")


def connect():
    print("BeaconDesk  /  Pixel receiver")
    found=wireless_pixel() if "--wireless" in sys.argv else phones()
    if not found:
        print("Waiting for an authorized Pixel. Unlock it and allow USB debugging for this PC.")
        while not found:
            time.sleep(3)
            found=phones()
    if len(found)>1:
        for i,(_,model) in enumerate(found):
            print(i+1,model)
        choice=int(input("Select Pixel number > "))-1
        if not 0<=choice<len(found):
            raise ValueError("Invalid selection")
    else:
        choice=0
    serial,model=found[choice]
    def run(*args):
        return android(*args, serial=serial)
    if int(run("shell","getprop","ro.build.version.sdk"))<31:
        raise RuntimeError("Android 12 or later is required.")
    print("Found",model)
    try:
        urlopen(url,timeout=3).close()
    except OSError:
        subprocess.Popen([sys.executable,"monitor.py","--headless"],cwd=folder.parent,
                         creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(15):
            time.sleep(1)
            try:
                urlopen(url,timeout=2).close()
                break
            except OSError:
                continue
        else:
            raise RuntimeError("Could not start BeaconDesk.")
    key=(Path(os.environ["LOCALAPPDATA"])/"BeaconDesk-dev"/"pixel.key").read_text().strip()
    if not re.fullmatch("[a-f0-9]{48}",key):
        raise RuntimeError("Restart BeaconDesk to initialize the receiver.")
    if "--install" in sys.argv:
        print("Installing the signed BeaconDesk receiver on",model)
        print(run("install","-r",str(folder/"BeaconDesk-Receiver.apk")))
    run("reverse","tcp:18770","tcp:18870")
    # Every app on the phone can reach a forwarded port. Only expose the UI when requested.
    if "--phone-dashboard" in sys.argv:
        run("reverse","tcp:18869","tcp:18869")
        print("Phone dashboard: "+url+"#live (while paired and connected)")
    # PairActivity accepts the key only from holders of android.permission.DUMP, such as adb's shell.
    run("shell","am","start","-n",package+"/.PairActivity","--es","sessionKey",key)
    print("Tap Start receiver on the Pixel and grant Nearby devices and precise Location.")
    print("The receiver can run in the background. Stop it from its notification.")
    import webbrowser
    webbrowser.open(url+"#pixel")


if __name__ == "__main__":
    try:
        connect()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print("Setup stopped.",error)
        sys.exit(1)
