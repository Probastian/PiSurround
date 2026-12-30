"""Voice: the sound of a USB microphone goes to Home Assistant, its answers come back. Nothing is recognised, recorded or logged here.

The web interface has no password, so everything about the microphone is strict: it is off until somebody at the device agrees, and its sound only
goes to whoever holds the token that was agreed to, never through the web interface. Switching off always works, at once. Concept: docs/voice.md."""
import array, asyncio, collections, hashlib, hmac, json, math, os, re, secrets, time
from pathlib import Path
from aiohttp import WSMsgType, web
from i18n import Err
from nowplaying import clean

ASOUND, SND = Path(os.environ.get("PISURROUND_ASOUND", "/proc/asound")), Path(os.environ.get("PISURROUND_SND", "/dev/snd"))
ARECORD = os.environ.get("PISURROUND_ARECORD", "arecord")
ANNOUNCE = os.environ.get("PISURROUND_ANNOUNCE_SOCKET", "/run/pisurround/announce.sock")
CARD = "0d8c:0102"               # our own sound card. Its only input belongs to the TV
CHUNK = 3200                     # 100 ms at 16 kHz, 16 bit, mono
BEFORE, AFTER = 5, 15            # chunks that are sent from before a sound, and after the last one
RATE = 48000 * 4                 # bytes a second towards announce.sock
LISTEN = 30                      # longest question in seconds. Then the gate counts again, whatever Home Assistant says
STATES = ("idle", "listening", "thinking", "speaking", "trouble")       # what Home Assistant reports. Until then: "off", and nothing is sent
EMPTY = {"on": False, "key": "", "mic": ""}                             # key: SHA-256 of the token, which itself isn't kept here

def digest(token): return hashlib.sha256(token.encode()).hexdigest()

def microphones():
    """USB microphones this service may open. It only owns those, see 71-pisurround-mic.rules; whatever it can't open isn't there."""
    try: text = (ASOUND/"cards").read_text(errors="replace")
    except OSError: return []
    out = []
    for n, id, driver, name in re.findall(r"^ *(\d+) \[(\S+) *\]: (\S+) - (.*)$", text, re.M):
        try: usb = (ASOUND/f"card{n}/usbid").read_text().strip()
        except OSError: usb = ""
        if usb == CARD or driver == "Loopback" or id == os.environ.get("CARD") or not re.fullmatch(r"[\w-]+", id): continue
        for p in sorted((ASOUND/f"card{n}").glob("pcm*c")):
            if os.access(SND/f"pcmC{n}D{p.name[3:-1]}c", os.R_OK): out.append({"id": id, "name": clean(name, 40) or id, "dev": int(p.name[3:-1])}); break
    return out

def loudness(chunk):
    """In dB below full scale. Every third sample is enough, and cheap microphones have an offset."""
    s = array.array("h", chunk)[::3]; m = sum(s) / len(s)
    return max(-90, 20 * math.log10(max(1e-9, sum(abs(x - m) for x in s) / len(s) / 32768)))

class Gate:
    """Holds silence back. Opens when something is clearly louder than the room has been lately."""
    def __init__(self): self.floor, self.left, self.before = -50, 0, collections.deque(maxlen=BEFORE)
    def feed(self, chunk, always=False):
        """What to send now: nothing, this chunk, or also those from just before."""
        db = loudness(chunk); loud = db > max(self.floor + 6, -65)
        self.floor = min(-30, self.floor + (.15 if db > self.floor else (db - self.floor) / 2))        # with loud music it stays open rather than missing somebody
        if loud: self.left = AFTER
        if not self.left and not always: self.before.append(chunk); return []
        self.left = max(0, self.left - 1); out = [*self.before, chunk]; self.before.clear(); return out

