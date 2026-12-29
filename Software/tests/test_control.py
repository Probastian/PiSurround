"""Starts the real engine with ALSA dummies and controls it through the real HTTP API."""
import asyncio, inspect, os, socket, subprocess, sys, json, time
import pytest
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
import pisurround_control as pc
from aiohttp.test_utils import TestClient, TestServer

async def until(f, limit=5):
    """Waits until f() is true, for at most limit seconds. Returns its last answer."""
    end = time.monotonic() + limit
    while True:
        r = f(); r = await r if inspect.isawaitable(r) else r
        if r or time.monotonic() > end: return r
        await asyncio.sleep(.02)
def ready(path, limit=10):
    """The socket answers before the sound card is open, and until then the engine rightly refuses to measure."""
    end = time.monotonic() + limit; st = None
    while time.monotonic() < end:
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(2); s.connect(path); s.sendall(b"status\n"); st = json.loads(s.makefile().readline())
            if st["out_open"] and st["tv_open"]: return
        except (OSError, ValueError): pass
        time.sleep(.02)
    raise AssertionError(f"engine not ready: {st}")

@pytest.fixture
def engine(tmp_path):
    s = str(tmp_path/"e.sock"); p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", s], env={**os.environ, "PISURROUND_DRY": "1"})
    try: ready(s); yield s, p
    finally: p.terminate(); code = p.wait(5)
    assert code == 0

def test_all_defaults_accepted_by_engine(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0])
        for name in c.cfg["profiles"]:
            c.cfg["profile"] = name; a = await c.engine.send(*c.commands()); assert a and all(x["ok"] for x in a), name
        st = (await c.engine.send("status"))[0]; assert st["out_open"] and st["tv_open"], st
        for bad in ("volume 13", "volume nan", "gain XX 1", "eq FL 10 1 100 1 1", "crossover 10", "nonsense", "delay FL 500"):
            assert not (await c.engine.send(bad))[0]["ok"], bad
    asyncio.run(go())

def test_http(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0])
        async with TestClient(TestServer(pc.make_app(c))) as cl:
            await until(lambda: c.online); s = await (await cl.get("/api/state")).json(); assert s["online"]
            assert (await cl.post("/api/set", json={"volume": 50, "profile": "night", "sound": {"lfe": -3}})).status == 200
            st = (await c.engine.send("status"))[0]; assert st["volume_db"] == -35
            for bad in ({"volume": 101}, {"volume": "9"}, {"source": "x"}, {"sound": {"gains": {"FL": 99}}}, {"sound": {"eq": {"FL": [{"f": 1, "g": 1, "q": 1}]}}}, {"room": {"width": 0}}, {"nothing": 1}, {"profile": "gone"}, {"language": "xx"}):
                before = json.dumps(c.cfg); r = await cl.post("/api/set", json=bad); assert r.status == 400, bad; assert json.dumps(c.cfg) == before, bad
            assert (await cl.post("/api/set", json={"volume": 9}, headers={"Origin": "http://evil.example"})).status == 403
            assert (await cl.post("/api/set", data='{"volume":9}', headers={"Content-Type": "text/plain"})).status == 415
            await cl.post("/api/action", json={"action": "mute"}); assert c.cfg["mute"]
            await cl.post("/api/action", json={"action": "volume_up"}); assert not c.cfg["mute"] and c.cfg["volume"] == 52
            assert (await cl.post("/api/test", json={"channel": "FC"})).status == 200
            assert "PiSurround" in await (await cl.get("/")).text()
            r = await cl.post("/api/set", json={"volume": 101}); assert await r.json() == {"ok": False, "error": "Expected a number between 0 and 100", "code": "error.range"}
            assert (await cl.post("/api/set", json={"language": "de"})).status == 200; s = await (await cl.get("/api/state")).json(); assert s["config"]["language"] == "de" and s["languages"] == {"en": "English", "de": "Deutsch"}
            r = await cl.post("/api/set", json={"volume": 101}); assert (await r.json())["error"] == "Zahl zwischen 0 und 100 erwartet"
            assert (await (await cl.get("/lang/de.json")).json())["profile.night"] == "Nacht" and (await cl.get("/lang/xx.json")).status == 404 and (await cl.get("/lang/..%2f..%2fi18n.json")).status == 404
        saved = json.loads((tmp_path/"c.json").read_text()); assert saved["profiles"]["night"]["lfe"] == -3
        assert pc.Control(tmp_path/"c.json", engine[0]).cfg["volume"] == 40
    asyncio.run(go())

