"""Which source is heard: the list of sources, automatic switching, and holding a source that somebody picked by hand.

The engine knows five sources (KINDS) and an automatic mode of its own, which is fast and doesn't need this service. Here is only decided
when it may use it. A hold is known to the engine, too: it ends it by itself as soon as something else starts, and says so in its status ("broke").
To everybody else, "auto" is not a source but the setting "auto_source"."""
import math, random, re, time
from nowplaying import clean

KINDS = ("tv", "airplay", "spotify", "bluetooth", "media") # what the engine knows, and what a level belongs to. media: whatever Home Assistant plays here
RETURN = (1, 120)                                          # limits of "auto_return" in minutes
STEPS = (1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120)      # what display and web interface offer

def kind_of(id):
    """Id of a source -> source of the engine. Every connected Bluetooth device (bt_...) is heard through the one Bluetooth input."""
    return "bluetooth" if id.startswith("bt_") else id

def labels(sources, fixed):
    """{id: label}. fixed(kind) names the built-in sources. Names of devices come from other people, so none may look like another source."""
    names = {s["id"]: clean(s["name"], 40) or fixed(s["kind"]) for s in sources}; own = [s["id"] for s in sources if s["name"] is None]
    taken = ["auto", *(fixed(k).casefold() for k in KINDS), *(n.casefold() for i, n in names.items() if i not in own)]; out = {i: fixed(i) for i in own}
    for i, n in names.items():
        if i in own: continue
        tries = [*([n] if taken.count(n.casefold()) == 1 else []), f"{n} ({i[-4:]})", f"{n} ({i[3:]})", i]
        out[i] = next(x for x in tries if x not in out.values())
    return {s["id"]: out[s["id"]] for s in sources}