class Voice:
    def __init__(self, ctl, clock=time.monotonic):
        self.c, self.clock = ctl, clock; self.mics = []; self.ws = self.proc = self.out = self.peer = None; self.state = "off"; self.since = 0
        self.level = 0; self.sending = False; self.ducked = None; self.until = 0
    @property
    def cfg(self): return self.c.cfg["voice"]
    def load(self):
        """After reading the settings. Whatever looks odd means off."""
        v = self.c.cfg.get("voice"); ok = isinstance(v, dict) and isinstance(v.get("key"), str) and re.fullmatch("[0-9a-f]{64}", v["key"])
        self.c.cfg["voice"] = {"on": v.get("on") is True, "key": v["key"], "mic": v["mic"] if isinstance(v.get("mic"), str) else ""} if ok else dict(EMPTY)
    def mic(self): return next((m for m in self.mics if m["id"] == self.cfg["mic"]), self.mics[0] if self.mics else None)
    def public(self):
        """For everybody in the network, so without the key."""
        m = self.mic(); q = self.c.update.question
        return {"mics": [{"id": x["id"], "name": x["name"]} for x in self.mics], "mic": m and m["id"], "on": self.cfg["on"], "paired": bool(self.cfg["key"]), "connected": self.ws is not None, "peer": self.peer,
                "state": self.state, "confirm": q["code"] if q and q["what"] == "voice" else None}
    def live(self): return {"level": self.level, "sending": self.sending}

    # --- Who may listen ------------------------------------------------------
    def valid(self, token): return isinstance(token, str) and hmac.compare_digest(digest(token), self.cfg["key"] or "-" * 64)
    async def switch(self, on):
        """Only call with on=True once somebody at the device agreed."""
        self.cfg["on"] = bool(on and self.cfg["key"])
        if not self.cfg["on"]: self.hush()
        self.c.save(); await self.c.broadcast()
    async def web(self, d):
        op = d.get("op")
        if op == "pair":                                             # from Home Assistant. The token is good for nothing until it is confirmed
            if not self.mics: raise Err("voice.error.no_microphone")
            token = secrets.token_urlsafe(32)
            async def go():
                self.cfg["key"] = digest(token); await self.drop(); await self.switch(True); await self.c.engine.send("chime pair")
            return {"token": token, **await self.c.update.confirm("voice", go)}
        if op == "check": q = self.c.update.question; return {"valid": self.valid(d.get("token")), "asking": bool(q and q["what"] == "voice")}
        if op == "on":
            if not self.cfg["key"]: raise Err("voice.error.not_paired")
            return {} if self.cfg["on"] else await self.c.update.confirm("voice", lambda: self.switch(True))
        if op == "mic":
            if d.get("mic") not in [m["id"] for m in self.mics]: raise Err("error.value", field="mic")
            self.cfg["mic"] = d["mic"]; self.hush(); self.c.save(); await self.c.broadcast(); return {}
        if op not in ("off", "remove", "cancel"): raise Err("error.unknown", field="op")
        if op == "remove": self.cfg["key"] = ""
        if op != "cancel": await self.switch(False)
        await self.c.update.withdraw("voice")
        if op == "remove": await self.drop()
        return {}
    def hush(self):
        """The microphone is closed now, not after the next chunk."""
        self.sending = False; self.level = 0
        if self.proc and self.proc.returncode is None: self.proc.kill()
    async def drop(self):
        if self.ws is not None: ws, self.ws, self.peer = self.ws, None, None; self.hush(); await self.move("off"); await ws.close()

    # --- The connection to Home Assistant ----------------------------------------
    async def stream(self, req):
        """Microphone sound out, answers in. The token comes in a header, so that it doesn't end up in addresses."""
        t = req.headers.get("Authorization", "")
        if not t.startswith("Bearer ") or not self.valid(t[7:]): raise web.HTTPUnauthorized()
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=1 << 18); await ws.prepare(req); await self.drop()
        if not self.valid(t[7:]): await ws.close(); return ws          # taken back in the meantime
        self.ws, self.peer = ws, clean(req.remote, 60).removeprefix("::ffff:"); await self.move("off")
        try:
            async for m in ws:
                if m.type is WSMsgType.BINARY: await self.play(m.data)
                elif m.type is WSMsgType.TEXT:
                    d = json.loads(m.data)
                    if d.get("state") in STATES: await self.move(d["state"])
                    if d.get("said"): await self.said(); await self.move("off"); await ws.send_json({"played": True})
        except (ValueError, AttributeError, TypeError, ConnectionError): pass
        finally:
            self.close()
            if self.ws is ws: self.ws = self.peer = None; self.hush(); await self.move("off")
        return ws
    async def move(self, state):
        if state != self.state: self.state, self.since = state, self.clock(); self.sending = self.sending and state in ("idle", "listening"); self.c.front.menu.voice(state)
        await self.duck(); await self.c.broadcast()
    async def duck(self):
        """The music gets quieter while somebody speaks. The engine forgets it after 30 s, so it is repeated."""
        on = self.state in ("listening", "thinking"); now = self.clock()
        if on and (self.ducked is None or now - self.ducked > 20): self.ducked = now; await self.c.engine.send("duck 1")
        elif not on and self.ducked is not None: self.ducked = None; await self.c.engine.send("duck 0")
    async def play(self, data):
        """Part of an answer. A full engine makes this wait, and that slows Home Assistant down."""
        try:
            if not self.out: self.out = (await asyncio.wait_for(asyncio.open_unix_connection(ANNOUNCE), 2))[1]
            self.out.write(data); await asyncio.wait_for(self.out.drain(), 5); self.until = max(self.until, self.clock()) + len(data) / RATE
        except (OSError, asyncio.TimeoutError): self.close()
    def close(self):
        if self.out: self.out.close()
        self.out = None
    async def said(self):
        """Wait until the end was heard: what is still in the buffers, and the room."""
        self.close(); await asyncio.sleep(max(0, min(5, self.until - self.clock())) + .3)

    # --- The microphone --------------------------------------------------------
    def wanted(self): return self.cfg["on"] and self.ws is not None and bool(self.mics)          # an open connection counts as False in aiohttp
    async def scan(self):
        m = microphones()
        if m != self.mics: self.mics = m; await self.c.broadcast()
    async def run(self):
        try:
            while True:
                await self.scan()
                if self.wanted(): await self.capture()
                await asyncio.sleep(1)
        finally: self.hush()
    async def capture(self):
        m = self.mic(); gate = Gate()
        try: p = self.proc = await asyncio.create_subprocess_exec(ARECORD, "-q", "-D", f"plughw:CARD={m['id']},DEV={m['dev']}", "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw", "--buffer-time=500000", "--period-time=50000", stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        except OSError: return
        try:
            while self.wanted() and self.mic() == m: await self.hear(gate, await asyncio.wait_for(p.stdout.readexactly(CHUNK), 5))
        except (asyncio.IncompleteReadError, asyncio.TimeoutError): pass          # unplugged, or switched off
        finally: self.hush(); self.proc = None; await p.wait()
    async def hear(self, gate, chunk):
        self.level = round(max(0, min(10, (loudness(chunk) + 65) / 4.5))); await self.duck()
        if self.state not in ("idle", "listening"): self.sending = False; gate.feed(chunk); return          # nobody would listen, or it would hear itself
        out = gate.feed(chunk, self.state == "listening" and self.clock() - self.since < LISTEN); self.sending = bool(out)
        for c in out:
            if not self.wanted(): return
            try: await asyncio.wait_for(self.ws.send_bytes(c), 2)
            except (OSError, RuntimeError, asyncio.TimeoutError): await self.drop(); return
