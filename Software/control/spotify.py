"""Spotify: the key somebody typed in on its way to the loader (image/pisurround-soloist), and titles and covers from Soloist, Spotify's own player.
Without the loader (not our image), state stays None and the web interface shows nothing of it. Concept: docs/spotify.md."""
import asyncio, json, os, re, time
import aiohttp
import covers
from i18n import Err
from netclient import Net

SOCKET = os.environ.get("PISURROUND_SOLOIST_SOCKET", "/run/pisurround-soloist/soloist.sock")
PLAYER = os.environ.get("PISURROUND_SOLOIST_WS", "ws://127.0.0.1:9733")
QUIET = 600                      # a new build starts after so much silence

def name(e): return ((e or {}).get("decorations") or {}).get("identity", {}).get("name") or ""
def track(m):
    """Event playback_state -> track or None. What Soloist says is treated like anything else from the network."""
    if not m.get("is_active", True) or m.get("status") not in ("playing", "paused", "buffering"): return None
    i = m.get("item") or {}; d = i.get("decorations") or {}; parent = name((d.get("parent") or {}).get("entity")); by = [name(c.get("entity")) for c in (d.get("creators") or [])[:8]]
    return {"title": name(i), "artist": ", ".join(x for x in by if x) or (parent if i.get("entity_type") == "episode" else ""), "album": parent}
def cover(m):
    """Address of the biggest cover, or None. Which addresses are allowed is up to covers.load."""
    d = (m.get("item") or {}).get("decorations") or {}; own = lambda d: (d.get("visual_identity") or {}).get("cover")
    l = {c.get("size"): c.get("url") for c in (own(d) or own(((d.get("parent") or {}).get("entity") or {}).get("decorations") or {}) or [])[:8]}
    return next((l[s] for s in ("xlarge", "large", "default", "small") if l.get(s)), None)

class Spotify(Net):
    prefix = "spotify.error."
    def __init__(self, ctl, path=SOCKET, player=PLAYER, clock=time.monotonic): super().__init__(ctl, path); self.player, self.clock = player, clock; self.up = self.linked = self.playing = False; self.sound = clock(); self.art = (None, None); self.job = None
    def hello(self): pass
    def changed(self, old): pass
    def public(self):
        if not self.state: return None
        q = self.c.update.question; return {**self.state, "up": self.up, "linked": self.linked, "confirm": q["code"] if q and q["what"] == "spotify" else None}
    async def web(self, d):
        """The web interface has no password. Setting this up loads a program nobody can check, so somebody at the device has to agree. Removing it is always fine."""
        op = d.get("op")
        if not self.state: raise Err("spotify.error.unreachable")
        if op == "setup":
            k = d.get("key"); k = k.strip() if isinstance(k, str) else ""
            if not re.fullmatch(r"[!-~]{8,4096}", k): raise Err("spotify.error.invalid")
            async def go(): await self.request("setup", key=k)
            return await self.c.update.confirm("spotify", go)
        if op == "cancel": await self.c.update.withdraw("spotify"); return {}
        if op not in ("remove", "update"): raise Err("error.unknown", field="op")
        if op == "remove": await self.c.update.withdraw("spotify")
        await self.request(op); return {}

    # --- The player ---------------------------------------------------------
    async def event(self, m):
        self.c.volume.spotify.event(m)
        if m.get("type") == "auth_state": self.linked = m.get("logged_in") is True; await self.c.broadcast()
        elif m.get("type") == "playback_state": self.playing = m.get("status") == "playing" and m.get("is_active", True) is True; t = track(m); i = self.picture(t and cover(m)); self.c.now.put("spotify", t and {**t, "cover": i})
    def picture(self, url):
        """-> id of the cover, None until it is loaded. Every report about the same song asks again, so a failed one gets another chance."""
        if url != self.art[0] or not (self.art[1] in self.c.now.covers or self.job and not self.job.done()):
            if self.job: self.job.cancel()
            self.art = (url, None); self.job = asyncio.ensure_future(self.fetch(url)) if url else None
        return self.art[1]
    async def fetch(self, url):
        if i := self.c.now.cover(await covers.load(url) or b""): self.art = (url, i); self.c.now.paint("spotify", i)
    async def listen(self):
        """Only while a key is set. Soloist sends everything by itself once somebody is connected."""
        while True:
            if self.state and self.state["set"]:
                try:
                    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=5)) as s, s.ws_connect(self.player, heartbeat=30, max_msg_size=1 << 20) as w:
                        self.up = True; self.c.volume.spotify.opened(w); await self.c.broadcast()
                        async for m in w:
                            if m.type is not aiohttp.WSMsgType.TEXT: continue
                            try: await self.event(json.loads(m.data))
                            except (ValueError, AttributeError, TypeError): pass
                except (aiohttp.ClientError, OSError, asyncio.TimeoutError): pass
                self.c.volume.spotify.closed()
                if self.up: self.up = self.linked = self.playing = False; self.picture(None); self.c.now.put("spotify", None); await self.c.broadcast()
            await asyncio.sleep(2)
    async def step(self):
        """A newer build is there: start it once nobody listens."""
        if self.playing: self.sound = self.clock()
        if self.state and self.state["waiting"] and self.clock() - self.sound >= QUIET: await self.request("apply")
    async def auto(self):
        while True:
            await asyncio.sleep(30)
            try: await self.step()
            except ValueError as e: print("Spotify:", e)
