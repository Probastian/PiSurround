"""One volume for phone and device: a fake Soloist and fake phones behind Shairport Sync, driven through the real control service."""
import asyncio, json, re
from pathlib import Path
import pytest
from aiohttp import web
import pisurround_control as pc, spotify, volume
from volume import merge, from_db, to_db
from test_control import until
S = Path(__file__).resolve().parent.parent

def ctl(tmp, src="tv", **cfg):
    c = pc.Control(tmp/"c.json", str(tmp/"no.sock")); c.save = lambda: None; c.cfg.update(cfg); c.did = []; real = c.patch
    async def send(*lines): return [{"ok": True}] * len(lines)
    async def patch(d, **k): c.did.append(d); await real(d, **k)
    c.engine.send = send; c.engine.w = object(); c.patch = patch; c.online = True; hear(c, src); return c
def hear(c, src): c.status = {"out_open": True, "source": src, "active": src != "tv", "playing": [src]}
def quick(monkeypatch): monkeypatch.setattr(volume, "REST", .05); monkeypatch.setattr(volume, "START", .1); monkeypatch.setattr(volume.AirplayLink, "WAIT", .05)

def test_merge():
    for v in range(101):
        for new in range(101): assert abs(merge(v, v, new) - new) < 1e-9                       # equal: the device follows
    for have in range(0, 101, 5):
        for was in range(0, 101, 5):
            for now in range(0, 101, 5):
                m = merge(have, was, now); assert 0 <= m <= 100 and (m <= have + max(0, now - was) + 1e-9) and (now <= was or m >= have) and (now >= was or m <= have)     # never louder than the finger moved, never the wrong way
            if was: assert merge(have, was, 0) == 0
    assert merge(25, 94, 100) == 31 and merge(80, 40, 20) == 40
def test_scale(): assert [from_db(x) for x in (0, -15, -30, -144, 5)] == [100, 50, 0, 0, 100] and all(abs(from_db(to_db(v)) - v) < 1e-9 for v in range(101))

# --- Spotify -------------------------------------------------------------------
class Soloist:
    """Speaks the documented WebSocket API with --volume-passthrough: reports every change to everybody, also the one it was just told."""
    def __init__(self): self.volume = 25; self.told = []; self.ws = None; self.lag = 0
    async def start(self):
        async def ws(r):
            s = self.ws = web.WebSocketResponse(); await s.prepare(r); await self.say(type="auth_state", logged_in=True, is_active=False)
            async for m in s:
                m = json.loads(m.data); assert m["type"] == "command" and m["command"] == "set_volume" and type(m["volume"]) is int and 0 <= m["volume"] <= 100
                self.told.append(m["volume"]); self.volume = m["volume"]; asyncio.ensure_future(self.echo(m["volume"]))
            return s
        app = web.Application(); app.add_routes([web.get("/", ws)]); self.r = web.AppRunner(app); await self.r.setup(); s = web.TCPSite(self.r, "127.0.0.1", 0); await s.start(); return f"ws://127.0.0.1:{s._server.sockets[0].getsockname()[1]}"
    async def echo(self, v): await asyncio.sleep(self.lag); await self.say(type="command_result", command="set_volume"); await self.say(type="volume_changed", volume=v)
    async def say(self, **m): await self.ws.send_str(json.dumps(m))
    async def finger(self, v): self.volume = v; await self.say(type="volume_changed", volume=v)
    async def active(self, on=True): await self.say(type="playback_state", status="playing" if on else "idle", is_active=on, volume=self.volume)
def with_soloist(tmp, f, **cfg):
    async def go():
        p = Soloist(); url = await p.start(); c = ctl(tmp, "spotify", **cfg); c.spotify = spotify.Spotify(c, "x", url); c.spotify.state = {"set": True, "waiting": False}; j = asyncio.ensure_future(c.spotify.listen())
        try: assert await until(lambda: p.told); await f(c, p)
        finally: j.cancel(); await asyncio.gather(j, return_exceptions=True); await p.r.cleanup()
    asyncio.run(go())
def test_spotify_both_ways(tmp_path, monkeypatch):
    quick(monkeypatch)
    async def f(c, p):
        assert p.told == [35]; await p.active(); assert await until(lambda: p.told == [35, 35]); await asyncio.sleep(.2)              # the device tells first
        await p.finger(60); assert await until(lambda: c.cfg["volume"] == 60)
        await c.patch({"volume": 42}); assert await until(lambda: p.volume == 42); await asyncio.sleep(.3); assert c.cfg["volume"] == 42 and p.told == [35, 35, 42]
        await p.finger(0); assert await until(lambda: c.cfg["mute"]) and c.cfg["volume"] == 42                                       # all the way down is mute
        await p.finger(10); assert await until(lambda: not c.cfg["mute"]) and c.cfg["volume"] == 10
        await c.patch({"mute": True}); assert await until(lambda: p.volume == 0); await asyncio.sleep(.2); assert c.cfg["volume"] == 10
        await c.patch({"mute": False}); assert await until(lambda: p.volume == 10)
    with_soloist(tmp_path, f, volume=35)
