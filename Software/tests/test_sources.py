"""Automatic switching, holding a source picked by hand, and sources that come and go. With a fake clock and a fake engine, at the end the real one."""
import asyncio, json, os, subprocess, sys
import pytest
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
import pisurround_control as pc, i18n, sources
A = {"id": "bt_aabbccdd0011", "name": "Phone", "active": False}; B = {"id": "bt_aabbccdd0022", "name": "Tablet", "active": False}

class Rig:
    """The engine as in main.c: automatic = the source that started last, otherwise the one it was told. A hold ends when another one starts."""
    def __init__(self, tmp, **cfg):
        if cfg: (tmp/"c.json").write_text(json.dumps({"schema": pc.SCHEMA, **cfg}))
        self.t = 1000.; self.on = []; self.want = None; self.hold = self.broke = 0; self.cur = "tv"; self.saved = 0; self.log = []
        self.c = pc.Control(tmp/"c.json", str(tmp/"no.sock")); self.s = self.c.select; self.s.clock = lambda: self.t; self.c.engine.w = object(); self.c.engine.send = self.send
        def save(): self.saved += 1
        self.c.save = save
    async def send(self, *lines):
        for l in lines:
            if l.startswith("source "): self.want, _, n = l[7:].partition(" hold "); self.hold = int(n or 0); self.log.append(self.want)
        return [self.status()] * len(lines)
    def status(self):
        if self.want in sources.KINDS: self.cur = self.want
        elif self.on: self.cur = self.on[-1]
        return {"ok": True, "source": self.cur, "active": self.cur in self.on, "auto": self.want == "auto", "playing": list(self.on), "broke": self.broke, "out_open": True, "tv_format": "none"}
    async def tick(self, seconds=0):
        """What poll() does after every status."""
        self.t += seconds; self.c.status = self.status(); self.c.online = True
        if self.s.step() or not self.want: await self.c.push(save=False)
        self.c.status = self.status(); self.s.step(); return self.now()
    def now(self): return self.c.cfg["source"], self.s.held
    def start(self, k):
        self.stop(k)
        if self.hold and k != self.want: self.on.sort(key=self.want.__eq__); self.want, self.broke, self.hold = "auto", self.hold, 0
        self.on.append(k)
    def stop(self, k): self.on = [x for x in self.on if x != k]
def go(f, tmp, **cfg): asyncio.run(f(Rig(tmp, **cfg)))

def test_automatic_follows_what_started_last(tmp_path):
    async def f(r):
        assert await r.tick() == ("tv", False) and r.want == "auto"
        r.start("spotify"); assert await r.tick() == ("spotify", False); r.start("tv"); assert await r.tick() == ("tv", False)
        r.stop("tv"); assert await r.tick() == ("spotify", False); r.stop("spotify"); assert await r.tick(9999) == ("spotify", False)      # nothing plays: stay
        assert r.log == ["auto"] and r.saved == 0                                      # the engine does it alone, and nothing is written to the card
    go(f, tmp_path)
def test_picked_source_is_held_until_it_was_silent_long_enough(tmp_path):
    async def f(r):
        r.start("tv"); await r.tick(); await r.c.patch({"source": "spotify"}); assert await r.tick() == ("spotify", True) and r.want == "spotify"
        assert r.s.left() == 600; assert await r.tick(599) == ("spotify", True) and r.s.status()["return_in"] == 1
        r.start("spotify"); assert await r.tick(.5) == ("spotify", True) and r.s.left() is None       # playing resets the timer
        assert await r.tick(5000) == ("spotify", True)                                                # TV plays on, that doesn't matter, however long
        r.stop("spotify"); assert await r.tick(1) == ("spotify", True) and r.s.left() == 599
        await r.tick(300); r.start("spotify"); await r.tick(1); r.stop("spotify"); assert await r.tick(598) == ("spotify", True)     # without a break
        await r.c.patch({"volume": 30}); await r.c.patch({"profile": "music"}); await r.c.action("mute"); assert r.s.left() == 2       # doesn't count
        assert await r.tick(2) == ("tv", False) and r.want == "auto" and r.s.left() is None
    go(f, tmp_path)
