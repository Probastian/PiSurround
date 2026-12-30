"""One volume for the phone and the device. AirPlay and Spotify play at full level, only the engine makes it quieter.

A phone reports where its slider is, 0 to 100. As long as both agree, the device simply follows. If they don't, because somebody just connected or
turned the knob and the phone wouldn't listen, what counts is how far the slider moves and not where it is: up never further than the finger moved,
down in proportion, so both arrive at 0 together. That way nothing jumps, and connecting never makes the device louder.

Changes at the device are passed on to the phone, except while somebody is moving its slider. What the players can do: docs/spotify.md, docs/airplay.md."""
import asyncio, math, os, time

START = 2                        # seconds after connecting in which a phone may bring a volume of its own along: louder doesn't count
ECHO = 2                         # for so long, a report may be the answer to what the phone was told
REST = .8                        # the slider has to rest for so long before the phone is told anything

def merge(have, was, now):
    """Volume of the device after the slider moved from was to now."""
    if now > was: return min(100, have + (now - was) * min(1, (100 - have) / (100 - was)))
    return have * now / was if now < was else have
def from_db(db): return 0 if db <= -30 else min(100, (db + 30) / .3)       # AirPlay: -30 to 0, and -144 for mute. Linear on the slider
def to_db(v): return max(-30, min(0, v * .3 - 30))

class Link:
    """What both players have in common. kind: source of the engine, tol: so far apart still counts as equal, blind: works without knowing the slider,
    guess: what is reported right after connecting may be left over from last time. Then the louder value counts as the position, so that a mistake can only make the device quieter."""
    kind = ""; tol = .5; blind = guess = False
    def __init__(self, ctl, clock=time.monotonic):
        self.c, self.clock = ctl, clock; self.live = self.deaf = False; self.at = self.exact = self.settled = self.new = None; self.begun = self.hold = 0
        self.sent = []; self.task = self.job = None; self.marks = {}
    def level(self): return 0 if self.c.cfg["mute"] else self.c.cfg["volume"]
    def playing(self): return self.kind in self.c.select.playing()
    def heard(self): return self.c.online and self.c.status.get("source") == self.kind
    def begin(self):
        """Somebody connects: the volume of the device counts."""
        self.live = True; self.deaf = False; self.at = self.settled = self.new = None; self.sent = []; self.begun = self.clock(); self.hold = 0; self.step()
    def end(self): self.live = False; self.new = None; self.marks = {}

    # --- Phone -> device ---------------------------------------------------
    def fresh(self): return [s for s in self.sent if self.clock() - s[2] < ECHO]
    def ours(self, v):
        """Is this only the answer to what the phone was told? Older answers are then out of date too."""
        self.sent = self.fresh()
        for i, (lo, hi, _) in enumerate(self.sent):
            if lo <= v <= hi: del self.sent[:i + 1]; return True
        return False
    def report(self, v):
        if not self.live or not math.isfinite(v): return
        v = max(0, min(100, v)); self.hold = max(self.hold, self.clock() + REST)
        if self.at is None: self.at = v; self.step(); return
        if self.guess and self.clock() - self.begun < START: self.at = max(self.at, v); return
        self.new = v
        if not self.job: self.job = asyncio.ensure_future(self.follow())
    async def follow(self):
        """The first change at once, then at most a dozen a second."""
        try:
            while self.new is not None: v, self.new = self.new, None; await self.take(v); await asyncio.sleep(.08)
        finally: self.job = None; self.step()
    async def take(self, v):
        was, self.at = self.at, v; have = self.level(); early = self.clock() - self.begun < START
        if was is None or v == was: return
        self.settled = None
        if not self.heard() or early and v > was: return                # the phone is told again instead
        new = merge(self.exact if self.exact is not None and round(self.exact) == have else have, was, v); self.exact = new; new = round(new)       # many small steps add up
        if v == 0: d = {} if self.c.cfg["mute"] else {"mute": True}
        else: d = {} if new == round(have) else {"volume": new, "mute": False}
        if d: await self.c.patch(d)

    # --- Device -> phone ---------------------------------------------------
    def due(self):
        if not self.live or self.deaf or self.new is not None: return False
        v = self.level(); self.settled = v if v == self.settled else None
        return self.blind if self.at is None else abs(v - self.at) > self.tol and self.settled is None
    def step(self):
        """After every change and every status of the engine."""
        self.measure()
        if self.due() and not self.task: self.task = asyncio.ensure_future(self.sync())
    async def sync(self):
        try:
            while self.due():
                if (w := self.hold - self.clock()) > 0: await asyncio.sleep(w)
                else: await self.tell(self.level())
        finally: self.task = None
    async def tell(self, v): raise NotImplementedError

    # --- How long does connecting take? One line in the log, without names ------
    def mark(self, k):
        if k == "start" and (self.marks or self.playing()): return
        if k == "start" or self.marks: self.marks.setdefault(k, self.clock())
    def busy(self): return bool(self.marks)
    def measure(self):
        if not self.marks: return
        t = self.clock() - self.marks["start"]
        if self.heard() and self.playing(): d = self.marks.get("data"); print(f"{self.kind}: heard {t:.1f} s after connecting" + (f", first data after {d - self.marks['start']:.1f} s" if d else "")); self.marks = {}
        elif t > 30: self.marks = {}