def test_spotify_no_echo_no_flood(tmp_path, monkeypatch):
    """Turning the knob quickly while the answers come late: nothing swings back, and only a few messages are sent."""
    quick(monkeypatch)
    async def f(c, p):
        await p.active(); await asyncio.sleep(.2); p.lag = .3; p.told.clear(); c.did.clear()
        for v in range(32, 72, 2): await c.patch({"volume": v}); await asyncio.sleep(.02)
        assert await until(lambda: p.volume == 70); await asyncio.sleep(.8); assert c.cfg["volume"] == 70 and len(c.did) == 20 and len(p.told) <= 5, p.told
        c.did.clear(); [await p.finger(v) for v in range(70, 20, -1)]; assert await until(lambda: c.cfg["volume"] == 21); await asyncio.sleep(.5); assert len(c.did) <= 4 and p.volume == 21        # dragged in the app
    with_soloist(tmp_path, f, volume=30)
def test_spotify_connecting_is_never_loud(tmp_path, monkeypatch):
    quick(monkeypatch); monkeypatch.setattr(volume, "START", .4)
    async def f(c, p):
        await p.active(); await asyncio.sleep(.05); await p.finger(90); assert await until(lambda: p.volume == 20); assert c.cfg["volume"] == 20 and not c.did       # the app brings 90 along and is told 20
        await asyncio.sleep(.5); hear(c, "tv"); await p.finger(80); assert await until(lambda: p.volume == 20) and c.cfg["volume"] == 20        # not what you hear
        await p.active(False); await asyncio.sleep(.1); p.told.clear(); await c.patch({"volume": 30}); await asyncio.sleep(.2); assert not p.told       # nobody connected
        await p.active(); assert await until(lambda: p.told == [30])
        for odd in ({"volume": "9"}, {"volume": True}, {"volume": None}, {}, {"volume": float("nan")}): await p.say(type="volume_changed", **odd)
        await asyncio.sleep(.1); assert c.cfg["volume"] == 30 and c.spotify.up
    with_soloist(tmp_path, f, volume=20)

# --- AirPlay -------------------------------------------------------------------
class Phone:
    """What Shairport Sync 3.3.8 sends, and what the phone makes of its commands. kind: "mac" takes a volume, "ios27" only steps, "deaf" nothing."""
    def __init__(self, c, kind, at): self.c, self.kind, self.at = c, kind, at; self.calls = []; self.l = c.volume.airplay; self.l.call = self.call; self.l.reachable = self.reachable; self.asked = 0
    def send(self, code, data=b""): self.c.now.datagram_received(b"ssnc" + code + data, None)
    def report(self): self.send(b"pvol", b"%.2f,0.00,0.00,0.00" % (-144 if self.at <= 0 else to_db(self.at)))
    def connect(self, last=40, late=False):
        """Shairport Sync first repeats the volume from last time. Both come from different threads, so in any order."""
        self.send(b"acre", b"123"); self.send(b"pbeg"); old = lambda: self.send(b"pvol", b"%.2f,0.00,0.00,0.00" % to_db(last)); late or old(); self.report(); late and old()
    def finger(self, v): self.at = v; self.report()
    async def reachable(self): self.asked += 1; return self.asked > 1
    async def call(self, method, *a):
        self.calls.append(method); await asyncio.sleep(.005); old = self.at
        if self.kind == "mac" and method == "SetAirplayVolume": self.at = from_db(float(a[1]))
        if self.kind != "deaf" and method.startswith("Volume"): self.at = max(0, min(100, self.at + (6.25 if method == "VolumeUp" else -6.25)))
        if self.at != old: self.report()
def with_phone(tmp, kind, at, f, **cfg):
    async def go():
        c = ctl(tmp, "airplay", **cfg); p = Phone(c, kind, at); await f(c, p); p.l.end(); await asyncio.sleep(.15)
    asyncio.run(go())
