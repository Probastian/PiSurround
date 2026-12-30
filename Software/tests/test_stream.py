"""Sound from Home Assistant, against a stand-in for the sockets of the engine."""
import asyncio, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "control"))
import pytest
import pisurround_control as pc, stream
from aiohttp import WSMsgType, WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer
from test_control import until
CHUNK = bytes(range(256)) * 75           # 100 ms

class Socket:
    """One of the engine's sockets: a new client replaces the old one."""
    def __init__(self): self.got = []; self.ended = []; self.flow = asyncio.Event(); self.flow.set(); self.w = None
    async def client(self, r, w):
        if self.w: self.w.close()
        self.w = w; n = len(self.got); self.got.append(b""); self.ended.append(False)
        try:
            while True:
                await self.flow.wait()
                if not (d := await r.read(4096)): break
                self.got[n] += d
        except OSError: pass
        self.ended[n] = True; w.close()

def run(tmp_path, test):
    async def go():
        paths = {k: str(tmp_path/f"{k}.sock") for k in stream.PATHS}; socks = {k: Socket() for k in paths}
        servers = [await asyncio.start_unix_server(socks[k].client, p, limit=4096) for k, p in paths.items()]
        c = pc.Control(tmp_path/"c.json", str(tmp_path/"none.sock")); c.streams.paths = paths
        async with TestClient(TestServer(pc.make_app(c, background=False))) as cl:
            async with asyncio.timeout(20): await test(c, cl, socks)
        for s in servers: s.close()
        if c._save: c._save.cancel()
    asyncio.run(go())
async def closed(ws):
    """Reads to the end: (acknowledged bytes, close code)."""
    got = 0
    while (m := await ws.receive()).type is WSMsgType.TEXT: got = m.json()["got"]
    return got, ws.close_code

def test_sound_arrives_and_is_played_to_the_end(tmp_path):
    async def go(c, cl, s):
        for kind in ("media", "announce"):
            ws = await cl.ws_connect(f"/api/stream?kind={kind}")
            await ws.send_json({"track": {"title": " A\x00 song ", "artist": "Who"}})
            for _ in range(8): await ws.send_bytes(CHUNK)
            await until(lambda: len(s[kind].got[0]) == 8*len(CHUNK))
            assert (c.now.tracks.get("media") or {}).get("title") == ("A song" if kind == "media" else None)
            await ws.send_json({"end": True}); assert await closed(ws) == (8*len(CHUNK), 1000)
            assert s[kind].got == [CHUNK*8] and s[kind].ended == [True]; await until(lambda: not c.streams.now); assert not c.streams.now and not c.now.tracks.get("media")
        assert (await (await cl.get("/api/state")).json())["streams"] == ["media", "announce"]
    run(tmp_path, go)

def test_a_slow_engine_slows_down_the_sender(tmp_path):
    async def go(c, cl, s):
        s["media"].flow.clear(); ws = await cl.ws_connect("/api/stream?kind=media"); sent = 0
        async def flood():
            nonlocal sent
            while sent < 3000: await ws.send_bytes(CHUNK); sent += 1
        t = asyncio.create_task(flood()); await asyncio.sleep(1.5); stop = sent; await asyncio.sleep(.5)
        assert sent == stop < 1500, sent                            # the rest is in the buffers of the network, not in this service
        assert (await cl.get("/api/health")).status == 200          # everything else goes on
        s["media"].flow.set(); await until(lambda: sent > stop + 100); assert sent > stop + 100
        t.cancel(); await ws.close()
    run(tmp_path, go)

