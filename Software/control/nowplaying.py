"""Title and artist from AirPlay, Spotify and Bluetooth.

AirPlay and Spotify report by UDP, only from this machine (127.0.0.1). Bluetooth is asked over D-Bus,
but only while it is really playing."""
import asyncio, json, os, re

PORT = int(os.environ.get("PISURROUND_META_PORT", "5555"))
FIELDS = ("title", "artist", "album")

def clean(s, n=200):
    """The texts come from other people's devices: strip control characters, limit the length."""
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in str(s or "")))[:n].strip()

def bluetooth_track(reply):
    """Reply of 'busctl -j call ... GetManagedObjects' -> track or None."""
    best = None
    for obj in json.loads(reply)["data"][0].values():
        p = obj.get("org.bluez.MediaPlayer1")
        if not p: continue
        t = {k: v.get("data") for k, v in (p.get("Track", {}).get("data") or {}).items()}
        d = {"title": clean(t.get("Title")), "artist": clean(t.get("Artist")), "album": clean(t.get("Album"))}
        if d["title"] and (not best or p.get("Status", {}).get("data") == "playing"): best = d
    return best

class NowPlaying(asyncio.DatagramProtocol):
    def __init__(self, ctl): self.c, self.tracks, self.air, self.tr = ctl, {}, None, None
    def current(self):
        """Only the track of the source you are hearing."""
        s = self.c.status
        return self.tracks.get(s.get("source")) if s.get("active") else None
    def put(self, source, track):
        t = {k: clean((track or {}).get(k)) for k in FIELDS}; t = t if t["title"] else None
        if self.tracks.get(source) != t: self.tracks[source] = t; asyncio.ensure_future(self.c.broadcast())

    def datagram_received(self, d, addr):
        try:
            if d[:1] == b"{": self.spotify(json.loads(d))
            elif len(d) >= 8: self.airplay(d[:4], d[4:8], d[8:])
        except (ValueError, AttributeError, TypeError): pass
    def airplay(self, kind, code, data):
        """Shairport Sync sends one packet per item, framed by mdst and mden."""
        k = {(b"core", b"minm"): "title", (b"core", b"asar"): "artist", (b"core", b"asal"): "album"}.get((kind, code))
        if k:
            if self.air is None: self.put("airplay", {**(self.tracks.get("airplay") or {}), k: data.decode("utf8", "replace")})
            else: self.air[k] = data.decode("utf8", "replace")
        elif (kind, code) == (b"ssnc", b"mdst"): self.air = {}
        elif (kind, code) == (b"ssnc", b"mden"):
            if self.air: self.put("airplay", self.air)
            self.air = None
        elif kind == b"ssnc" and code in (b"pend", b"aend"): self.air = None; self.put("airplay", None)
    def spotify(self, d):
        if d.get("PLAYER_EVENT") == "track_changed":
            artist = d.get("ARTISTS") or d.get("SHOW_NAME") or ""
            self.put("spotify", {"title": d.get("NAME"), "artist": ", ".join(str(artist).split("\n")), "album": d.get("ALBUM")})
        elif d.get("PLAYER_EVENT") in ("stopped", "session_disconnected"): self.put("spotify", None)

    async def ask_bluez(self):
        p = await asyncio.create_subprocess_exec("busctl", *os.environ.get("PISURROUND_BUS", "--system").split(), "--json=short", "--timeout=2", "call", "org.bluez", "/",
            "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await p.communicate(); return bluetooth_track(out) if p.returncode == 0 else None
    async def run(self):
        try: self.tr, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: self, local_addr=("127.0.0.1", PORT))
        except OSError as e: print("No titles from AirPlay and Spotify:", e)
        try:
            while True:
                s = self.c.status; bt = s.get("source") == "bluetooth" and s.get("active")
                try: self.put("bluetooth", await self.ask_bluez() if bt else None)
                except FileNotFoundError: return await asyncio.Event().wait()
                except (OSError, ValueError, KeyError, IndexError, AttributeError): pass
                await asyncio.sleep(2)
        finally:
            if self.tr: self.tr.close()