@pytest.mark.parametrize("kind", ["mac", "ios27"])
def test_airplay_both_ways(tmp_path, monkeypatch, kind):
    quick(monkeypatch)
    async def f(c, p):
        near = lambda: abs(p.at - (0 if c.cfg["mute"] else c.cfg["volume"])) <= 3.2
        p.connect(); assert c.cfg["volume"] == 30; assert await until(near) and c.cfg["volume"] == 30 and not c.did        # the phone is at 80 and comes down
        await asyncio.sleep(.3); p.finger(p.at + 6.25); assert await until(lambda: c.did); assert 34 <= c.cfg["volume"] <= 38
        await c.patch({"volume": 60}); assert await until(near); n = len(c.did); await asyncio.sleep(.3); assert len(c.did) == n and c.cfg["volume"] == 60
        await c.patch({"mute": True}); assert await until(near) and c.cfg["mute"]; await c.patch({"mute": False}); assert await until(near); await asyncio.sleep(.3); assert c.cfg["volume"] == 60
        p.finger(0); assert await until(lambda: c.cfg["mute"]); p.finger(6.25); assert await until(lambda: not c.cfg["mute"]) and c.cfg["volume"] <= 7
        n = len(p.calls); await asyncio.sleep(.3); assert len(p.calls) == n                                                # at rest
    with_phone(tmp_path, kind, 80, f, volume=30)
@pytest.mark.parametrize("kind", ["mac", "ios27", "deaf"])
@pytest.mark.parametrize("last,at", [(40, 80), (80, 40), (10, 95), (95, 5)])
@pytest.mark.parametrize("late", [False, True])
def test_airplay_connecting_never_changes_the_device(tmp_path, monkeypatch, kind, last, at, late):
    quick(monkeypatch)
    async def f(c, p): p.connect(last, late); await asyncio.sleep(1); assert c.cfg["volume"] == 30 and not c.did; await asyncio.sleep(.1); p.finger(min(100, p.at + 6.25)); await asyncio.sleep(.15); assert c.cfg["volume"] <= 37
    with_phone(tmp_path, kind, at, f, volume=30)
def test_airplay_phone_that_can_not_be_told(tmp_path, monkeypatch):
    quick(monkeypatch); monkeypatch.setattr(volume.AirplayLink, "WAIT", .02)
    async def f(c, p):
        p.connect(); await asyncio.sleep(1); p.l.fails = 2; assert await until(lambda: p.l.deaf); n = len(p.calls); assert n <= 8
        p.finger(87.5); assert await until(lambda: c.did) and c.cfg["volume"] <= 28; p.finger(100); await asyncio.sleep(.2); assert c.cfg["volume"] <= 41             # never the position, only the way
        p.finger(50); await asyncio.sleep(.2); assert c.cfg["volume"] <= 21; p.finger(0); assert await until(lambda: c.cfg["mute"]); assert len(p.calls) == n
    with_phone(tmp_path, "deaf", 80, f, volume=20)
def test_airplay_only_while_heard_and_connected(tmp_path, monkeypatch):
    quick(monkeypatch)
    async def f(c, p):
        p.finger(100); await asyncio.sleep(.1); assert not c.did                                                        # no session
        hear(c, "tv"); p.connect(); await asyncio.sleep(.2); p.finger(100); await asyncio.sleep(.1); assert not c.did
        hear(c, "airplay"); p.send(b"pend"); p.finger(10); await asyncio.sleep(.1); assert not c.did; n = len(p.calls); await c.patch({"volume": 50}); await asyncio.sleep(.1); assert len(p.calls) == n
        for d in (b"", b"x", b"nan,1", b"inf", b"-5"): p.send(b"pvol", d)
    with_phone(tmp_path, "deaf", 30, f, volume=30)
def test_many_small_steps_add_up(tmp_path):
    async def go():
        c = ctl(tmp_path, "airplay", volume=50); l = c.volume.airplay; l.live = True; l.at = 50
        for i in range(1, 101): await l.take(50 + i * .2)
        assert c.cfg["volume"] == 70
        for i in range(1, 101): await l.take(70 - i * .2)
        assert c.cfg["volume"] == 50
    asyncio.run(go())
def test_time_until_heard_is_logged(tmp_path, capsys):
    c = ctl(tmp_path); l = c.volume.airplay; t = [100.]; l.clock = lambda: t[0]
    async def go():
        l.event(b"acre", b"1"); t[0] += .5; l.event(b"pbeg", b""); t[0] += .3; l.event(b"pffr", b""); assert c.volume.busy(); l.step(); t[0] += 1.7; hear(c, "airplay"); l.step(); l.step(); assert not c.volume.busy()
    asyncio.run(go()); assert capsys.readouterr().out == "airplay: heard 2.5 s after connecting, first data after 0.8 s\n"

# --- Settings of the players ------------------------------------------------------
def test_players_run_at_full_level():
    for f in ("image/root/etc/shairport-sync.conf", "install.sh"):
        t = (S/f).read_text(); assert 'ignore_volume_control = "yes"' in t and 'allow_session_interruption = "yes"' in t and "socket_port = 5555" in t, f
    t = (S/"image/pisurround-spotify").read_text(); assert "--volume-passthrough" in t and int(re.search(r"--initial-volume (\d+)", t)[1]) <= 25
def test_wifi_chip_stays_awake(): assert '"set", "power_save", "off"' in (S/"image/pisurround-net").read_text()