class Sources:
    def __init__(self, ctl, clock=time.monotonic):
        self.c, self.clock = ctl, clock
        self.devices = None                                # see set_devices()
        self.held = False; self.last = 0                   # picked by hand while switching is automatic; when it was picked or last played
        self.number = random.randrange(1, 1 << 30); self.since = 0; self.moved = False          # of the hold, so that an old status can't end a new one; when it began; it ended between two steps
        self.used = False                                  # media is on the list once Home Assistant has played something, or picked it, which it may do before the first sound
        self.missing = None                                # with automatic off: the Bluetooth device somebody chose, while it isn't connected

    # --- The list --------------------------------------------------------
    async def set_devices(self, devices):
        """SEAM for Bluetooth. A list of {"id": "bt_" + 12 hex digits, "name": str, "active": bool} takes the place of the entry "bluetooth".
        With "near": True it is only in range and gets connected when it is picked. As long as all are like that, "bluetooth" stays on the list.
        None = nobody is connected, or devices aren't told apart: there is just that one entry. [] = no Bluetooth at all."""
        self.devices = devices; moved = self.step()
        if moved: await self.c.push(save=False)
        else: await self.c.broadcast(False)
    def list(self):
        play = self.playing(); one = lambda k: {"id": k, "kind": k, "name": None, "active": k in play}
        bt = [one("bluetooth")] if self.devices is None else [{"id": d["id"], "kind": "bluetooth", "name": d["name"], "active": bool(d["active"])} for d in self.devices]
        if self.devices and len(self.absent()) == len(self.devices): bt.append({**one("bluetooth"), "active": False})
        return [*(one(k) for k in KINDS[:3] if k != "spotify" or not self.no_spotify()), *bt, *([one("media")] if self.used or "media" in play else [])]
    def no_spotify(self): s = self.c.spotify.state; return bool(s) and not s["set"]          # there is a loader, but nobody has set it up
    def absent(self): return {d["id"] for d in self.devices or () if d.get("near")}
    def ids(self): return [s["id"] for s in self.list()]
    def active(self, id): return any(s["active"] for s in self.list() if s["id"] == id)
    def playing(self):
        """Sources of the engine with a signal, also those that aren't heard. Without an engine nothing plays."""
        s = self.c.status
        return s.get("playing", [s.get("source")] if s.get("active") else []) if self.c.online else []
    def of_kind(self, kind):
        """The entry of this kind: the selected one, else one that plays, else the first that is connected. None if there is none."""
        l = [s for s in self.list() if s["kind"] == kind]; now = self.c.cfg["source"]; absent = self.absent()
        return max(l, key=lambda s: (s["active"], s["id"] == now, s["id"] not in absent))["id"] if l else None
    def heard(self):
        """The engine knows only one Bluetooth input. Which device is on it is known in bluetooth.py."""
        kind = self.c.status.get("source", "tv"); r = self.c.bt.routed
        return r if kind == "bluetooth" and r in self.ids() else self.of_kind(kind) or "tv"
    def heard_device(self): r = self.c.bt.routed; return r if r in self.ids() else self.of_kind("bluetooth")
    def wanted(self):
        """The source somebody chose. None if switching is automatic."""
        return self.c.cfg["source"] if self.held or not self.c.cfg["auto_source"] else None

    # --- A chosen device that isn't connected --------------------------------
    def load(self):
        """After reading the settings. No Bluetooth device is connected yet."""
        c = self.c.cfg; s = c["source"]
        if s == "media" and not c["auto_source"]: self.used = True
        if s in self.ids(): return
        if not c["auto_source"] and isinstance(s, str) and re.fullmatch("bt_[0-9a-f]{12}", s): self.missing = s
        c["source"] = "tv"
    def stored(self): return {**self.c.cfg, "source": self.missing} if self.missing else self.c.cfg
    def back(self):
        """The missing device is chosen again once it plays, not just because somebody comes home with it."""
        s = next((s["id"] for s in self.list() if self.missing in (s["id"], s["kind"]) and s["active"]), None)
        if s: self.c.cfg["source"] = s; self.missing = None; self.c.save()

    # --- Automatic or held -----------------------------------------------
    def picked(self): self.missing = None; self.held = self.c.cfg["auto_source"]; self.last = self.since = self.clock(); self.number += 1; self.used |= self.c.cfg["source"] == "media"
    def release(self): self.missing = None; self.held = False; self.follow()
    def overtaken(self):
        """Something else started, and the engine can't know: another phone."""
        self.held = False; self.moved = True
    def follow(self):
        """While switching is automatic, "source" is whatever is heard, so that it is right when somebody turns that off."""
        c = self.c.cfg
        if c["auto_source"] and not self.held: c["source"] = self.heard()
    def left(self):
        """Seconds until a held source is released. None while it plays, or if none is held."""
        if not self.held or self.active(self.c.cfg["source"]): return None
        return max(0, math.ceil(self.last + self.c.cfg["auto_return"] * 60 - self.clock()))
    def step(self):
        """After every status of the engine. True if the selection changed."""
        c = self.c.cfg; was = (c["source"], self.held); moved, self.moved = self.moved, False; s = self.c.status
        if self.c.online and "media" in (s.get("source"), *s.get("playing", ())): self.used = True
        if self.held and self.c.online and s.get("broke") == self.number: self.held = False           # something else started, and it is heard already
        if self.held and self.active(c["source"]): self.last = self.clock()
        if c["source"] == "bluetooth" and "bluetooth" not in self.ids() and (new := self.heard_device()):
            c["source"] = new; self.last = self.clock()                 # somebody picked Bluetooth, and here is the phone
            if not c["auto_source"]: self.c.save()
        elif c["source"] not in self.ids():
            self.held = False
            if not c["auto_source"]: self.missing = c["source"] if kind_of(c["source"]) == "bluetooth" else None; c["source"] = "tv"; self.c.save()
        elif self.left() == 0: self.held = False
        if self.missing: self.back()
        self.follow(); return moved or was != (c["source"], self.held)
    def command(self, start=False):
        """For the engine. When it starts, Bluetooth devices aren't connected yet."""
        c = self.c.cfg
        if c["auto_source"] and (start or not self.held): return "auto"
        return "tv" if start and c["source"].startswith("bt_") else kind_of(c["source"]) + (f" hold {self.number}" if self.held else "")
    def status(self):
        """Status of the engine as everybody else sees it: with ids from the list, and without its automatic mode."""
        s = {k: v for k, v in self.c.status.items() if k not in ("auto", "playing", "broke")}
        return {**s, "source": self.heard(), "held": self.held, "return_in": self.left()}