def test_only_changes_are_sent_and_restart_restores_everything(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); await c.push(); log = []; real = c.engine.send
        async def spy(*l): log.append(l); return await real(*l)
        c.engine.send = spy; await c.patch({"volume": 30}); assert log == [("volume -45.0",)], log
        log.clear(); c.engine.w.close(); c.engine.w = None; await asyncio.gather(c.patch({"volume": 32}), c.patch({"volume": 34})); assert len(log[0]) > 80   # new connection: everything
        await c.set_compare(True); assert log[-1] == ("eqoff 1",); await c.set_compare(False)
        await c.patch({"lipsync": 80, "trims": {"spotify": -4}, "sound": {"night": 3, "bass": 5, "eq": {"FL": [{"f": 80, "g": 3, "q": .7, "t": 1}]}}}); assert c.online
        for bad in ({"lipsync": 300}, {"trims": {"x": 1}}, {"sound": {"night": 4}}, {"sound": {"night": True}}, {"sound": {"subsonic": 5}}, {"sound": {"eq": {"FL": [{"f": 80, "g": 3, "q": 1, "t": 3}]}}}):
            with pytest.raises(ValueError): await c.patch(bad)
        c.write()
    asyncio.run(go())

def test_old_config_is_upgraded(engine, tmp_path):
    async def go():
        old = json.loads(json.dumps(pc.DEFAULT)); [old.pop(k) for k in ("display", "trims", "lipsync", "language", "schema")]
        names = dict(zip(old["profiles"], ("Film", "Gaming", "Musik", "Party", "Nacht"))); old["profiles"] = {names[k]: v for k, v in old["profiles"].items()}; old["profiles"]["Mein Abend"] = json.loads(json.dumps(old["profiles"]["Party"]))
        old["profile"] = "Nacht"; old["setup"] = {"done": False, "step": "boxen"}; old["ir"] = {"0x1": "night"}
        for p in old["profiles"].values(): [p.pop(k) for k in ("bass", "treble", "dialog", "loudness", "night", "subsonic", "sub_invert")]
        old["profiles"]["Film"]["eq"]["FL"] = [{"f": 100, "g": -3, "q": 1}]; (tmp_path/"c.json").write_text(json.dumps(old))
        c = pc.Control(tmp_path/"c.json", engine[0]); a = await c.engine.send(*c.commands()); assert all(x["ok"] for x in a); await c.patch({"sound": {"bass": 2}})
        assert list(c.cfg["profiles"]) == ["movie", "gaming", "music", "party", "night", "Mein Abend"] and c.cfg["profile"] == "night" and c.cfg["language"] == "de"
        assert c.cfg["profiles"]["movie"]["eq"]["FL"][0]["f"] == 100 and c.cfg["setup"] == {"done": False, "step": "speakers"} and c.cfg["ir"] == {"0x1": "night"}
        c.write(); d = pc.Control(tmp_path/"c.json", engine[0]); assert d.cfg["profiles"] == c.cfg["profiles"] and d.cfg["profile"] == "night"
    asyncio.run(go())

def test_name_id_and_mqtt_settings(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); c.restart_mqtt = lambda: None     # no real broker needed
        async with TestClient(TestServer(pc.make_app(c))) as cl:
            async def put(**d): return (await cl.post("/api/set", json=d)).status
            assert await put(name="Living room") == 200 and await put(name="") == 400 and await put(name="<b>") == 400
            assert await put(mqtt={"host": "10.0.0.2", "port": 1883, "user": "u", "password": "secret"}) == 200
            text = await (await cl.get("/api/state")).text(); assert "secret" not in text and json.loads(text)["config"]["mqtt"]["password"] is True
            for bad in ({"host": "http://x"}, {"port": 0}, {"port": True}, {"user": 5}, {"topic": "x"}): assert await put(mqtt=bad) == 400, bad
            assert await put(mqtt={"user": "v"}) == 200 and c.cfg["mqtt"]["password"] == "secret"
            # Otherwise anyone on the Wi-Fi could have the password sent to a broker of their own
            assert await put(mqtt={"host": "10.0.0.66"}) == 200 and c.cfg["mqtt"]["password"] == ""
            ident = (await (await cl.get("/api/state")).json())["id"]; assert ident
        d = pc.Control(tmp_path/"c.json", engine[0]); assert d.cfg["id"] == ident and d.cfg["name"] == "Living room"
    asyncio.run(go())

def test_home_assistant_client_is_quiet_and_foreign_pages_stay_out(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0])
        async with TestClient(TestServer(pc.make_app(c))) as cl:
            for path in ("/ws", "/ws?client=homeassistant"):
                r = await cl.get(path, headers={"Origin": "http://evil.example", "Connection": "Upgrade", "Upgrade": "websocket"}); assert r.status == 403
            ha = await cl.ws_connect("/ws?client=homeassistant"); assert (await ha.receive_json())["config"]
            await asyncio.sleep(1)
            assert (await (await cl.get("/api/state")).json())["homeassistant"]["integration"] is True
            async def drain(t):
                n = []
                try:
                    while True: n.append(await ha.receive_json(timeout=t))
                except asyncio.TimeoutError: return n
            await drain(.5)
        # receive with a timeout closes the connection, so count directly to check for silence
        got = []; c.quiet = {type("W", (), {"send_str": lambda s, m: record(got, m)})(): "homeassistant"}
        c.online = True; c.status = {"source": "tv", "active": False}; await c.broadcast(False); got.clear()
        for i in range(5): c.status = {"source": "tv", "active": False, "level": i}; await c.broadcast(False)
        assert got == []
        c.status = {"source": "tv", "active": True}; await c.broadcast(False); assert len(got) == 1 and json.loads(got[0])["config"]
    async def record(l, m): l.append(m)
    asyncio.run(go())

