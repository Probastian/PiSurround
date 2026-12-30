"""Title, artist and cover from AirPlay, Spotify and Bluetooth.

AirPlay reports by UDP, only from this machine (127.0.0.1). Spotify comes from spotify.py. Bluetooth is asked over D-Bus,
but only while it is really playing. It has no covers: BlueZ offers them only in later versions than ours (5.72)."""
import asyncio, json, os, re, socket
from covers import LIMIT, Chunks, Covers

PORT = int(os.environ.get("PISURROUND_META_PORT", "5555"))
FIELDS = ("title", "artist", "album")

def clean(s, n=200):
    """The texts come from other people's devices: strip control characters, limit the length."""
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in str(s or "")))[:n].strip()

def bluetooth_track(reply, device=None):
    """Reply of 'busctl -j call ... GetManagedObjects' -> track or None. device: path of the one that is heard, the others don't count."""
    best = None
    for path, obj in json.loads(reply)["data"][0].items():
        if device and not path.startswith(device + "/"): continue
        p = obj.get("org.bluez.MediaPlayer1")
        if not p: continue
        t = {k: v.get("data") for k, v in (p.get("Track", {}).get("data") or {}).items()}
        d = {"title": clean(t.get("Title")), "artist": clean(t.get("Artist")), "album": clean(t.get("Album"))}
        if d["title"] and (not best or p.get("Status", {}).get("data") == "playing"): best = d
    return best

class NowPlaying(asyncio.DatagramProtocol):
    def __init__(self, ctl): self.c, self.tracks, self.air, self.tr = ctl, {}, None, None; self.covers, self.chunks = Covers(), Chunks(); self.stamp = self.sent = b""; self.art = (None, b"")      # art: AirPlay's cover and the time stamp of its song
    def current(self):
        """Only the track of the source you are hearing."""
        s = self.c.status
        return self.tracks.get(s.get("source")) if s.get("active") else None
    def put(self, source, track):
        t = {k: clean((track or {}).get(k)) for k in FIELDS}; t = {**t, "cover": (track or {}).get("cover")} if t["title"] else None
        if self.tracks.get(source) != t: self.tracks[source] = t; asyncio.ensure_future(self.c.broadcast())

    def cover(self, data):
        """Takes a picture in. -> id or None"""
        return self.covers.add(data, [t["cover"] for t in self.tracks.values() if t])
    def paint(self, source, cover):
        """The cover often arrives after the title."""
        if t := self.tracks.get(source): self.put(source, {**t, "cover": cover})
    def datagram_received(self, d, addr):
        try:
            if len(d) >= 8: self.airplay(d[:4], d[4:8], d[8:])
        except (ValueError, AttributeError, TypeError): pass
    def airplay(self, kind, code, data):
        """Shairport Sync sends one packet per item, framed by mdst and mden."""
        if kind == b"ssnc": self.c.volume.airplay.event(code, data)
        k = {(b"core", b"minm"): "title", (b"core", b"asar"): "artist", (b"core", b"asal"): "album"}.get((kind, code))
        if k:
            if self.air is None: self.put("airplay", {**(self.tracks.get("airplay") or {}), k: data.decode("utf8", "replace")})
            else: self.air[k] = data.decode("utf8", "replace")
        elif (kind, code) == (b"ssnc", b"mdst"): self.air = {}; self.stamp = data
        elif (kind, code) == (b"ssnc", b"pcst"): self.sent = data
        elif (kind, code) == (b"ssnc", b"PICT"): self.picture(data)
        elif (kind, code) == (b"ssnc", b"chnk"):
            if (whole := self.chunks.add(data)) is not None: self.picture(whole)
        elif (kind, code) == (b"ssnc", b"mden"):
            if self.air: self.song(self.air)
            self.air = None
        elif kind == b"ssnc" and code in (b"pend", b"aend"): self.air = None; self.art = (None, b""); self.put("airplay", None)
    def picture(self, data): self.art = (self.cover(data), self.sent); self.paint("airplay", self.art[0])
    def song(self, air):
        """Never the cover of the song before: it stays only if it was sent for this one too, or if the album is the same."""
        old = self.tracks.get("airplay"); new = {k: clean(air.get(k)) for k in FIELDS}
        if old and old["title"] != new["title"] and self.art[1] != self.stamp and not (new["album"] and all(old[k] == new[k] for k in ("artist", "album"))): self.art = (None, b"")
        self.put("airplay", {**new, "cover": self.art[0]})

    async def ask_bluez(self):
        b = self.c.bt; out = await b.objects(1.5); return bluetooth_track(out, b.devices[b.routed]["path"] if b.routed in b.devices else None) if out else None
    async def run(self):
        try: self.tr, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: self, local_addr=("127.0.0.1", PORT)); self.tr.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, LIMIT)      # a cover comes in one burst
        except OSError as e: print("No titles from AirPlay:", e)
        try:
            while True:
                s = self.c.status; bt = s.get("source") == "bluetooth" and s.get("active")
                try: self.put("bluetooth", await self.ask_bluez() if bt else None)
                except FileNotFoundError: return await asyncio.Event().wait()
                except (OSError, ValueError, KeyError, IndexError, AttributeError): pass
                await asyncio.sleep(2)
        finally:
            if self.tr: self.tr.close()
