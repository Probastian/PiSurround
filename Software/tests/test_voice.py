"""Voice: which microphones count, when sound is sent, and above all who gets it. Microphone and engine are simulated."""
import array, asyncio, json, os, re, time
from pathlib import Path
import aiohttp, pytest
from aiohttp.test_utils import TestClient, TestServer
import debug, front, i18n, pisurround_control as pc, voice
S = Path(__file__).resolve().parent.parent
CARDS = """ 0 [surround       ]: USB-Audio - USB Sound Device
                      C-Media USB Sound Device at usb-1
 1 [Microphone     ]: USB-Audio - Desk\x07 Microphone
                      Example Desk Microphone at usb-2
 2 [Dac            ]: USB-Audio - Only plays
                      Example at usb-3
 3 [Locked         ]: USB-Audio - Not ours
                      Example at usb-4
10 [Loopback       ]: Loopback - Loopback
                      Loopback 1
"""
def noise(a): return array.array("h", [a, -a] * 800).tobytes()

@pytest.fixture
def box(tmp_path, monkeypatch):
    a, s = tmp_path/"asound", tmp_path/"snd"; s.mkdir()
    for n, id, pcm in ((0, "0d8c:0102", "pcm0c"), (1, "1234:0001", "pcm0c"), (2, "1234:0002", "pcm0p"), (3, "1234:0003", "pcm0c"), (10, None, "pcm0c")):
        (a/f"card{n}"/pcm).mkdir(parents=True); id and (a/f"card{n}/usbid").write_text(id + "\n")
        if n != 3: (s/f"pcmC{n}D0c").touch()
    (a/"cards").write_text(CARDS); monkeypatch.setattr(voice, "ASOUND", a); monkeypatch.setattr(voice, "SND", s); monkeypatch.setattr(voice, "ARECORD", str(S/"tests/fake_arecord.py")); monkeypatch.setattr(voice, "ANNOUNCE", str(tmp_path/"announce.sock"))
    monkeypatch.setenv("FAKE_LOUD", str(tmp_path/"loud")); monkeypatch.setenv("FAKE_ARGS", str(tmp_path/"args")); monkeypatch.setattr(debug, "on", lambda: False); return tmp_path

class Rig:
    """The control service with a display, and an engine that writes down what it is told."""
    def __init__(self, d): self.d, self.said, self.heard = d, [], b""
    async def __aenter__(self):
        async def engine(r, w):
            while l := await r.readline(): self.said.append(l.decode().strip()); w.write(b'{"ok": true}\n')
        async def announce(r, w):
            while b := await r.read(65536): self.heard += b
        self.srv = [await asyncio.start_unix_server(engine, str(self.d/"e.sock")), await asyncio.start_unix_server(announce, str(self.d/"announce.sock"))]
        self.c = pc.Control(self.d/"c.json", str(self.d/"e.sock")); self.c.front.dev = object(); self.v = self.c.voice; self.m = self.c.front.menu; self.cl = TestClient(TestServer(pc.make_app(self.c, background=False))); await self.cl.start_server()
        self.task = asyncio.create_task(self.v.run()); await self.until(lambda: self.v.mics); return self
    async def __aexit__(self, *a):
        self.task.cancel(); await asyncio.gather(self.task, return_exceptions=True); await self.cl.close(); [s.close() for s in self.srv]
        if self.c._save: self.c._save.cancel()
    async def until(self, f, sec=6):
        end = time.monotonic() + sec
        while not f(): assert not self.task.done(), self.task; assert time.monotonic() < end; await asyncio.sleep(.02)
    async def post(self, **d):
        async with self.cl.post("/api/voice", json=d) as r: return r.status, await r.json()
    async def press(self): self.c.update.question["since"] -= 2; await self.m.press()
    async def pair(self): st, a = await self.post(op="pair"); assert st == 200; await self.press(); self.m.sleep(); return a["token"]
    def open(self, token=None, **h): return self.cl.ws_connect("/api/voice/stream", headers={**({"Authorization": f"Bearer {token}"} if token else {}), **h})
    async def refused(self, token=None, status=401, **h):
        with pytest.raises(aiohttp.WSServerHandshakeError) as e: await self.open(token, **h)
        assert e.value.status == status
    def loud(self, on): (self.d/"loud").touch() if on else (self.d/"loud").unlink(missing_ok=True)
def go(d, f):
    async def main():
        async with Rig(d) as r: await f(r)
    asyncio.run(main())

def test_only_real_microphones_that_may_be_opened(box, monkeypatch):
    assert voice.microphones() == [{"id": "Microphone", "name": "Desk Microphone", "dev": 0}]
    monkeypatch.setenv("CARD", "Microphone"); assert voice.microphones() == []
    monkeypatch.setattr(voice, "ASOUND", box/"nothing"); assert voice.microphones() == []