def test_a_new_start_ends_a_hold(tmp_path):
    async def f(r):
        r.start("tv"); await r.tick(); await r.c.patch({"source": "spotify"}); r.start("spotify"); assert await r.tick(9) == ("spotify", True); r.log.clear()
        r.start("airplay"); assert r.status()["source"] == "airplay" and await r.tick() == ("airplay", False) and r.log == ["auto"] and "broke" not in r.c.public()["status"]
        r.stop("airplay"); assert await r.tick() == ("spotify", False)                                  # what was picked comes before what started earlier
        old = r.status(); await r.c.patch({"source": "tv"}); r.c.status = old; r.s.step(); assert r.now() == ("tv", True)         # a status from before belongs to another hold
        await r.c.patch({"auto_source": False, "source": "tv"}); r.start("airplay"); assert await r.tick(5) == ("tv", False) and r.want == "tv"          # without automatic, nothing does
    go(f, tmp_path)
def test_media_is_listed_once_used(tmp_path):
    async def f(r):
        ids = lambda: [s["id"] for s in r.c.sources()]; await r.tick(); assert "media" not in ids() and "source_media" not in r.c.public()["actions"]
        r.start("tv"); await r.tick(); r.start("media"); assert await r.tick() == ("media", False) and ids()[-1] == "media" and r.c.public()["status"]["source"] == "media"
        r.stop("media"); assert await r.tick() == ("tv", False) and "media" in ids(); await r.c.patch({"source": "media", "trims": {"media": -3}}); assert r.now() == ("media", True) and "trim media -3" in r.c.commands()
        await r.c.patch({"auto_source": False}); r.c.write(); again = pc.Control(tmp_path/"c.json", "x"); assert again.cfg["source"] == "media" and "source media" in again.commands(start=True)
    go(f, tmp_path)
def test_media_can_be_picked_before_it_plays(tmp_path):
    async def f(r):
        r.start("tv"); await r.tick(); await r.c.patch({"source": "media"}); assert await r.tick(5) == ("media", False) and r.want == "media" and [s["id"] for s in r.c.sources()][-1] == "media"
    go(f, tmp_path, auto_source=False)
def test_sounds_can_be_switched_off(tmp_path):
    async def f(r):
        got = []; send = r.c.engine.send
        async def spy(*l): got.extend(l); return await send(*l)
        r.c.engine.send = spy; await r.tick(); assert "chimes 1" in got; got.clear(); await r.c.patch({"chimes": False}); assert got == ["chimes 0"] and "chimes 0" in r.c.commands(start=True)
        got.clear(); await r.c.patch({"chimes": True}); assert got == ["chimes 1", "chime connect"]; got.clear(); await r.c.patch({"chimes": True}); assert not got
        for bad in (1, None, "on"):
            with pytest.raises(ValueError): await r.c.patch({"chimes": bad})
    go(f, tmp_path); (tmp_path/"c.json").write_text(json.dumps({"schema": pc.SCHEMA})); assert pc.Control(tmp_path/"c.json", "x").cfg["chimes"] is True
def test_picking_it_again_restarts_the_timer(tmp_path):
    async def f(r):
        await r.tick(); await r.c.patch({"source": "airplay"}); await r.tick(500); await r.c.patch({"source": "airplay"}); assert r.s.left() == 600 and await r.tick(599) == ("airplay", True)
        await r.c.patch({"source": "tv"}); assert r.s.left() == 600 and r.now() == ("tv", True); await r.c.patch({"auto_return": 1}); assert await r.tick(60) == ("tv", False)
    go(f, tmp_path)
def test_release_after_silence_stays_where_it_is(tmp_path):
    async def f(r):
        await r.tick(); await r.c.patch({"source": "airplay"}); assert await r.tick(600) == ("airplay", False); r.start("spotify"); assert await r.tick() == ("spotify", False)
    go(f, tmp_path)
