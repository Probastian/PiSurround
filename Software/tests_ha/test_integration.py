"""Home Assistant Core against the real control service and engine. See README.md for how to run it."""
import asyncio, ipaddress
import aiohttp, pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
P = "media_player.pisurround"

async def until(hass, check, sec=8):
    for _ in range(int(sec*20)):
        await hass.async_block_till_done()
        if check(): return
        await asyncio.sleep(.05)
    raise AssertionError({s.entity_id: s.state for s in hass.states.async_all()})
async def add(hass, device):
    f = await hass.config_entries.flow.async_init("pisurround", context={"source": config_entries.SOURCE_USER})
    assert f["type"] is FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(f["flow_id"], {"host": "127.0.0.1", "port": device.port})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done(); return r["result"]
def zc(port): return ZeroconfServiceInfo(ip_address=ipaddress.ip_address("127.0.0.1"), ip_addresses=[ipaddress.ip_address("127.0.0.1")], port=port, hostname="pi.local.", type="_pisurround._tcp.local.", name="PiSurround._pisurround._tcp.local.", properties={})
async def web(device, body):
    async with aiohttp.ClientSession() as s, s.post(f"http://127.0.0.1:{device.port}/api/set", json=body) as r: assert r.status == 200
async def raw(device):
    async with aiohttp.ClientSession() as s, s.get(f"http://127.0.0.1:{device.port}/api/state") as r: return await r.json()

async def test_player_controls_real_device(hass, device):
    e = await add(hass, device); s = hass.states.get(P); assert s and s.state == "idle", s
    assert s.attributes["source_list"] == ["TV", "AirPlay", "Spotify", "Bluetooth"] and "night" in s.attributes["sound_mode_list"]
    call = lambda svc, **d: hass.services.async_call("media_player", svc, {"entity_id": P, **d}, blocking=True)
    await call("volume_set", volume_level=.31); await until(hass, lambda: hass.states.get(P).attributes["volume_level"] == .31)
    await call("volume_up"); await until(hass, lambda: hass.states.get(P).attributes["volume_level"] == .33)
    await call("volume_mute", is_volume_muted=True); await until(hass, lambda: hass.states.get(P).attributes["is_volume_muted"])
    await call("select_source", source="Spotify"); await call("select_sound_mode", sound_mode="night")
    await until(hass, lambda: (a := hass.states.get(P).attributes)["source"] == "Spotify" and a["sound_mode"] == "night")
    c = (await raw(device))["config"]; assert (c["volume"], c["mute"], c["source"], c["profile"]) == (33, True, "spotify", "night")
    assert (await raw(device))["homeassistant"]["integration"]
    # a change in the web interface arrives without polling
    await web(device, {"volume": 12, "profile": "gaming"}); await until(hass, lambda: hass.states.get(P).attributes["volume_level"] == .12 and hass.states.get(P).attributes["sound_mode"] == "gaming", 2)
    with pytest.raises(HomeAssistantError): await e.runtime_data.send(volume=400)