def test_gate():
    g = voice.Gate(); assert not any(g.feed(noise(20)) for _ in range(50))
    assert len(g.feed(noise(3000))) == voice.BEFORE + 1; assert sum(len(g.feed(noise(20))) for _ in range(60)) == voice.AFTER - 1
    assert [len(g.feed(noise(20), always=True)) for _ in range(3)] == [voice.BEFORE + 1, 1, 1]
    g = voice.Gate(); [g.feed(noise(6000)) for _ in range(600)]; assert g.floor <= -30 and g.feed(noise(6000))       # loud music: somebody might be talking over it
    assert voice.loudness(array.array("h", [5000] * 1600).tobytes()) < -80                       # a constant offset isn't sound
def test_off_by_default_and_only_with_a_press(box):
    async def f(r):
        v = r.c.public()["voice"]; assert not v["on"] and not v["paired"] and v["mic"] == "Microphone" and "voice" not in r.c.public()["config"]
        assert (await r.post(op="on"))[1]["code"] == "voice.error.not_paired"
        st, a = await r.post(op="pair"); t = a["token"]; assert a["confirm"] in r.m.scene()[2] and r.c.public()["voice"]["confirm"] == a["confirm"]
        await r.refused(t); assert (await r.post(op="check", token=t))[1] == {"ok": True, "valid": False, "asking": True} and not r.v.cfg["on"]
        await r.m.turn(1); assert (await r.post(op="check", token=t))[1]["valid"] is False and not r.v.cfg["on"]          # declined
        t = await r.pair(); assert (await r.post(op="check", token=t))[1] == {"ok": True, "valid": True, "asking": False} and r.v.cfg["on"]
        assert t not in json.dumps(r.c.public()) and t not in json.dumps(r.c.cfg) and r.v.cfg["key"] not in json.dumps(r.c.public()) and "chime pair" in r.said
        assert (await r.post(op="off"))[0] == 200 and not r.v.cfg["on"]; a = (await r.post(op="on"))[1]; assert a["confirm"] and not r.v.cfg["on"]; await r.press(); assert r.v.cfg["on"]
        async with r.cl.post("/api/set", json={"voice": {"on": True}}) as x: assert x.status == 400
    go(box, f)
def test_nobody_else_gets_the_sound(box, monkeypatch):
    async def f(r):
        t = await r.pair(); r.loud(True)
        for bad in (None, "", "x", t[:-1], t + "x", r.v.cfg["key"], "\u00e4"): await r.refused(bad)
        async with r.cl.get(f"/api/voice/stream?token={t}") as x: assert x.status == 401
        await r.refused(t, 403, Origin="http://evil.example"); await r.refused(t, 403, Host="evil.example")
        monkeypatch.setattr(debug, "on", lambda: True); await r.refused(); await r.refused("x"); monkeypatch.setattr(debug, "on", lambda: False)
        assert not (box/"args").exists()                                                   # nobody was let in, so the microphone was never opened
        async with r.cl.ws_connect("/ws") as w, r.open(t) as ws:
            await ws.send_json({"state": "idle"}); assert (await ws.receive(5)).type is aiohttp.WSMsgType.BINARY
            for _ in range(3): await r.c.broadcast(); m = await w.receive(5); assert m.type is aiohttp.WSMsgType.TEXT and t not in m.data       # the web interface only gets the level
            new = await r.pair()
            await r.until(lambda: r.v.ws is None); await r.refused(t); assert new != t                       # another Home Assistant takes over, the old one is out
    go(box, f)
def test_sound_only_while_somebody_speaks(box):
    async def f(r):
        t = await r.pair()
        async with r.open(t) as ws:
            got = []
            async def read():
                async for m in ws: got.append(m.data if m.type is aiohttp.WSMsgType.BINARY else json.loads(m.data))
            k = asyncio.create_task(read()); r.loud(True); await r.until(lambda: r.v.level > 5); assert not got and not r.v.sending           # Home Assistant isn't ready yet
            assert "plughw:CARD=Microphone,DEV=0" in (box/"args").read_text(); r.loud(False); await r.until(lambda: r.v.level < 3)
            await ws.send_json({"state": "idle"}); await r.until(lambda: r.v.state == "idle"); await asyncio.sleep(.6); got.clear(); await asyncio.sleep(.4); n = len(got); assert not r.v.sending or n < 40
            r.loud(True); await r.until(lambda: r.v.sending and got); assert len(got[0]) == voice.CHUNK and r.m.view == "off" and r.m.scene()[0] == "mic" and r.c.public()["mic"]["sending"]
            await ws.send_json({"state": "listening"}); await r.until(lambda: "duck 1" in r.said); assert r.m.scene() == ("note", i18n.t("voice.listening"), "Home Assistant")
            await ws.send_json({"state": "thinking"}); await r.until(lambda: r.v.state == "thinking"); await asyncio.sleep(.1); n = len(got); await asyncio.sleep(.3); assert len(got) == n and not r.v.sending
            await ws.send_json({"state": "speaking"}); await ws.send_bytes(b"\1\2" * 9600); await ws.send_bytes(b"\3\4" * 9600); await ws.send_json({"said": True}); await r.until(lambda: {"played": True} in got)
            assert r.heard == b"\1\2" * 9600 + b"\3\4" * 9600 and r.said[-1] == "duck 0" and r.m.view == "off" and len(got) == n + 1
            await ws.send_json({"state": "idle"}); await r.until(lambda: r.v.sending); await r.post(op="off"); assert not r.v.sending; await asyncio.sleep(.1); n = len(got)
            await asyncio.sleep(.4); assert len(got) == n and r.v.proc is None and r.v.ws is not None and not r.c.public()["mic"]["level"]        # off at once, answers would still be heard
            await r.post(op="remove"); await r.until(lambda: ws.closed); k.cancel()
        assert not r.v.cfg["key"] and not r.c.public()["voice"]["connected"]; await r.refused(t)
    go(box, f)
