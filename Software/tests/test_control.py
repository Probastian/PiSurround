"""Startet die echte Engine mit ALSA-Attrappen und steuert sie über die echte HTTP-API."""
import asyncio, os, subprocess, sys, json
import pytest
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
import pisurround_control as pc
from aiohttp.test_utils import TestClient, TestServer

@pytest.fixture
def engine(tmp_path):
    s = str(tmp_path/"e.sock"); p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", s], env={**os.environ, "PISURROUND_DRY": "1"})
    for _ in range(50):
        if os.path.exists(s): break
        import time; time.sleep(.05)
    yield s, p
    p.terminate(); assert p.wait(5) == 0

def test_all_defaults_accepted_by_engine(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0])
        for name in c.cfg["profiles"]:
            c.cfg["profile"] = name; a = await c.engine.send(*c.commands()); assert a and all(x["ok"] for x in a), name
        st = (await c.engine.send("status"))[0]; assert st["out_open"] and st["tv_open"], st
        for bad in ("volume 5", "volume nan", "gain XX 1", "eq FL 9 1 100 1 1", "crossover 10", "quatsch", "delay FL 500"):
            assert not (await c.engine.send(bad))[0]["ok"], bad
    asyncio.run(go())

def test_http(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0])
        async with TestClient(TestServer(pc.make_app(c))) as cl:
            await asyncio.sleep(.4); s = await (await cl.get("/api/state")).json(); assert s["online"]
            assert (await cl.post("/api/set", json={"volume": 50, "profile": "Nacht", "sound": {"lfe": -3}})).status == 200
            st = (await c.engine.send("status"))[0]; assert st["volume_db"] == -35
            for bad in ({"volume": 101}, {"volume": "9"}, {"source": "x"}, {"sound": {"gains": {"FL": 99}}}, {"sound": {"eq": {"FL": [{"f": 1, "g": 1, "q": 1}]}}}, {"room": {"width": 0}}, {"nix": 1}, {"profile": "weg"}):
                before = json.dumps(c.cfg); r = await cl.post("/api/set", json=bad); assert r.status == 400, bad; assert json.dumps(c.cfg) == before, bad
            assert (await cl.post("/api/set", json={"volume": 9}, headers={"Origin": "http://evil.example"})).status == 403
            assert (await cl.post("/api/set", data='{"volume":9}', headers={"Content-Type": "text/plain"})).status == 415
            await cl.post("/api/action", json={"action": "mute"}); assert c.cfg["mute"]
            await cl.post("/api/action", json={"action": "volume_up"}); assert not c.cfg["mute"] and c.cfg["volume"] == 52
            assert (await cl.post("/api/test", json={"channel": "FC"})).status == 200
            assert "PiSurround" in await (await cl.get("/")).text()
        saved = json.loads((tmp_path/"c.json").read_text()); assert saved["profiles"]["Nacht"]["lfe"] == -3
        assert pc.Control(tmp_path/"c.json", engine[0]).cfg["volume"] == 40
    asyncio.run(go())

def test_only_changes_are_sent_and_restart_restores_everything(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); await c.push(); log = []; real = c.engine.send
        async def spy(*l): log.append(l); return await real(*l)
        c.engine.send = spy; await c.patch({"volume": 30}); assert log == [("volume -45.0",)], log
        log.clear(); c.engine.w.close(); c.engine.w = None; await asyncio.gather(c.patch({"volume": 32}), c.patch({"volume": 34})); assert len(log[0]) > 80   # neue Verbindung: alles
        await c.set_compare(True); assert log[-1] == ("eqoff 1",); await c.set_compare(False)
        await c.patch({"lipsync": 80, "trims": {"spotify": -4}, "sound": {"night": 3, "bass": 5, "eq": {"FL": [{"f": 80, "g": 3, "q": .7, "t": 1}]}}}); assert c.online
        for bad in ({"lipsync": 300}, {"trims": {"x": 1}}, {"sound": {"night": 4}}, {"sound": {"night": True}}, {"sound": {"subsonic": 5}}, {"sound": {"eq": {"FL": [{"f": 80, "g": 3, "q": 1, "t": 3}]}}}):
            with pytest.raises(ValueError): await c.patch(bad)
        c.write()
    asyncio.run(go())

def test_old_config_is_upgraded(engine, tmp_path):
    async def go():
        old = json.loads(json.dumps(pc.DEFAULT)); [old.pop(k) for k in ("display", "trims", "lipsync")]
        for p in old["profiles"].values(): [p.pop(k) for k in ("bass", "treble", "dialog", "loudness", "night", "subsonic", "sub_invert")]
        old["profiles"]["Film"]["eq"]["FL"] = [{"f": 100, "g": -3, "q": 1}]; (tmp_path/"c.json").write_text(json.dumps(old))
        c = pc.Control(tmp_path/"c.json", engine[0]); a = await c.engine.send(*c.commands()); assert all(x["ok"] for x in a); await c.patch({"sound": {"bass": 2}})
    asyncio.run(go())