def test_every_control_holds(tmp_path):
    async def f(r):
        await r.tick(); m = r.c.front.menu; m.clock = r.s.clock
        async def knob(): await m.turn(1); await m.press()
        for do, want in ((lambda: r.c.action("source_spotify"), "spotify"), (lambda: r.c.action("next_source"), "airplay"), (knob, "airplay"), (lambda: r.c.patch({"source": "bluetooth"}), "bluetooth")):
            await r.c.patch({"auto_source": True, "source": "tv"}); await r.c.patch({"auto_source": True}); assert not r.s.held
            await do(); assert r.now() == (want, True), want
    go(f, tmp_path)
def test_the_way_back_at_once(tmp_path):
    async def f(r):
        r.start("tv"); await r.tick()
        for back in ({"auto_source": True}, {"source": "auto"}):                          # the second is what older versions sent
            await r.c.patch({"source": "spotify"}); assert r.now()[1]; await r.c.patch(back); assert await r.tick() == ("tv", False) and r.want == "auto"
        await r.c.patch({"auto_source": False}); await r.c.action("source_auto"); assert r.c.cfg["auto_source"] and r.want == "auto"
        assert "source_auto" not in r.c.public()["actions"]
    go(f, tmp_path)
def test_switched_off_nothing_moves(tmp_path):
    async def f(r):
        r.start("spotify"); await r.tick(); await r.c.patch({"auto_source": False}); assert r.want == "spotify"        # stays with what is heard
        r.start("tv"); assert await r.tick(99999) == ("spotify", False); await r.c.patch({"source": "airplay"}); assert r.s.left() is None
        assert await r.tick(99999) == ("airplay", False) and r.want == "airplay"
        await r.c.patch({"auto_source": True}); assert await r.tick() == ("tv", False)
        await r.c.patch({"source": "airplay"}); await r.c.patch({"auto_source": False}); assert await r.tick(9999) == ("airplay", False)
    go(f, tmp_path)
def test_without_an_engine_nothing_plays(tmp_path):
    async def f(r):
        r.start("spotify"); await r.tick(); await r.c.patch({"source": "spotify"}); r.c.online = False; r.t += 600; r.s.step(); assert not r.s.held and not any(s["active"] for s in r.c.sources())
    go(f, tmp_path)

def test_list_and_status(tmp_path):
    async def f(r):
        r.start("tv"); r.start("airplay"); await r.tick(); p = r.c.public()
        assert p["sources"] == [{"id": k, "kind": k, "name": None, "active": k in ("tv", "airplay")} for k in ("tv", "airplay", "spotify", "bluetooth")]
        assert p["config"]["source"] == p["status"]["source"] == "airplay" and p["status"]["held"] is False and p["status"]["return_in"] is None and "auto" not in p["status"]
        await r.c.patch({"source": "spotify"}); assert r.c.public()["status"]["return_in"] == 600
    go(f, tmp_path)
def test_devices_take_the_place_of_bluetooth(tmp_path):
    async def f(r):
        await r.tick(); await r.s.set_devices([A, B]); assert [s["id"] for s in r.c.sources()] == ["tv", "airplay", "spotify", A["id"], B["id"]] and r.c.sources()[3] == {**A, "kind": "bluetooth"}
        await r.c.patch({"source": B["id"]}); assert r.want == "bluetooth" and r.now() == (B["id"], True)
        r.start("bluetooth"); await r.s.set_devices([A, {**B, "active": True}]); assert await r.tick(9999) == (B["id"], True) and r.c.public()["status"]["source"] == B["id"]
        await r.s.set_devices([A, B]); await r.tick(); assert r.s.left() == 600                    # the other device plays, not this one
        await r.c.patch({"auto_source": True}); await r.s.set_devices([{**A, "active": True}, B]); assert await r.tick() == (A["id"], False)
        await r.c.action("source_bluetooth"); assert r.now() == (A["id"], True); await r.c.action("next_source"); assert r.now()[0] == B["id"]; await r.c.action("next_source"); assert r.now()[0] == "tv"
        await r.s.set_devices([]); await r.c.action("source_bluetooth"); assert r.now()[0] == "tv"
        for bad in (A["id"], "bluetooth", "bt_x", "", None, 3, [], {}):
            with pytest.raises(ValueError): await r.c.patch({"source": bad})
        await r.c.patch({"trims": {"bluetooth": 3}}); assert "trim bluetooth 3" in r.c.commands()
    go(f, tmp_path)