def test_unplugged_is_not_an_error(box):
    async def f(r):
        t = await r.pair()
        async with r.open(t) as ws:
            await ws.send_json({"state": "idle"}); await r.until(lambda: r.v.proc); (box/"asound/cards").write_text(""); r.v.proc.kill(); await r.until(lambda: not r.v.mics); assert r.c.public()["voice"]["mic"] is None and r.v.cfg["on"]
            await asyncio.sleep(.2); assert r.v.proc is None and (await r.post(op="pair"))[1]["code"] == "voice.error.no_microphone"
            (box/"asound/cards").write_text(CARDS); await r.until(lambda: r.v.proc)
    go(box, f)
def test_answer_without_an_engine(box):
    async def f(r):
        t = await r.pair(); r.srv[1].close(); (box/"announce.sock").unlink(missing_ok=True)
        async with r.open(t) as ws:
            await ws.send_bytes(b"\0" * 4000); await ws.send_str("nonsense {"); await r.until(lambda: ws.closed or r.v.ws is None)
        async with r.open(t) as ws: await ws.send_bytes(b"\0" * 4000); await ws.send_json({"said": True}); assert (await ws.receive_json(timeout=5)) == {"played": True}
    go(box, f)
@pytest.mark.parametrize("v", [None, 5, {}, {"on": True}, {"on": True, "key": "", "mic": ""}, {"on": True, "key": "abc", "mic": 3}, {"on": True, "key": 7}])
def test_odd_settings_mean_off(tmp_path, v):
    (tmp_path/"c.json").write_text(json.dumps({"schema": pc.SCHEMA, "voice": v})); assert pc.Control(tmp_path/"c.json", "x").cfg["voice"] == voice.EMPTY
def test_settings_survive_a_restart(tmp_path):
    (tmp_path/"c.json").write_text(json.dumps({"schema": pc.SCHEMA})); c = pc.Control(tmp_path/"c.json", "x"); assert c.cfg["voice"] == voice.EMPTY
    c.cfg["voice"] = {"on": True, "key": voice.digest("t"), "mic": "Microphone"}; c.write(); d = pc.Control(tmp_path/"c.json", "x"); assert d.cfg["voice"] == c.cfg["voice"] and d.voice.valid("t") and not d.voice.valid("u") and (tmp_path/"c.json").stat().st_mode & 0o77 == 0
def test_menu_only_with_an_agreement(box):
    async def f(r):
        here = lambda: next((x for x in r.m.root() if x.id == "voice.title"), None); assert here() is None; await r.pair(); r.m.sleep(); assert here().value() == "on"; await here().do(); assert not r.v.cfg["on"]; await here().do(); assert r.v.cfg["on"]
        for view in ("menu", "edit", "confirm", "test"): r.m.view = view; r.m.voice("listening"); assert r.m.view == view
    go(box, f)
def test_badge():
    import oled223
    for p, sc in ((oled223, ("mic", 0)), (oled223, ("mic", 5)), (front.Large, ("mic", 3)), (oled223, ("volume", 20, False))):
        im = p.render(sc); a = im.copy(); assert front.badge(im, sc).tobytes() != a.tobytes()
def test_the_service_can_only_open_microphones():
    for u in (S/"system/pisurround-control.service", S/"image/root/etc/systemd/system/pisurround-control.service"): assert "audio" not in re.search(r"SupplementaryGroups=(.*)", u.read_text())[1].split()
    l = [x for x in (S/"image/root/etc/udev/rules.d/71-pisurround-mic.rules").read_text().splitlines() if x and x[0] != "#"]; skip = next(i for i, x in enumerate(l) if '"0d8c"' in x and 'GOTO="end"' in x); own = [i for i, x in enumerate(l) if "OWNER=" in x]; assert len(own) == 1 and own[0] > skip and 'SUBSYSTEMS=="usb"' in l[own[0]]
    m = (S/"image/root/etc/modprobe.d/pisurround.conf").read_text(); assert "index=0,1," in m           # otherwise a microphone could take the number of the sound card