def test_name_id_and_mqtt_settings(engine, tmp_path):
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); c.restart_mqtt = lambda: None     # kein echter Broker nötig
        async with TestClient(TestServer(pc.make_app(c))) as cl:
            async def put(**d): return (await cl.post("/api/set", json=d)).status
            assert await put(name="Wohnzimmer") == 200 and await put(name="") == 400 and await put(name="<b>") == 400
            assert await put(mqtt={"host": "10.0.0.2", "port": 1883, "user": "u", "password": "geheim"}) == 200
            text = await (await cl.get("/api/state")).text(); assert "geheim" not in text and json.loads(text)["config"]["mqtt"]["password"] is True
            for bad in ({"host": "http://x"}, {"port": 0}, {"port": True}, {"user": 5}, {"topic": "x"}): assert await put(mqtt=bad) == 400, bad
            assert await put(mqtt={"user": "v"}) == 200 and c.cfg["mqtt"]["password"] == "geheim"
            # Sonst könnte jeder im WLAN das Passwort an einen eigenen Broker schicken lassen
            assert await put(mqtt={"host": "10.0.0.66"}) == 200 and c.cfg["mqtt"]["password"] == ""
            ident = (await (await cl.get("/api/state")).json())["id"]; assert ident
        d = pc.Control(tmp_path/"c.json", engine[0]); assert d.cfg["id"] == ident and d.cfg["name"] == "Wohnzimmer"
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
        # receive mit Zeitlimit schliesst die Verbindung, darum für die Ruheprüfung direkt zählen
        got = []; c.quiet = {type("W", (), {"send_str": lambda s, m: record(got, m)})(): "homeassistant"}
        c.online = True; c.status = {"source": "tv", "active": False}; await c.broadcast(False); got.clear()
        for i in range(5): c.status = {"source": "tv", "active": False, "level": i}; await c.broadcast(False)
        assert got == []
        c.status = {"source": "tv", "active": True}; await c.broadcast(False); assert len(got) == 1 and json.loads(got[0])["config"]
    async def record(l, m): l.append(m)
    asyncio.run(go())

def test_runaway_audio_device_cannot_block_the_machine(tmp_path):
    """Gerät, das nie wartet: die Engine muss sich selbst beenden (Code 3)."""
    if os.geteuid(): pytest.skip("braucht Echtzeitrechte")
    e = {k: v for k, v in os.environ.items() if k != "PISURROUND_DRY"}
    p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", str(tmp_path/"x.sock")], env=e)
    try: assert p.wait(20) == 3
    finally: p.kill()

def test_alignment():
    r = json.loads(json.dumps(pc.DEFAULT["room"])); r["listener"] = [0, 0]; r["speakers"] = {c: [1, 0] for c in pc.CH}; r["speakers"]["FL"] = [2, 0]
    a = pc.alignment(r); assert a["FL"]["delay"] == 0 and a["FR"]["delay"] == round(1/343*1000, 2) and a["FR"]["gain"] == -6.02

def test_channel_map_and_start_file(engine, tmp_path):
    """Kanaltausch aus dem Assistenten und Befehle, mit denen die Engine ohne Steuerung startet."""
    async def go():
        c = pc.Control(tmp_path/"c.json", engine[0]); assert c.cfg["setup"] == {"done": False, "step": "name"}; await c.push()
        await c.patch({"map": [0, 1, 3, 2, 4, 5], "volume": 90, "setup": {"step": "boxen"}}); await asyncio.sleep(.1); assert (await c.engine.send("status"))[0]["map"] == [0, 1, 3, 2, 4, 5]
        for bad in ({"map": [0, 1, 2, 3, 4, 4]}, {"map": [0, 1]}, {"map": [True, 0, 2, 3, 4, 5]}, {"map": "x"}, {"setup": {"step": "x"}}, {"setup": {"done": 1}}):
            with pytest.raises(ValueError): await c.patch(bad)
        assert not (await c.engine.send("map 0,1,2,3,4,4"))[0]["ok"]; await c.set_compare(True); c.write()
    asyncio.run(go()); f = tmp_path/"engine.start"; t = f.read_text(); assert "volume -40.0\n" in t and "eqoff 0" in t
    s = str(tmp_path/"f.sock"); p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", s, "-f", str(f)], env={**os.environ, "PISURROUND_DRY": "1"}, stderr=subprocess.PIPE, text=True)
    async def look():
        await asyncio.sleep(.6); st = (await pc.Engine(s).send("status"))[0]; assert st["volume_db"] == -40 and st["map"] == [0, 1, 3, 2, 4, 5]
    try: asyncio.run(look())
    finally: p.terminate(); assert "nicht verstanden" not in p.communicate()[1]

def test_existing_installation_skips_wizard(tmp_path):
    (tmp_path/"c.json").write_text(json.dumps({"volume": 20})); assert pc.Control(tmp_path/"c.json", "x").cfg["setup"]["done"]