async def test_other_entities(hass, device):
    await add(hass, device); reg = er.async_get(hass); ids = {x.unique_id.split("_", 1)[1]: x.entity_id for x in reg.entities.values() if x.platform == "pisurround"}
    assert set(ids) == {"player", "upmix", "center_level", "subwoofer_level", "rear_level", "tv_format", "sound_card", "night", "dialog", "bass", "treble", "auto_source"}
    await hass.services.async_call("number", "set_value", {"entity_id": ids["rear_level"], "value": 2.5}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": ids["upmix"], "option": "all"}, blocking=True)
    await until(hass, lambda: hass.states.get(ids["rear_level"]).state == "2.5" and hass.states.get(ids["upmix"]).state == "all")
    await hass.services.async_call("select", "select_option", {"entity_id": ids["night"], "option": "high"}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": ids["bass"], "value": 4}, blocking=True)
    await until(hass, lambda: hass.states.get(ids["night"]).state == "high" and float(hass.states.get(ids["bass"]).state) == 4)
    p = (await raw(device))["config"]; g = p["profiles"][p["profile"]]["gains"]; assert g["RL"] == g["RR"] == 2.5
    assert hass.states.get(ids["sound_card"]).state == "off"; await until(hass, lambda: hass.states.get(ids["tv_format"]).state == "pcm")

async def test_automatic_source_is_a_switch(hass, device):
    await add(hass, device); sw = er.async_get(hass).async_get_entity_id("switch", "pisurround", f"{(await raw(device))['id']}_auto_source"); assert hass.states.get(sw).state == "on"
    pick = lambda s: hass.services.async_call("media_player", "select_source", {"entity_id": P, "source": s}, blocking=True); turn = lambda on: hass.services.async_call("switch", f"turn_{on}", {"entity_id": sw}, blocking=True)
    await pick("AirPlay"); s = await raw(device); assert s["status"]["held"] and s["config"]["source"] == "airplay"; await turn("on"); assert not (await raw(device))["status"]["held"]
    await turn("off"); await until(hass, lambda: hass.states.get(sw).state == "off"); await pick("Spotify"); s = await raw(device); assert not s["status"]["held"] and s["config"]["source"] == "spotify"
    await pick("Auto"); await until(hass, lambda: hass.states.get(sw).state == "on")                  # automations made for older versions

async def test_bluetooth_devices_are_sources(hass, device):
    e = await add(hass, device); c = e.runtime_data; d = await raw(device); sent = []
    async def send(**v): sent.append(v)
    c.send = send; bt = lambda i, n, on=False: {"id": f"bt_aabbccdd00{i}", "kind": "bluetooth", "name": n, "active": on}
    def show(*l, **status): c.async_set_updated_data({**d, "sources": [*d["sources"][:3], *l], "config": {**d["config"], "source": status.get("source", "tv")}, "status": {**d["status"], **status}, "track": {"title": "Song", "artist": "", "album": ""}})
    show(bt(11, "Phone", True), source="bt_aabbccdd0011", active=True); await hass.async_block_till_done(); a = hass.states.get(P).attributes
    assert a["source_list"] == ["TV", "AirPlay", "Spotify", "Phone"] and a["source"] == a["app_name"] == "Phone"
    show(bt(11, "Phone"), bt(22, "phone"), bt(33, "TV")); await hass.async_block_till_done(); l = hass.states.get(P).attributes["source_list"]; assert l[3:] == ["Phone (0011)", "phone (0022)", "TV (0033)"]
    await hass.services.async_call("media_player", "select_source", {"entity_id": P, "source": "phone (0022)"}, blocking=True); assert sent == [{"source": "bt_aabbccdd0022"}]
    show(); await hass.async_block_till_done(); assert hass.states.get(P).attributes["source_list"] == ["TV", "AirPlay", "Spotify"]

async def test_device_with_an_older_version(hass, device):
    e = await add(hass, device); d = await raw(device); del d["sources"]; d["config"]["source"] = "auto"; e.runtime_data.async_set_updated_data(d); await hass.async_block_till_done()
    a = hass.states.get(P).attributes; assert a["source_list"] == ["TV", "AirPlay", "Spotify", "Bluetooth"] and a.get("source") is None

async def test_restart_and_unload(hass, device):
    e = await add(hass, device); e.runtime_data.retry_min = 1
    device.stop(); await until(hass, lambda: hass.states.get(P).state == "unavailable")
    with pytest.raises(HomeAssistantError): await e.runtime_data.send(volume=5)
    await asyncio.to_thread(device.start); await until(hass, lambda: hass.states.get(P).state == "idle", 20)
    assert await hass.config_entries.async_unload(e.entry_id); await hass.async_block_till_done()
    assert e.state is ConfigEntryState.NOT_LOADED and hass.states.get(P).state == "unavailable"
    await asyncio.sleep(.3); assert not (await raw(device))["homeassistant"]["integration"]

async def test_engine_stopped_means_unavailable(hass, device):
    await add(hass, device); device.p[0].terminate(); device.p[0].wait(5); await until(hass, lambda: hass.states.get(P).state == "unavailable")

async def test_discovery_and_duplicates(hass, device):
    r = await hass.config_entries.flow.async_init("pisurround", context={"source": "zeroconf"}, data=zc(device.port)); assert r["step_id"] == "confirm"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {}); assert r["type"] is FlowResultType.CREATE_ENTRY and r["title"] == "PiSurround"; await hass.async_block_till_done()
    r = await hass.config_entries.flow.async_init("pisurround", context={"source": "zeroconf"}, data=zc(device.port)); assert r["reason"] == "already_configured"

async def test_errors_and_reconfigure(hass, device):
    f = await hass.config_entries.flow.async_init("pisurround", context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(f["flow_id"], {"host": "127.0.0.1", "port": 1}); assert r["errors"] == {"base": "cannot_connect"}
    r = await hass.config_entries.flow.async_configure(f["flow_id"], {"host": "127.0.0.1", "port": device.port}); e = r["result"]; await hass.async_block_till_done()
    f = await hass.config_entries.flow.async_init("pisurround", context={"source": "reconfigure", "entry_id": e.entry_id}); r = await hass.config_entries.flow.async_configure(f["flow_id"], {"host": "127.0.0.2", "port": device.port})
    assert r["reason"] == "reconfigure_successful" and e.data["host"] == "127.0.0.2"; await hass.async_block_till_done()

async def test_track_details(hass, device):
    e = await add(hass, device); c = e.runtime_data; d = await raw(device); assert d["track"] is None
    c.async_set_updated_data({**d, "status": {**d["status"], "active": True, "source": "spotify"}, "track": {"title": "Song", "artist": "Who", "album": "LP"}}); await hass.async_block_till_done()
    a = hass.states.get(P).attributes; assert (a["media_title"], a["media_artist"], a["media_album_name"], a["app_name"]) == ("Song", "Who", "LP", "Spotify") and "entity_picture" not in a

async def test_cover(hass, device, hass_client):
    """The real way of a cover: Shairport Sync's packets, the device, Home Assistant, a browser."""
    import socket
    e = await add(hass, device); c = e.runtime_data; web = await hass_client(); png = b"\x89PNG\r\n\x1a\n" + b"x" * 100000
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); n = 64976; send = lambda b: s.sendto(b, ("127.0.0.1", device.meta))
    for i in (0, 1): send(b"ssncchnk" + bytes([0, 0, 0, i, 0, 0, 0, 2]) + b"ssncPICT" + png[i*n:(i+1)*n])
    for b in (b"ssncmdst", b"coreminmSong", b"ssncmden"): send(b)
    # nothing plays on this device, so its state is changed here, but the picture is the real one
    import hashlib; i = hashlib.sha256(png).hexdigest()[:32]; d = await raw(device)
    show = lambda cover: c.async_set_updated_data({**d, "status": {**d["status"], "active": True, "source": "airplay"}, "track": {"title": "Song", "artist": "", "album": "", "cover": cover}})
    show(i); await hass.async_block_till_done(); p = hass.states.get(P).attributes["entity_picture"]; assert p.startswith("/api/media_player_proxy/") and i in p
    r = await web.get(p); assert r.status == 200 and r.content_type == "image/png" and await r.read() == png
    show("0" * 32); await hass.async_block_till_done(); assert (await web.get(hass.states.get(P).attributes["entity_picture"])).status != 200            # already gone

async def test_cover_from_a_hostile_device(hass, device, aiohttp_server):
    from aiohttp import web; from custom_components.pisurround.api import PiSurroundClient; from homeassistant.helpers.aiohttp_client import async_get_clientsession
    async def cover(r):
        k = r.match_info["k"]
        if k == "away": raise web.HTTPFound("/api/cover/good")
        return web.Response(body=b"x" * (4 << 20 if k == "big" else 9), content_type="text/html" if k == "page" else "image/svg+xml" if k == "svg" else "image/jpeg")
    app = web.Application(); app.router.add_get("/api/cover/{k}", cover); s = await aiohttp_server(app); c = PiSurroundClient(async_get_clientsession(hass), "127.0.0.1", s.port)
    assert await c.cover("good") == (b"x" * 9, "image/jpeg")
    for k in ("away", "page", "svg", "big"): assert await c.cover(k) == (None, None), k

async def test_update_only_with_permission_from_the_device(hass, image):
    e = await add(hass, image); u = "update.pisurround_update"; await until(hass, lambda: hass.states.get(u)); s = hass.states.get(u); assert s.state == "unknown" and s.attributes["installed_version"] == "1.6.0" and s.attributes["latest_version"] is None and not s.attributes["supported_features"] & 1
    with pytest.raises(HomeAssistantError): await hass.services.async_call("update", "install", {"entity_id": u}, blocking=True)
    async def ask(**d):
        async with aiohttp.ClientSession() as c, c.post(f"http://127.0.0.1:{image.port}/api/update", json=d) as r: assert r.status == 200, await r.text()
    await ask(op="enable", on=True); await until(hass, lambda: hass.states.get(u).state == "off"); await ask(op="check"); await until(hass, lambda: hass.states.get(u).state == "on"); s = hass.states.get(u)
    assert s.attributes["latest_version"] == "9.9.0" and s.attributes["release_url"] == "https://github.com/example/pisurround/releases"; assert "Show the version" in await hass.data["update"].get_entity(u).async_release_notes()
    await hass.services.async_call("update", "install", {"entity_id": u}, blocking=True); await until(hass, lambda: hass.states.get(u).attributes["in_progress"]); await until(hass, lambda: hass.states.get(u).state == "off" and hass.states.get(u).attributes["installed_version"] == "9.9.0")

# --- Voice -------------------------------------------------------------------------
# A real device service with a simulated microphone. The assistant is simulated too: only the way of the sound, the states and the answers count here.
def wav(sec=.5, rate=16000):
    import io, wave
    b = io.BytesIO(); w = wave.open(b, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b"\x10\x20" * int(sec * rate)); w.close(); return b.getvalue()
class Stream:
    async def async_stream_result(self): d = wav(); yield d[:1000]; yield d[1000:]
async def voice(device, op, **d):
    async with aiohttp.ClientSession() as s, s.post(f"http://127.0.0.1:{device.port}/api/voice", json={"op": op, **d}) as r: return await r.json()

@pytest.fixture
def mic(tmp_path, monkeypatch):
    """Before the device starts: a microphone, and a card with debug.txt, because nobody can press the knob here."""
    a, s = tmp_path/"asound/card1/pcm0c", tmp_path/"snd"; a.mkdir(parents=True); s.mkdir(); (s/"pcmC1D0c").touch(); (tmp_path/"asound/cards").write_text(" 1 [Microphone     ]: USB-Audio - Desk Microphone\n"); (tmp_path/"loud").touch()
    root = __file__.rsplit("/", 2)[0]
    for k, v in {"PISURROUND_ASOUND": tmp_path/"asound", "PISURROUND_SND": s, "PISURROUND_ARECORD": f"{root}/tests/fake_arecord.py", "FAKE_ARGS": tmp_path/"args", "FAKE_LOUD": tmp_path/"loud", "PISURROUND_ANNOUNCE_SOCKET": tmp_path/"announce.sock", "PISURROUND_DEBUG": "/usr/bin/env"}.items(): monkeypatch.setenv(k, str(v))
    return tmp_path

@pytest.fixture
async def voiced(hass, mic, device):
    """Set up through the dialog, like somebody would do it."""
    heard = bytearray()
    async def announce(r, w):
        while b := await r.read(65536): heard.extend(b)
        w.close()
    srv = await asyncio.start_unix_server(announce, str(mic/"announce.sock")); e = await add(hass, device); await until(hass, lambda: e.runtime_data.data["voice"]["mics"])
    f = await hass.config_entries.options.async_init(e.entry_id); assert f["type"] is FlowResultType.FORM and f["step_id"] == "voice"
    f = await hass.config_entries.options.async_configure(f["flow_id"], {})
    for _ in range(50):
        if f["type"] is FlowResultType.CREATE_ENTRY: break
        await asyncio.sleep(.1); f = await hass.config_entries.options.async_configure(f["flow_id"])
    assert f["type"] is FlowResultType.CREATE_ENTRY and len(e.options["voice_token"]) > 40; await hass.async_block_till_done(); yield e, heard; srv.close()
E_ID = "assist_satellite.pisurround_voice"

async def test_voice_question_and_answer(hass, voiced, device, monkeypatch):
    from homeassistant.components.assist_pipeline import PipelineEvent as Ev, PipelineEventType as T
    from homeassistant.components.assist_satellite import entity as sat
    import custom_components.pisurround.assist_satellite as mod
    e, heard = voiced; stages, sound, again = [], [], asyncio.Event(); wait = asyncio.Event()
    async def pipeline(hass, *, event_callback, stt_stream, start_stage, **k):
        stages.append(str(start_stage)); assert k["tts_audio_output"]["preferred_sample_rate"] == 48000; event_callback(Ev(T.RUN_START, {"tts_output": {"token": "x"}}))
        if start_stage == "wake_word":
            event_callback(Ev(T.WAKE_WORD_START))
            if len(stages) > 1: again.set(); await asyncio.Event().wait()
            sound.append(await anext(stt_stream)); event_callback(Ev(T.WAKE_WORD_END, {}))
        event_callback(Ev(T.STT_START, {})); sound.append(await anext(stt_stream)); await wait.wait(); event_callback(Ev(T.STT_END, {"stt_output": {"text": "hi"}})); event_callback(Ev(T.INTENT_START))
        event_callback(Ev(T.INTENT_END, {"intent_output": {"continue_conversation": len(stages) == 1}})); event_callback(Ev(T.TTS_START, {})); event_callback(Ev(T.TTS_END, {"tts_output": {"token": "x"}})); event_callback(Ev(T.RUN_END))
    monkeypatch.setattr(sat, "async_pipeline_from_audio_stream", pipeline); monkeypatch.setattr(mod.tts, "async_get_stream", lambda h, t: Stream())
    await hass.config_entries.async_reload(e.entry_id); await until(hass, lambda: (s := hass.states.get(E_ID)) and s.state == "listening" and len(sound) == 2)
    assert (await raw(device))["voice"]["state"] == "listening" and len(sound[1]) == 3200; wait.set(); await until(hass, lambda: again.is_set(), 15)
    assert stages == ["wake_word", "stt", "wake_word"]                    # the answer was a question, so the second round needed no wake word
    assert abs(len(heard) - 2 * 48000 * 4 * .5) < 4000; s = await raw(device); assert s["voice"]["state"] == "idle" and s["voice"]["peer"] == "127.0.0.1"

async def test_voice_without_a_wake_word_and_announcements(hass, voiced, device, monkeypatch):
    """With the real pipeline of Home Assistant, which has no engines here. The announcement comes in the middle of it."""
    from homeassistant.components.assist_satellite import AssistSatelliteAnnouncement as A
    import custom_components.pisurround.assist_satellite as mod
    e, heard = voiced; await until(hass, lambda: (s := hass.states.get(E_ID)) and s.state == "idle"); s = {}
    for _ in range(50):
        s = (await raw(device))["voice"]
        if s["state"] == "trouble": break
        await asyncio.sleep(.1)
    assert s["state"] == "trouble" and not (await raw(device))["mic"]["sending"]                            # nobody would listen, so nothing is sent
    ent = hass.data["assist_satellite"].get_entity(E_ID); monkeypatch.setattr(mod.tts, "async_get_stream", lambda h, t: Stream())
    async def resolve(message, media_id, preannounce_media_id=None): return A(message, "http://x", "x", "token", "tts")
    monkeypatch.setattr(ent, "_resolve_announcement_media_id", resolve); await hass.services.async_call("assist_satellite", "announce", {"entity_id": E_ID, "message": "Dinner", "preannounce": False}, blocking=True)
    assert abs(len(heard) - 48000 * 4 * .5) < 4000 and hass.states.get(E_ID).state == "idle"
    ids = {x.unique_id.split("-", 1)[1] for x in er.async_get(hass).entities.values() if x.platform == "pisurround" and "-" in x.unique_id}; assert ids == {"pipeline", "vad_sensitivity"}
    from custom_components.pisurround.diagnostics import async_get_config_entry_diagnostics as diag
    assert e.options["voice_token"] not in str(await diag(hass, e))

async def test_voice_taken_back(hass, voiced, device):
    """At the device or in the web interface, by anybody and at once. Later in Home Assistant, the entities go."""
    e, _ = voiced; await until(hass, lambda: hass.states.get(E_ID) and hass.states.get(E_ID).state != "unavailable"); t = e.options["voice_token"]
    await voice(device, "remove"); await until(hass, lambda: hass.states.get(E_ID).state == "unavailable"); assert not (await voice(device, "check", token=t))["valid"]
    f = await hass.config_entries.options.async_init(e.entry_id); assert f["type"] is FlowResultType.MENU
    f = await hass.config_entries.options.async_configure(f["flow_id"], {"next_step_id": "remove"}); assert f["type"] is FlowResultType.CREATE_ENTRY and not e.options
    await hass.async_block_till_done(); assert hass.states.get(E_ID) is None and not [x for x in er.async_get(hass).entities.values() if x.domain == "assist_satellite"]

async def test_voice_needs_a_microphone_and_consent(hass, image):
    e = await add(hass, image); f = await hass.config_entries.options.async_init(e.entry_id); f = await hass.config_entries.options.async_configure(f["flow_id"], {})
    assert f["type"] is FlowResultType.ABORT and f["reason"] == "rejected" and "microphone" in f["description_placeholders"]["error"]; assert not (await raw(image))["voice"]["paired"]