def test_bluetooth_without_a_device(tmp_path):
    async def f(r):
        await r.tick(); await r.c.patch({"source": "bluetooth"}); assert r.want == "bluetooth" and r.now() == ("bluetooth", True) and r.s.left() == 600; await r.tick(500)
        await r.s.set_devices([A]); assert r.now() == (A["id"], True) and r.want == "bluetooth" and r.s.left() == 600                  # the phone gets the whole time
        await r.c.patch({"source": "tv"}); await r.c.patch({"source": "bluetooth"}); assert r.now() == (A["id"], True)
        await r.s.set_devices(None); assert not r.s.held; await r.c.patch({"source": "bluetooth"}); assert await r.tick(600) == ("bluetooth", False) and r.want == "auto"; r.start("tv"); assert await r.tick() == ("tv", False)
    go(f, tmp_path)
def test_vanishing_source_automatic(tmp_path):
    async def f(r):
        r.start("spotify"); await r.tick(); await r.s.set_devices([A]); await r.c.patch({"source": A["id"]}); assert r.want == "bluetooth"
        await r.s.set_devices([]); assert not r.s.held and r.want == "auto" and await r.tick() == ("spotify", False)
        r.on = []; await r.s.set_devices([{**A, "active": True}]); r.start("bluetooth"); assert await r.tick() == (A["id"], False)
        r.on = []; await r.s.set_devices([]); assert await r.tick() == ("tv", False)                      # never an id that isn't on the list
        assert r.c.public()["status"]["source"] == "tv"
    go(f, tmp_path)
def test_vanishing_source_manual(tmp_path):
    async def f(r):
        await r.s.set_devices([A, B]); await r.tick(); await r.c.patch({"source": A["id"]}); assert r.want == "bluetooth"; n = r.saved
        await r.s.set_devices([B]); assert r.now() == ("tv", False) and r.want == "tv" and r.saved > n
    go(f, tmp_path, auto_source=False)
def test_knob_survives_a_vanishing_device(tmp_path):
    async def f(r):
        await r.s.set_devices([A]); await r.tick(); m = r.c.front.menu; m.clock = r.s.clock
        await m.turn(-1); assert m.scene()[:2] == ("source", "Phone") and m.scene()[2:] == (3, 4); await r.s.set_devices([]); assert m.scene()[2:] == (-1, 3)
        r.t += 1; await m.tick(); assert r.now() == ("tv", False) and m.view == "home"
        await r.s.set_devices([A]); await m.turn(-1); await r.s.set_devices([]); await m.turn(1); assert m.scene()[1] == "AirPlay"
    go(f, tmp_path)
def test_names_of_strangers_are_harmless(tmp_path):
    L = lambda *names: list(sources.labels([{"id": k, "kind": k, "name": None} for k in sources.KINDS[:3]] + [{"id": f"bt_aabbccdd00{i:02}", "kind": "bluetooth", "name": n} for i, n in enumerate(names)], lambda k: i18n.t("source." + k)).values())[3:]
    assert L("Phone", "Tablet") == ["Phone", "Tablet"] and L("Phone", "phone") == ["Phone (0000)", "phone (0001)"]
    assert L("tv", "AUTO", "") == ["tv (0000)", "AUTO (0001)", "Bluetooth (0002)"] and L("<b>x</b>\n\x07") == ["<b>x</b>"] and len(L("x" * 500)[0]) == 40
    l = L("Phone", "Phone", "Phone (0000)", "Phone (0000)"); assert len(set(l)) == 4
