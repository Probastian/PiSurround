#!/usr/bin/env python3
"""Stands in for busctl and knows a few phones, for looking at the web interface. Keeps its state in the folder PISURROUND_FAKE_BLUEZ, where the
control service also leaves its request to open pairing. Knows only the calls that control/bluetooth.py makes."""
import json, os, sys, time
from pathlib import Path
T = Path(os.environ["PISURROUND_FAKE_BLUEZ"]); F = T/"bluez.json"; HCI = "/org/bluez/hci0"
v = lambda x: {"type": "v", "data": x}
def dev(mac, name, icon, on=False, plays=False): return {"mac": mac, "name": name, "icon": icon, "on": on, "plays": plays}
s = json.loads(F.read_text()) if F.exists() else {"open": 0, "devices": [dev("A4:83:E7:10:20:31", "Lisa's iPhone", "phone", True, True), dev("5C:17:CF:44:55:66", "Pixel 9", "phone", True, True), dev("F0:18:98:0A:0B:0C", "A laptop with a really rather long name", "computer")]}
before = F.read_text() if F.exists() else ""; a = sys.argv[sys.argv.index("call") + 2:]; path, method = a[0], a[2]
if (T/"pair").exists(): (T/"pair").unlink(); s["open"] = time.time() + 120
of = lambda p: next((d for d in s["devices"] if p.startswith(f"{HCI}/dev_{d['mac'].replace(':', '_')}")), None)
if method == "GetManagedObjects":
    o = {HCI: {"org.bluez.Adapter1": {"Alias": v("PiSurround"), "Discoverable": v(s["open"] > time.time()), "Pairable": v(s["open"] > time.time())}}}
    for d in s["devices"]:
        p = f"{HCI}/dev_{d['mac'].replace(':', '_')}"; o[p] = {"org.bluez.Device1": {"Alias": v(d["name"]), "Icon": v(d["icon"]), "Paired": v(True), "Connected": v(d["on"]), "UUIDs": v(["0000110a-0000-1000-8000-00805f9b34fb"])}}
        if d["on"]: o[p + "/fd0"] = {"org.bluez.MediaTransport1": {"State": v("active" if d["plays"] else "idle")}}
    print(json.dumps({"type": "a{oa{sa{sv}}}", "data": [o]}))
elif method == "RemoveDevice": s["devices"].remove(of(a[4]))
elif method in ("Connect", "Disconnect"): time.sleep(.6); d = of(path); d["on"] = method == "Connect"; d["plays"] = False
if json.dumps(s) != before: t = T/f"bluez.{os.getpid()}"; t.write_text(json.dumps(s)); os.replace(t, F)