class SpotifyLink(Link):
    """Soloist with --volume-passthrough: it only reports the volume, and passes ours on to the app."""
    kind = "spotify"; blind = True
    def __init__(self, ctl, *a): super().__init__(ctl, *a); self.ws = None; self.active = False
    def opened(self, ws): self.ws = ws; self.active = False; self.begin()
    def closed(self): self.ws = None; self.active = False; self.end()
    def due(self): return super().due() and (self.active or self.at is None)         # nobody connected: no need to tell Spotify about every turn of the knob
    def event(self, m):
        if isinstance(a := m.get("is_active"), bool) and a != self.active:
            self.active = a; self.marks = {}
            if a: self.begin()
        if self.active and m.get("status") in ("playing", "buffering"):
            if self.clock() - self.begun < 30: self.mark("start")
            if m["status"] == "playing": self.mark("data")
        if m.get("type") == "volume_changed" and isinstance(v := m.get("volume"), (int, float)) and not isinstance(v, bool) and not self.ours(v): self.report(v)
    def begin(self): super().begin(); self.marks = {}
    async def tell(self, v):
        v = round(v); self.sent = [*self.fresh(), (v, v, self.clock())]; self.at = v; self.hold = self.clock() + .15
        try: await self.ws.send_json({"type": "command", "command": "set_volume", "volume": v})
        except (OSError, RuntimeError, AttributeError): self.hold = self.clock() + 2          # the connection is about to end, begin() starts over

class AirplayLink(Link):
    """Reports come as "pvol" with the titles. The way back is the phone's remote control: Shairport Sync offers it on D-Bus and passes it on.
    Macs and older iPhones take a volume. iOS 27 says yes and does nothing, but it still knows "louder" and "quieter". So every command has to be
    answered by a report before the next one follows (the first answer also says where the slider really is), and whoever doesn't answer is left alone until the next connection."""
    kind = "airplay"; guess = True; tol = 3.2                                  # an iPhone has 16 steps
    WAIT = .7
    def __init__(self, ctl, *a): super().__init__(ctl, *a); self.steps = self.found = self.sure = self.waiting = False; self.fails = 0; self.answer = asyncio.Event()
    def event(self, code, data):
        if code in (b"acre", b"pbeg"): fresh = code == b"acre" or not self.live; self.begin(); fresh and self.mark("start")
        elif code == b"pffr": self.mark("data")
        elif code == b"pend": self.end()
        elif code == b"pvol":
            v = from_db(float(data.split(b",")[0]))
            if self.ours(v) or self.waiting and not self.sure: self.at = v; self.sure = True; self.fails = 0; self.answer.set()
            else: self.report(v)
    def begin(self): self.steps = self.found = self.sure = False; self.fails = 0; super().begin()
    async def bus(self, verb, *args):
        """Fixed commands without a shell, like bluetooth.py. -> what it says, "" if it fails."""
        try:
            p = await asyncio.create_subprocess_exec(os.environ.get("PISURROUND_BUSCTL", "busctl"), *os.environ.get("PISURROUND_BUS", "--system").split(), "--timeout=2", "--", verb, "org.gnome.ShairportSync",
                "/org/gnome/ShairportSync", "org.gnome.ShairportSync.RemoteControl", *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        except OSError: return ""
        try: return (await asyncio.wait_for(p.communicate(), 4))[0].decode()
        except asyncio.TimeoutError: p.kill(); await p.wait(); return ""
    async def reachable(self): return "true" in await self.bus("get-property", "Available")
    async def call(self, method, *args): await self.bus("call", method, *args)
    async def ask(self, lo, hi, *command):
        self.answer.clear(); self.sent.append((lo, hi, self.clock())); self.waiting = True; await self.call(*command)
        try: await asyncio.wait_for(self.answer.wait(), self.WAIT); return True
        except asyncio.TimeoutError: return False
        finally: self.waiting = False
    async def tell(self, v):
        if not self.found:                                                                           # right after connecting, Shairport Sync still looks for the way back
            self.found = await self.reachable()
            if not self.found: self.hold = max(self.hold, self.clock() + .5); self.deaf = self.clock() - self.begun > 20; return
        if not self.steps and await self.ask(v - self.tol, v + self.tol, "SetAirplayVolume", "d", f"{to_db(v):.2f}"): return
        if not self.due() or self.hold > self.clock(): return                                        # something else happened in the meantime
        at = self.at; up = v > at
        if await self.ask(*((at + .1, at + 7) if up else (at - 7, at - .1)), "VolumeUp" if up else "VolumeDown"):
            self.steps = True
            if (v > self.at) != up: self.settled = v                                                 # one step further would be too far
        else: self.fails += 1; self.deaf = self.fails >= 3; self.hold = self.clock() + self.fails

class Volumes:
    def __init__(self, ctl): self.airplay, self.spotify = AirplayLink(ctl), SpotifyLink(ctl)
    def step(self): self.airplay.step(); self.spotify.step()
    def busy(self): return self.airplay.busy() or self.spotify.busy()