def test_long_names_are_cut_for_the_display(tmp_path):
    import front, oled223 as o
    async def f(r):
        await r.s.set_devices([{**A, "name": "W" * 200}]); await r.tick(); await r.c.front.menu.turn(-1); sc = r.c.front.menu.scene()
        cut = o.cut(sc[1], o.font(*o.BIG), 112); assert cut.endswith("…") and o.width(cut, o.font(*o.BIG)) <= 112
        im = o.render(sc); assert not any(im.getpixel((x, y)) for x in range(6, 8) for y in range(24)) and front.render(sc).size == (256, 64)
    go(f, tmp_path)
def test_menu(tmp_path):
    async def f(r):
        r.start("tv"); await r.tick(); m = r.c.front.menu; m.clock = r.s.clock
        async def to(id):
            m.stack[-1]["i"] = [i.id for i in m.stack[-1]["items"]].index(id); await m.press()
        async def enter(): m.sleep(); await m.press(); await m.press(); await to("menu.sources")
        await enter(); assert [i.id for i in m.stack[-1]["items"]] == ["sources.auto", "sources.return"]
        await to("sources.auto"); assert not r.c.cfg["auto_source"] and m.item().value() == "off"; await m.press(); assert r.c.cfg["auto_source"]
        await to("sources.return"); assert m.view == "edit" and m.item().value() == "10 min"
        for n, v in ((1, 15), (-1, 10), (2, 20), (-3, 5), (-9, 1), (-1, 1), (50, 120), (1, 120)): await m.turn(n); assert r.c.cfg["auto_return"] == v
        await r.c.patch({"auto_return": 12, "source": "airplay"}); await m.turn(1); assert r.c.cfg["auto_return"] == 15
        await enter(); await to("sources.resume"); assert not r.s.held and m.item().id == "menu.sources"
    go(f, tmp_path)

@pytest.mark.parametrize("old,auto,source", [({"source": "auto"}, True, "tv"), ({"source": "spotify"}, False, "spotify"), ({"source": "tv"}, False, "tv"), ({}, True, "tv")])
def test_old_settings_are_migrated(tmp_path, old, auto, source):
    for schema in ({"schema": 2, "language": "en"}, {}):
        (tmp_path/"c.json").write_text(json.dumps({"volume": 20, **schema, **old})); c = pc.Control(tmp_path/"c.json", "x").cfg
        assert (c["auto_source"], c["source"], c["auto_return"], c["schema"], c["volume"]) == (auto, source, 10, pc.SCHEMA, 20)
def test_damaged_settings_and_devices_that_are_gone(tmp_path):
    for bad in ({"source": A["id"]}, {"source": "auto"}, {"source": 5}, {"auto_source": "yes"}, {"auto_return": 0}, {"auto_return": "x"}):
        (tmp_path/"c.json").write_text(json.dumps({"schema": 3, **bad})); c = pc.Control(tmp_path/"c.json", "x"); assert c.cfg["source"] == "tv" and c.cfg["auto_source"] is True and c.cfg["auto_return"] == 10 and not c.select.held
def test_start_file(tmp_path):
    async def f(r):
        line = lambda: next(l for l in r.c.commands(start=True) if l.startswith("source")); await r.s.set_devices([A])
        assert line() == "source auto"; await r.c.patch({"source": "spotify"}); assert line() == "source auto" and f"source spotify hold {r.s.number}" in r.c.commands()      # a hold isn't remembered
        await r.c.patch({"auto_source": False}); assert line() == "source spotify"; await r.c.patch({"source": A["id"]}); assert line() == "source tv"
    go(f, tmp_path)
