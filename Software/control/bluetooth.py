"""Bluetooth: which devices are paired and connected, and which one of them is heard. See docs/bluetooth.md.

Everything is asked from BlueZ with busctl. Several devices may be connected, each one is a source of its own ("bt_" and its address). Only one is
passed on: its address goes into a file, and tools/pisurround-bluetooth runs one player for exactly this address.
Pairing isn't possible from here. It is opened at the device; over the network only in debug mode, see debug.py."""
import asyncio, json, os, re, time
from pathlib import Path
import debug
from i18n import Err, t
from nowplaying import clean

REQUESTS = Path(os.environ.get("PISURROUND_REQUESTS", "/run/pisurround-control"))
WINDOW = 125                     # pairing closes after two minutes, see tools/pisurround-pair
GAP = 2                          # a pause this short, between two tracks, isn't a stop
SETTLE = 3                       # "next source" on the remote control may just pass by on Bluetooth
SWITCH = .5                      # until the player has changed over
SURE = 5                         # after so many seconds, sound without a player (a game) counts as music. A notification is shorter
FRESH = SURE + 3                 # only a start this recent makes the engine switch to Bluetooth
PAUSE = 5                        # after a longer one the engine notices the new start by itself (3 s, plus some time until it is seen here)
PATH = re.compile(r"/org/bluez/hci\d+/dev_((?:[0-9A-F]{2}_){5}[0-9A-F]{2})")
SOURCE = "0000110a-0000-1000-8000-00805f9b34fb"          # "I can send music"
ICONS = {"phone": "phone", "computer": "laptop", "multimedia-player": "music", "video-display": "tv"}
OPS = {"connect": ("org.bluez.Device1", "Connect"), "disconnect": ("org.bluez.Device1", "Disconnect"), "forget": ("org.bluez.Adapter1", "RemoveDevice")}

def parse(reply):
    """Reply of GetManagedObjects -> (own name or "" without an adapter, is pairing open?, {id: paired device}). Names come from other people's phones."""
    objects = json.loads(reply)["data"][0]; value = lambda o, k, d=None: o.get(k, {}).get("data", d); found = {}; there = ""; is_open = False
    for path, o in objects.items():
        if a := o.get("org.bluez.Adapter1"): there = clean(value(a, "Alias"), 40) or "PiSurround"; is_open |= bool(value(a, "Discoverable") and value(a, "Pairable"))
        d, m = o.get("org.bluez.Device1"), PATH.fullmatch(path)
        if not d or not m or not value(d, "Paired"): continue
        mac = m[1].replace("_", ":"); i = "bt_" + mac.replace(":", "").lower(); on = bool(value(d, "Connected"))
        if i in found and not on: continue                       # paired with two adapters: the connected one counts
        below = [x for p, x in objects.items() if p.startswith(path + "/")]; sound = [x["org.bluez.MediaTransport1"] for x in below if "org.bluez.MediaTransport1" in x]
        player = next((p for p, x in objects.items() if p.startswith(path + "/") and "org.bluez.MediaPlayer1" in x), None)
        found[i] = {"id": i, "mac": mac, "path": path, "name": clean(value(d, "Alias"), 40) or "Bluetooth", "icon": ICONS.get(value(d, "Icon"), "bluetooth"), "connected": on, "audio": bool(sound) or SOURCE in (value(d, "UUIDs") or []),
                    "playing": on and any(value(x, "State") in ("active", "pending") for x in sound), "player": player, "music": bool(player) and value(objects[player]["org.bluez.MediaPlayer1"], "Status") == "playing"}
    names = [d["name"].casefold() for d in found.values()]
    for d in found.values():
        if names.count(d["name"].casefold()) > 1: d["name"] += f" ({d['mac'][-5:]})"
    return there, is_open, dict(sorted(found.items(), key=lambda x: (x[1]["name"].casefold(), x[0])))