def test_runaway_audio_device_cannot_block_the_machine(tmp_path):
    """A device that never waits: the engine must end itself (code 3)."""
    if os.geteuid(): pytest.skip("needs realtime rights")
    e = {k: v for k, v in os.environ.items() if k != "PISURROUND_DRY"}
    p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", str(tmp_path/"x.sock")], env=e)
    try: assert p.wait(20) == 3
    finally: p.kill()

def test_alignment():
    r = json.loads(json.dumps(pc.DEFAULT["room"])); r["listener"] = [0, 0]; r["speakers"] = {c: [1, 0] for c in pc.CH}; r["speakers"]["FL"] = [2, 0]
    a = pc.alignment(r); assert a["FL"]["delay"] == 0 and a["FR"]["delay"] == round(1/343*1000, 2) and a["FR"]["gain"] == -6.02

def test_channel_map_and_start_file(engine, tmp_path):
    """Channel swap from the wizard, and the commands the engine starts with before the control service is up."""
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); assert c.cfg["setup"] == {"done": False, "step": "language"}; await c.push()
        await c.patch({"map": [0, 1, 3, 2, 4, 5], "volume": 90, "setup": {"step": "speakers"}})
        async def swapped(): return (await c.engine.send("status"))[0]["map"] == [0, 1, 3, 2, 4, 5]
        assert await until(swapped)
        for bad in ({"map": [0, 1, 2, 3, 4, 4]}, {"map": [0, 1]}, {"map": [True, 0, 2, 3, 4, 5]}, {"map": "x"}, {"setup": {"step": "x"}}, {"setup": {"done": 1}}):
            with pytest.raises(ValueError): await c.patch(bad)
        assert not (await c.engine.send("map 0,1,2,3,4,4"))[0]["ok"]; await c.set_compare(True); c.write()
    asyncio.run(go()); f = tmp_path/"engine.start"; t = f.read_text(); assert "volume -40.0\n" in t and "eqoff 0" in t
    s = str(tmp_path/"f.sock"); p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", s, "-f", str(f)], env={**os.environ, "PISURROUND_DRY": "1"}, stderr=subprocess.PIPE, text=True)
    async def look():
        st = (await pc.Engine(s).send("status"))[0]; assert st["volume_db"] == -40 and st["map"] == [0, 1, 3, 2, 4, 5]
    try: ready(s); asyncio.run(look())
    finally: p.terminate(); assert "not understood" not in p.communicate()[1]

def test_existing_installation_skips_wizard(tmp_path):
    (tmp_path/"c.json").write_text(json.dumps({"volume": 20})); assert pc.Control(tmp_path/"c.json", "x").cfg["setup"]["done"]

def test_profiles_answer_to_translated_names(tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", "x"); c.save = lambda: None
        for name, key in (("Nacht", "night"), ("Movie", "movie"), ("musik", "music")): await c.patch({"profile": name}); assert c.cfg["profile"] == key
        await c.patch({"save_profile": "Night"}); assert c.cfg["profile"] == "night" and len(c.cfg["profiles"]) == 5       # overwrites the built-in one, no duplicate
        await c.patch({"save_profile": "Evening"}); await c.patch({"delete_profile": "Evening"}); assert "Evening" not in c.cfg["profiles"]
    asyncio.run(go())
def test_language_of_a_fresh_install(tmp_path, monkeypatch):
    assert pc.Control(tmp_path/"c.json", "x").cfg["language"] == "en"; monkeypatch.setenv("PISURROUND_LANG", "de"); assert pc.Control(tmp_path/"c.json", "x").cfg["language"] == "de"
    monkeypatch.setenv("PISURROUND_LANG", "xx"); assert pc.Control(tmp_path/"c.json", "x").cfg["language"] == "en"
def test_mqtt_names_are_translated_but_ids_are_not(tmp_path):
    import i18n
    m = pc.Mqtt.__new__(pc.Mqtt); m.c = pc.Control(tmp_path/"c.json", "x"); a = m.entities(); i18n.use("de"); b = m.entities()
    assert a.keys() == b.keys() and a[("number", "volume")]["name"] == "Volume" and b[("number", "volume")]["name"] == "Lautstärke" and a[("select", "profile")]["options"] == b[("select", "profile")]["options"]

def test_ceiling_above_0_db(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); c.save = lambda: None; await c.patch({"max_db": 12, "volume": 100})
        assert "maxvolume 12" in c.commands() and "volume 12.0" in c.commands() and all(a.get("ok") for a in await c.engine.send("maxvolume 12", "volume 12"))
        assert not (await c.engine.send("maxvolume 12.5"))[0].get("ok") and "volume -18.0" in c.commands(start=True)
        with pytest.raises(ValueError): await c.patch({"max_db": 12.5})
    asyncio.run(go())