def test_api_rejects_nonsense(tmp_path):
    async def f(r):
        await r.tick()
        for bad in ({"auto_source": 1}, {"auto_source": None}, {"auto_return": 0}, {"auto_return": 121}, {"auto_return": 2.5}, {"auto_return": True}, {"auto_return": "5"}, {"source": "tv", "auto_return": 0}):
            was = json.dumps(r.c.cfg), r.s.held
            with pytest.raises(ValueError): await r.c.patch(bad)
            assert (json.dumps(r.c.cfg), r.s.held) == was
        await r.c.patch({"auto_return": 1}); await r.c.patch({"auto_return": 120}); assert r.c.cfg["auto_return"] == 120
    go(f, tmp_path)

def test_mqtt(tmp_path):
    async def f(r):
        out = []; m = pc.Mqtt.__new__(pc.Mqtt); m.c, m.loop, m.last, m.up = r.c, asyncio.get_running_loop(), {}, True
        m.cl = type("Broker", (), {"publish": lambda s, t, v, retain=False: out.append((t, v))})(); r.c.mqtt = m
        found = lambda k: [json.loads(v) for t, v in out if t.endswith(f"/{k}/config")]; state = lambda k: [v for t, v in out if t == f"pisurround/state/{k}"]
        async def say(k, v): m.message(f"pisurround/set/{k}", v); await asyncio.sleep(.02)
        await r.tick(); m.discovery(); assert found("source")[0]["options"] == ["tv", "airplay", "spotify", "bluetooth"] and found("auto_source")[0]["command_topic"] == "pisurround/set/auto_source" and state("auto_source") == ["ON"]
        out.clear(); await r.s.set_devices([A, {**B, "name": "Phone"}]); assert found("source")[-1]["options"] == ["tv", "airplay", "spotify", "Phone (0011)", "Phone (0022)"]
        out.clear(); await r.c.broadcast(); assert not found("source")                                       # only if something changed
        await say("source", "Phone (0022)"); assert r.now() == (B["id"], True) and state("source")[-1] == "Phone (0022)"
        await say("auto_source", "ON"); assert not r.s.held; await say("auto_source", "OFF"); assert r.c.cfg["auto_source"] is False and state("auto_source")[-1] == "OFF"
        await say("source", "auto"); assert r.c.cfg["auto_source"] is True; await say("source", "nothing"); assert r.now() == ("tv", False)
        await say("source", "Phone (0011)"); out.clear(); await r.s.set_devices([]); assert found("source")[-1]["options"] == ["tv", "airplay", "spotify"] and state("source")[-1] == "tv"
        i, j = (next(n for n, (t, v) in enumerate(out) if t == x) for x in ("homeassistant/select/pisurround/source/config", "pisurround/state/source")); assert i < j
    go(f, tmp_path)
def test_quiet_clients_hear_about_it(tmp_path):
    async def f(r):
        got = []
        class W:
            async def send_str(self, m): got.append(json.loads(m))
        await r.tick(); await r.c.broadcast(False); r.c.quiet = {W(): "homeassistant"}; r.start("airplay"); await r.tick(); assert got[-1]["config"]["source"] == "airplay"
        n = len(got); await r.s.set_devices([A]); assert len(got) > n and got[-1]["sources"][-1]["name"] == "Phone"; await r.c.patch({"source": A["id"]}); await r.tick(); await r.c.broadcast(False); n = len(got)
        for _ in range(5): await r.tick(10); await r.c.broadcast(False)
        assert len(got) == n                                                                                 # the countdown is no reason to wake Home Assistant
        await r.tick(600); assert not got[-1]["status"]["held"]
    go(f, tmp_path)