class Bluetooth:
    def __init__(self, ctl, clock=time.monotonic):
        self.c, self.clock = ctl, clock; self.there = ""; self.open = False; self.devices = {}; self.busy = {}; self.jobs = set(); self.lock = asyncio.Lock()
        self.routed = None; self.written = None                          # passed on right now, what the file says
        self.sound = -99                                                 # when the routed one was playing last
        self.began, self.last = {}, {}                                   # id -> since when it plays, and when that was seen last
        self.reply, self.asked = None, -99; self.note = None; self.seen = None; self.complained = False

    # --- What the other parts need: every connected device is a source ----
    def sources(self):
        return [{"id": i, "name": self.devices[i]["name"], "active": i in self.began} for i in self.connected()]
    def current(self):
        """The device you are hearing, or None while another source plays."""
        return self.routed if self.c.status.get("source") == "bluetooth" else None

    # --- Which one is heard? ----------------------------------------------
    def connected(self): return [i for i, d in self.devices.items() if d["connected"] and d["audio"]]
    def sure(self, i): return self.devices[i]["music"] or self.last[i] - self.began[i] >= SURE
    def pick(self):
        on = self.connected(); r = self.routed; w = self.c.select.wanted()
        if w in on: return w
        live = [i for i in on if i in self.began]
        if r in live: live = [i for i in live if i == r or self.began[i] > self.began[r] and self.sure(i)]       # a notification sound must not take over
        if live: return max(live, key=lambda i: (self.began[i], i == r, i))
        return r if r in on else on[0] if on else None
    def route(self):
        """After every change at the devices, and from Control.push() after every change of the source."""
        old, self.routed = self.routed, self.pick(); new = self.routed
        if new and self.written != self.devices[new]["mac"]: self.write(self.devices[new]["mac"])                  # if nobody is connected, the last one may come back
        if old == new: return
        self.c.now.tracks.pop("bluetooth", None)
        now = self.clock()
        if old and new in self.began and now - self.began[new] <= FRESH and now - self.sound <= PAUSE: self.later(self.started())
        if new and old in self.connected() and old in self.began: self.later(self.pause(self.devices[old]))        # like headphones do. It is silent already
    def write(self, mac):
        try: f = REQUESTS / "bluetooth.tmp"; f.write_text(mac); os.replace(f, REQUESTS / "bluetooth"); self.written = mac
        except OSError as e:
            if not self.complained: self.complained = True; print("Bluetooth: can't switch between devices:", e.strerror)
    async def pause(self, d):
        if d["player"]: await self.call(d["player"], "org.bluez.MediaPlayer1", "Pause")

    # --- BlueZ ------------------------------------------------------------
    async def call(self, path, interface, method, *args, timeout=3):
        """Fixed commands without a shell. -> reply, None if refused. Without busctl (not a Pi) FileNotFoundError."""
        p = await asyncio.create_subprocess_exec(os.environ.get("PISURROUND_BUSCTL", "busctl"), *os.environ.get("PISURROUND_BUS", "--system").split(), "--json=short", f"--timeout={timeout}", "call", "org.bluez",
            path, interface, method, *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try: out, _ = await asyncio.wait_for(p.communicate(), timeout + 3)
        except asyncio.TimeoutError: p.kill(); await p.wait(); return None
        return out if p.returncode == 0 else None
    async def objects(self, age=0):
        """Everything BlueZ knows. age: an answer that old is good enough."""
        if self.clock() - self.asked >= age: self.reply = await self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"); self.asked = self.clock()
        return self.reply
    async def tick(self):
        async with self.lock:
            r = await self.objects()
            try: self.take(*(parse(r) if r else ("", False, {})))
            except (ValueError, KeyError, IndexError, AttributeError, TypeError): return
        await self.announce()
    def take(self, there, is_open, devices):
        now = self.clock(); new = [d for i, d in devices.items() if i not in self.devices]; was, self.open = self.open, is_open; self.there, self.devices = there, devices; on = self.connected()
        for i in on:
            if devices[i]["playing"]: self.began.setdefault(i, now); self.last[i] = now
        for i in list(self.began):
            if i not in on or now - self.last[i] > GAP: del self.began[i], self.last[i]
        self.route(); self.display(was, new)
        if self.routed in self.began: self.sound = self.last[self.routed]
    async def started(self):
        """The engine hears one unbroken Bluetooth input when one phone takes over from another. If TV started in between, it has to be told."""
        await asyncio.sleep(SWITCH); await self.c.engine.send("started bluetooth")
    def display(self, was, new):
        """Whoever stands at the device sees that pairing is open, and how it ended."""
        m = self.c.front.menu
        if self.open and not was and m.view != "confirm": self.note = m.note = (t("note.pair"), t("note.pair_text")); m.stack = []; m.wake("note", WINDOW)
        elif was and not self.open and m.view == "note" and m.note == self.note:
            if new: m.note = (t("note.paired"), new[0]["name"]); m.wake("note", 8)
            else: m.sleep()
    async def announce(self):
        now = [self.public(), self.sources() or (None if self.there else []), self.routed]; was, self.seen = self.seen or [None] * 3, now
        if now[1:] != was[1:]: await self.c.select.set_devices(now[1])
        if now[0] != was[0]: await self.c.broadcast()
    def later(self, job): k = asyncio.ensure_future(job); self.jobs.add(k); k.add_done_callback(self.jobs.discard)
    async def run(self):
        while True:
            try: await self.tick()
            except FileNotFoundError: return await asyncio.Event().wait()
            except OSError as e: print("Bluetooth:", e.strerror)
            await asyncio.sleep(1 if self.open or self.connected() or self.there and self.c.clients else 3)

    # --- Bluetooth is picked, but nobody is connected ----------------------
    def invite(self):
        """Opens pairing. Only for somebody at the device, or in debug mode: the callers check that. -> has it been asked for?"""
        if self.c.cfg["source"] != "bluetooth" or not self.there or self.open: return False
        self.c.front.menu.request("pair"); return True
    async def invite_later(self): await asyncio.sleep(SETTLE); self.invite()

    # --- The page ---------------------------------------------------------
    def state(self, i):
        d = self.devices[i]
        return "busy" if i in self.busy else "off" if not d["connected"] else "connected" if i not in self.began else "playing" if i == self.current() else "silent"
    def public(self):
        return {"name": self.there, "open": self.open, "debug": debug.on(), "devices": [{"id": i, "name": d["name"], "icon": d["icon"], "state": self.state(i)} for i, d in self.devices.items()]} if self.there else None
    async def web(self, d):
        """The web interface has no password. So it can tidy up what was paired at the device, but never let anybody new in."""
        op, i = d.get("op"), d.get("id")
        if op == "pair":
            if not debug.on(): raise Err("bluetooth.error.device_only")
            if not self.there: raise Err("bluetooth.error.failed")
            try: (REQUESTS / "pair").touch()
            except OSError: raise Err("bluetooth.error.failed")
            return
        if op not in OPS: raise Err("error.unknown", field="op")
        if not isinstance(i, str) or i not in self.devices: raise Err("bluetooth.error.gone")
        if i in self.busy: raise Err("bluetooth.error.failed")
        x = self.devices[i]; self.busy[i] = op
        try:
            await self.announce(); path, args = (x["path"].rsplit("/", 1)[0], ("o", x["path"])) if op == "forget" else (x["path"], ())
            ok = await self.call(path, *OPS[op], *args, timeout=25) is not None
        finally: del self.busy[i]
        if ok and op == "forget" and self.written == x["mac"]: self.write("")
        await self.tick()
        if not ok: raise Err("bluetooth.error.connect" if op == "connect" else "bluetooth.error.failed")
