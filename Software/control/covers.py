"""Album covers. They come from other people's devices and from Spotify, so nothing about them is trusted: only JPEG and PNG, told by their first bytes,
limited in size, never decoded here, only in memory and only a few. A picture is known by the hash of its contents."""
import asyncio, hashlib, re
import aiohttp

LIMIT, KEEP = 3 << 20, 4
KINDS = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}
# The only address the device loads pictures from, see https://developer.spotify.com/documentation/soloist/reference/websocket-api
SPOTIFY = re.compile(r"https://i\.scdn\.co/image/[0-9A-Za-z]{1,128}")

def kind(data): return next((t for m, t in KINDS.items() if data.startswith(m)), None)

class Covers:
    def __init__(self): self.all = {}                    # id -> (bytes, type), oldest first
    def __contains__(self, i): return i in self.all
    def get(self, i): return self.all.get(i)
    def add(self, data, used=()):
        """-> id, or None if it isn't a picture. used: ids that are on show and have to stay."""
        t = kind(data)
        if not t or len(data) > LIMIT: return None
        i = hashlib.sha256(data).hexdigest()[:32]; self.all.pop(i, None); self.all[i] = (bytes(data), t)
        for k in [k for k in self.all if k != i and k not in used][:max(0, len(self.all) - KEEP)]: del self.all[k]
        return i

class Chunks:
    """Shairport Sync splits what doesn't fit into one UDP packet: number, total, kind, piece. One lost packet, and the picture is dropped."""
    def __init__(self): self.buf, self.next = None, 0
    def add(self, d):
        """-> the whole picture with its last piece, otherwise None"""
        n, total, what, piece = int.from_bytes(d[:4], "big"), int.from_bytes(d[4:8], "big"), d[8:16], d[16:]
        if n == 0: self.buf, self.next = bytearray(), 0
        if self.buf is None or what != b"ssncPICT" or n != self.next or n >= total or len(self.buf) + len(piece) > LIMIT: self.buf = None; return None
        self.buf += piece; self.next += 1
        if self.next < total: return None
        whole, self.buf = self.buf, None; return whole

async def load(url):
    """A picture from Spotify's image server and nowhere else. -> bytes or None"""
    if not isinstance(url, str) or not SPOTIFY.fullmatch(url): return None
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15, sock_connect=5), auto_decompress=False) as s, s.get(url, allow_redirects=False) as r:
            if r.status != 200 or (r.content_length or 0) > LIMIT: return None
            data = bytearray()
            async for c in r.content.iter_chunked(1 << 16):
                data += c
                if len(data) > LIMIT: return None
            return data
    except (aiohttp.ClientError, OSError, ValueError, asyncio.TimeoutError): return None