def test_real_engine_switches_by_itself(tmp_path):
    """ALSA inputs that play from files: silence, then a tone, then silence. TV all the time, Spotify 1-2.5 s, AirPlay 2-2.5 s."""
    import numpy as np, time
    tone = lambda a, b: np.repeat((8000 * np.sin(np.arange(20 * 48000) * .05) * ((np.arange(20 * 48000) >= a * 48000) & (np.arange(20 * 48000) < b * 48000))).astype("<i2"), 2)
    conf = "</usr/share/alsa/alsa.conf>\n"
    for n, a, b in (("t", 0, 20), ("s", 1, 2.5), ("a", 2, 2.5)): tone(a, b).tofile(tmp_path/n); conf += f'pcm.{n}in {{ type file slave.pcm null file /dev/null infile {tmp_path/n} format raw }}\n'
    (tmp_path/"asound.conf").write_text(conf); s = str(tmp_path/"e.sock")
    p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "tin", "-a", "ain", "-s", "sin", "-b", "null", "-o", "null", "-S", s], env={**os.environ, "PISURROUND_DRY": "1", "ALSA_CONFIG_PATH": str(tmp_path/"asound.conf")})
    async def f():
        e = pc.Engine(s); seen = []; end = time.monotonic() + 8; forced = False
        while time.monotonic() < end:
            a = await e.send("status")
            if a:
                x = (a[0]["source"], a[0]["active"], tuple(a[0]["playing"]))
                if not seen or seen[-1] != x: seen.append(x)
                if not forced and x[0] == "tv" and "airplay" not in x[2] and any(q[0] == "airplay" for q in seen): forced = True; await e.send("source spotify"); await asyncio.sleep(.5); y = (await e.send("status"))[0]; assert y["source"] == "spotify" and not y["active"] and y["playing"] == ["tv"]; await e.send("source auto"); await asyncio.sleep(.3); assert (await e.send("status"))[0]["source"] == "tv"
            await asyncio.sleep(.1)
        order = [x[0] for i, x in enumerate(seen) if x[1] and (not i or [q for q in seen[:i] if q[1]][-1:] == [] or [q for q in seen[:i] if q[1]][-1][0] != x[0])]
        assert order[:3] == ["tv", "spotify", "airplay"] and order[-1] == "tv" and forced, seen
    try: asyncio.run(f())
    finally: p.terminate(); p.wait(5)

def test_real_engine_is_told_that_another_phone_took_over(tmp_path):
    """Bluetooth plays, then TV starts. Bluetooth has no pause, so only "started" can bring it back."""
    import numpy as np
    conf = "</usr/share/alsa/alsa.conf>\n"
    for n, a in (("t", 1), ("b", 0)):
        x = np.arange(20 * 48000); np.repeat((8000 * np.sin(x * .05) * (x >= a * 48000)).astype("<i2"), 2).tofile(tmp_path/n); conf += f'pcm.{n}in {{ type file slave.pcm null file /dev/null infile {tmp_path/n} format raw }}\n'
    (tmp_path/"asound.conf").write_text(conf); s = str(tmp_path/"e.sock")
    p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "tin", "-a", "null", "-s", "null", "-b", "bin", "-o", "null", "-S", s], env={**os.environ, "PISURROUND_DRY": "1", "ALSA_CONFIG_PATH": str(tmp_path/"asound.conf")})
    async def f():
        e = pc.Engine(s)
        async def until(k, n=60):
            for _ in range(n):
                a = await e.send("status")
                if a and a[0]["source"] == k and a[0]["active"]: return True
                await asyncio.sleep(.1)
        assert await until("bluetooth") and await until("tv"); assert set((await e.send("status"))[0]["playing"]) == {"tv", "bluetooth"}
        assert (await e.send("started spotify"))[0]["ok"] and not (await e.send("started nonsense"))[0]["ok"] and not (await e.send("started"))[0]["ok"]; await asyncio.sleep(.3); assert (await e.send("status"))[0]["source"] == "tv"
        assert (await e.send("started bluetooth"))[0]["ok"] and await until("bluetooth", 10); await asyncio.sleep(1); assert (await e.send("status"))[0]["source"] == "bluetooth"
        await e.send("started tv"); assert await until("tv", 10)
    try: asyncio.run(f())
    finally: p.terminate(); p.wait(5)