def test_an_engine_that_hangs_or_ends_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(stream, "STUCK", .3)
    async def go(c, cl, s):
        s["media"].flow.clear(); ws = await cl.ws_connect("/api/stream?kind=media")
        for _ in range(8): await ws.send_bytes(CHUNK)
        assert (await closed(ws))[1] == stream.BROKEN; s["media"].flow.set()
        ws = await cl.ws_connect("/api/stream?kind=announce"); await until(lambda: s["announce"].w); s["announce"].w.transport.abort(); await asyncio.sleep(.05)
        for _ in range(3): await ws.send_bytes(CHUNK)
        assert (await closed(ws))[1] == stream.BROKEN
        os.unlink(c.streams.paths["media"])
        with pytest.raises(WSServerHandshakeError) as e: await cl.ws_connect("/api/stream?kind=media")
        assert e.value.status == 503
    run(tmp_path, go)

def test_a_new_stream_replaces_the_old_one_of_its_kind(tmp_path):
    async def go(c, cl, s):
        a = await cl.ws_connect("/api/stream?kind=media"); await a.send_bytes(CHUNK); other = await cl.ws_connect("/api/stream?kind=announce")
        await until(lambda: s["media"].got == [CHUNK]); b = await cl.ws_connect("/api/stream?kind=media"); await b.send_json({"track": {"title": "New"}}); await b.send_bytes(CHUNK*1)
        assert (await closed(a))[1] == stream.REPLACED; await until(lambda: len(s["media"].got) == 2 and s["media"].got[1] == CHUNK)
        await asyncio.sleep(.1); assert len(c.streams.now) == 2 and c.now.tracks["media"]["title"] == "New"
        await other.send_json({"end": True}); assert (await closed(other))[1] == 1000; await b.close()
    run(tmp_path, go)

def test_a_sender_that_leaves_ends_the_sound(tmp_path):
    async def go(c, cl, s):
        for leave in (lambda ws: ws.close(), lambda ws: ws._response.connection.transport.abort()):
            s["media"].flow.clear(); ws = await cl.ws_connect("/api/stream?kind=media")
            for _ in range(10): await ws.send_bytes(CHUNK)          # a second waits here
            await asyncio.sleep(.1); n = leave(ws); n and await n
            await until(lambda: not c.streams.now); assert not c.streams.now
            s["media"].flow.set(); await until(lambda: s["media"].ended[-1]); assert s["media"].ended[-1] and len(s["media"].got[-1]) < 4*len(CHUNK)          # the rest was dropped
    run(tmp_path, go)

def test_nonsense_is_refused(tmp_path):
    async def go(c, cl, s):
        for path, head, status in (("/api/stream?kind=x", {}, 400), ("/api/stream", {}, 400), ("/api/stream?kind=media", {"Origin": "http://evil.example"}, 403), ("/api/stream?kind=media", {"Host": "evil.example"}, 403)):
            with pytest.raises(WSServerHandshakeError) as e: await cl.ws_connect(path, headers=head)
            assert e.value.status == status, path
        assert (await cl.get("/api/stream?kind=media")).status == 426 and not s["media"].got
        for bad, code in ((b"abc", 1003), (b"", 1003), ("no json", 1003), ("[]", 1003), (bytes(stream.MESSAGE + 4), 1009)):
            ws = await cl.ws_connect("/api/stream?kind=media"); await (ws.send_str if isinstance(bad, str) else ws.send_bytes)(bad)
            assert (await closed(ws))[1] == code, bad[:9]
        assert not any(s["media"].got)
    run(tmp_path, go)

def test_it_is_heard(tmp_path):
    async def go(c, cl, s):
        async def play(kind): ws = await cl.ws_connect(f"/api/stream?kind={kind}"); await ws.send_bytes(CHUNK); await asyncio.sleep(.1); await ws.close()
        await c.patch({"source": "airplay"}); assert c.select.held
        await play("announce"); assert c.select.held
        await play("media"); assert not c.select.held and c.cfg["auto_source"]
        c.select.list = lambda: [{"id": k, "kind": k, "name": None, "active": False} for k in ("tv", "airplay", "media")]          # independent of what the engine knows
        await c.patch({"auto_source": False, "source": "airplay"}); await play("announce"); assert c.cfg["source"] == "airplay"
        await play("media"); assert c.cfg["source"] == "media" and not c.cfg["auto_source"]
    run(tmp_path, go)
