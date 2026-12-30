"""Sound sent by Home Assistant: from a WebSocket to the engine, as raw 16-bit stereo at 48 kHz.

There is no decoder here, and the device never fetches an address: the interface has no password, so nobody may be able to send it anywhere.
/api/stream?kind=media is heard as the source "media", kind=announce is mixed over whatever plays.
Received: binary messages with sound, {"track": {"title", "artist", "album"}}, and {"end": true} after the last sound.
Sent: {"got": bytes that went to the engine}. The sender keeps about a second ahead of that. If it sends more, it is slowed down.
Closed with 1000 once everything was heard, REPLACED if another stream took over, BROKEN if the engine is gone. If the sender closes, it is silent at once."""
import asyncio, os, socket
from aiohttp import WSMsgType, web
from i18n import Err
from netclient import own_host

PATHS = {"media": os.environ.get("PISURROUND_MEDIA_SOCKET", "/run/pisurround/media.sock"), "announce": os.environ.get("PISURROUND_ANNOUNCE_SOCKET", "/run/pisurround/announce.sock")}
MESSAGE = 32768                          # largest message, 170 ms
WAITING = 16                             # messages held here at most
SOCKET = 16384                           # little in the socket to the engine, so that a stop is heard at once
TAIL = .03                               # s, what the sound card still has when the engine has closed
STUCK = 5                                # s without the engine or the sender taking anything
REPLACED, BROKEN, BAD = 4000, 4001, 1003

class Streams:
    def __init__(self, ctl, paths=PATHS): self.c, self.paths, self.now = ctl, paths, {}          # kind -> tasks of the open stream

    async def handle(self, req):
        kind = req.query.get("kind")
        if not own_host(req.host): raise web.HTTPForbidden()
        if kind not in self.paths: raise Err("error.value", field="kind")
        ws = web.WebSocketResponse(heartbeat=20, timeout=2, max_msg_size=MESSAGE, compress=False)
        if not ws.can_prepare(req): raise web.HTTPUpgradeRequired()
        self.drop(kind)                  # before the engine notices, so that the old sender hears the right reason
        try: r, w = await asyncio.wait_for(asyncio.open_unix_connection(self.paths[kind]), 2)
        except OSError: raise web.HTTPServiceUnavailable()
        code = BROKEN; tasks = ()
        try:
            w.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SOCKET)
            w.transport.set_write_buffer_limits(0)
            await ws.prepare(req)
            if kind == "media": await self.hear()
            q = asyncio.Queue(WAITING); tasks = [asyncio.create_task(self.read(ws, q, kind)), asyncio.create_task(self.write(ws, q, r, w))]
            self.drop(kind); self.now[kind] = tasks
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            t = done.pop(); code = REPLACED if t.cancelled() else t.result()
        finally:
            w.transport.abort()
            for t in tasks: t.cancel()
            if self.now.get(kind) is tasks:
                del self.now[kind]
                if kind == "media": self.c.now.put("media", None)
        await ws.close(code=code); return ws

    async def hear(self):
        """Whoever plays something here wants to hear it: ends a hold, and without automatic switching the source is selected."""
        if not self.c.cfg["auto_source"]:
            await self.c.patch({"source": "media"})
        elif self.c.select.held: await self.c.patch({"auto_source": True})

    async def read(self, ws, q, kind):
        async for m in ws:
            if m.type is WSMsgType.BINARY and m.data and not len(m.data) % 4: await q.put(m.data)
            elif m.type is WSMsgType.TEXT:
                try: d = m.json(); track = d.get("track")
                except (ValueError, AttributeError): return BAD
                if isinstance(track, dict) and kind == "media": self.c.now.put("media", track)
                if d.get("end"): await q.put(None)
            else: return BAD
        return 1000

    async def write(self, ws, q, r, w):
        got = 0
        try:
            while d := await q.get():
                async with asyncio.timeout(STUCK): w.write(d); await w.drain(); got += len(d); await ws.send_json({"got": got})
            w.write_eof()
        except (OSError, RuntimeError): return BROKEN            # TimeoutError is one, too
        try:
            async with asyncio.timeout(1): await r.read()        # the engine closes when it has read everything
        except OSError: pass
        await asyncio.sleep(TAIL); return 1000

    def drop(self, kind):
        for t in self.now.get(kind, ()): t.cancel()
    def close(self):
        for kind in self.paths: self.drop(kind)
