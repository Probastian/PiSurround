"""Media from Home Assistant: real ffmpeg and real control service, a stand-in for the sockets of the engine."""
import asyncio, subprocess
import pytest
from aiohttp import web
from homeassistant.components.media_player import MediaPlayerEntityFeature as F
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from test_integration import P, add, raw, until
SECOND = 192000

class Speaker:
    """Takes sound as fast as it is played, like the engine."""
    def __init__(self): self.got = []; self.open = 0
    async def client(self, r, w):
        n = len(self.got); self.got.append(b""); self.open += 1
        try:
            while d := await r.read(SECOND//50): self.got[n] += d; await asyncio.sleep(len(d)/SECOND)
        except OSError: pass
        self.open -= 1; w.close()

def tone(path, sec, *more): subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=440:d={sec}", *more, str(path)], check=True)
def running(): return subprocess.run(["pgrep", "-x", "ffmpeg"], capture_output=True, text=True).stdout.split()

@pytest.fixture
async def play(hass, device, tmp_path):
    s = {k: Speaker() for k in ("media", "announce")}; servers = [await asyncio.start_unix_server(s[k].client, device.d/f"{k}.sock", limit=8192) for k in s]
    media = tmp_path/"media"; media.mkdir(); hass.config.media_dirs = {"local": str(media)}
    tone(media/"Long.mp3", 20, "-metadata", "title=Sine", "-metadata", "artist=Who"); tone(media/"ding.wav", 1); (media/"broken.mp3").write_text("nothing to hear" * 99); (media/"picture.png").write_bytes(b"x")
    async def radio(r):
        a = web.StreamResponse(headers={"icy-name": "My Station", "icy-metaint": "8000", "Content-Type": "audio/mpeg"}); await a.prepare(r); d = (media/"Long.mp3").read_bytes(); n = 0
        try:
            while True:
                for i in range(0, len(d) - 8000, 8000): n += 1; await a.write(d[i:i + 8000] + b"\x03" + (b"StreamTitle='Band - Song %d';" % (n//4)).ljust(48, b"\0")); await asyncio.sleep(.2)
        except OSError: pass
        return a
    app = web.Application(); app.router.add_get("/radio", radio); app.router.add_get("/station.m3u", lambda r: web.Response(text=f"#EXTM3U\n#EXTINF:-1,x\nhttp://127.0.0.1:{port}/radio\n")); app.router.add_static("/", media)
    run = web.AppRunner(app); await run.setup(); site = web.TCPSite(run, "127.0.0.1", 0); await site.start(); port = site._server.sockets[0].getsockname()[1]
    assert await async_setup_component(hass, "media_source", {}); e = await add(hass, device)
    async def call(service, **d): await hass.services.async_call("media_player", service, {"entity_id": P, **d}, blocking=True)
    async def go(id, **d): await call("play_media", media_content_id=id if "://" in id else f"media-source://media_source/local/{id}", media_content_type="music", **d)
    go.call, go.s, go.entry, go.web = call, s, e, f"http://127.0.0.1:{port}/"; go.state = lambda: hass.states.get(P)
    yield go
    await hass.config_entries.async_unload(e.entry_id); await hass.async_block_till_done()
    for x in servers: x.close()
    await run.cleanup(); assert not running(); await until(hass, lambda: not any(x.open for x in s.values()), 2)

async def test_play_pause_and_stop(hass, device, play):
    can = lambda f: bool(play.state().attributes["supported_features"] & f); assert can(F.PLAY_MEDIA) and can(F.BROWSE_MEDIA) and can(F.MEDIA_ANNOUNCE) and not can(F.PAUSE) and not can(F.STOP)
    await play("Long.mp3"); s = play.state(); a = s.attributes; assert s.state == "playing" and can(F.PAUSE) and can(F.STOP), s
    assert (a["media_title"], a["media_artist"], a["app_name"], round(a["media_duration"]), a["media_position"]) == ("Sine", "Who", "Home Assistant", 20, 0)
    await asyncio.sleep(1.5); got = len(play.s["media"].got[0]); assert SECOND < got < 2*SECOND          # in time, not as fast as ffmpeg can
    await play.call("media_pause"); s = play.state(); assert s.state == "paused" and s.attributes["media_title"] == "Sine" and 1 < s.attributes["media_position"] < 3; assert not running(); await until(hass, lambda: not play.s["media"].open, 1)
    await play.call("media_play"); assert play.state().state == "playing" and 1 < play.state().attributes["media_position"] < 3; await play.call("media_play_pause"); assert play.state().state == "paused"; await play.call("media_play_pause")
    await play.call("media_stop"); assert play.state().state == "idle" and not can(F.PAUSE) and not running(); await until(hass, lambda: not play.s["media"].open, 1)

async def test_a_file_plays_to_the_end_and_a_new_one_takes_over(hass, device, play):
    await play("Long.mp3"); await play("ding.wav"); assert play.state().attributes["media_title"] == "ding" and len(running()) <= 1
    await until(hass, lambda: play.state().state == "idle", 4); assert len(play.s["media"].got) == 2 and len(play.s["media"].got[1]) == SECOND
    await play("ding.wav", extra={"title": "Bell", "thumb": "http://127.0.0.1/x.png"}); assert play.state().attributes["media_title"] == "Bell" and play.state().attributes["entity_picture"]
    a = asyncio.create_task(take_over(play.entry.runtime_data.client)); await until(hass, lambda: play.state().state == "idle", 3); await a          # another Home Assistant

async def take_over(client):
    async with client.stream("media") as ws: await ws.send_bytes(bytes(19200)); await asyncio.sleep(1)

async def test_announcement_over_music(hass, device, play):
    await play("Long.mp3"); t = asyncio.get_running_loop().time(); await play("ding.wav", announce=True); assert 1 < asyncio.get_running_loop().time() - t < 4          # returns when it is over
    assert play.s["announce"].got == [play.s["announce"].got[0]] and len(play.s["announce"].got[0]) == SECOND and play.state().state == "playing" and play.s["media"].open == 1
    await play.call("media_stop"); assert play.state().state == "idle"

async def test_an_announcement_can_be_replaced_and_stopped(hass, device, play):
    async def long(n):
        t = asyncio.create_task(play("Long.mp3", announce=True))
        while not t.done() and len(play.s["announce"].got) < n: await asyncio.sleep(.02)
        assert not t.done(), t; return t
    t = await long(1); await play("ding.wav", announce=True); await t; assert len(play.s["announce"].got) == 2 and play.state().state == "idle"
    t = await long(3); assert play.state().attributes["supported_features"] & F.STOP; await play.call("media_stop"); await asyncio.wait_for(t, 2)

async def test_radio(hass, device, play):
    await play(play.web + "station.m3u"); await until(hass, lambda: play.state().attributes.get("media_title") == "Song 1"); a = play.state().attributes; assert a["media_artist"] == "Band" and "media_duration" not in a
    await play.call("media_pause"); await play.call("media_play"); assert play.state().state == "playing" and play.state().attributes["media_title"].startswith("Song")

async def test_what_cannot_be_played(hass, device, play):
    for bad, why in ((play.web + "gone.mp3", "404"), (play.web + "picture.png?token=secret", ""), ("broken.mp3", ""), ("missing.mp3", ""), ("http://127.0.0.1:1/x", "refused"), ("file:///etc/passwd", "only http"), ("concat://x", "only http"), ("media-source://nothing/x", "")):
        for how in ({}, {"announce": True}):
            with pytest.raises(HomeAssistantError) as e: await play(bad, **how)
            assert why in str(e.value) and "secret" not in str(e.value) and "127.0.0.1:" not in str(e.value).replace("tcp://127.0.0.1:1", ""), str(e.value)
        assert play.state().state == "idle" and not running(), bad
    assert not play.s["media"].got          # nothing was switched or interrupted

async def test_only_sound_is_offered(hass, device, play, hass_ws_client):
    c = await hass_ws_client(hass); await c.send_json_auto_id({"type": "media_player/browse_media", "entity_id": P, "media_content_type": "", "media_content_id": "media-source://media_source/local/."}); r = await c.receive_json()
    assert r["success"] and {x["title"] for x in r["result"]["children"]} == {"Long.mp3", "ding.wav", "broken.mp3"}, r

async def test_speech(hass, device, play):
    from homeassistant.components import tts
    from pytest_homeassistant_custom_component.common import MockModule, mock_integration, mock_platform
    wav = (device.d/"media/ding.wav").read_bytes()
    class Speech(tts.TextToSpeechEntity):
        _attr_name = "Test"; _attr_default_language = "en"; _attr_supported_languages = ["en"]
        async def async_get_tts_audio(self, message, language, options): await asyncio.sleep(.3); return "wav", wav
    hass.config.internal_url = None; assert await async_setup_component(hass, "tts", {}); await hass.data["tts"].async_add_entities([Speech()])
    srv = await serve(hass); hass.config.internal_url = str(srv.make_url("/")).rstrip("/")
    await hass.services.async_call("tts", "speak", {"entity_id": "tts.test", "media_player_entity_id": P, "message": "Hello"}, blocking=True)
    assert len(play.s["announce"].got[0]) >= SECOND*.9; await srv.close()
async def serve(hass):
    from aiohttp.test_utils import TestServer
    s = TestServer(hass.http.app); await s.start_server(); return s

async def test_device_goes_away_and_unload(hass, device, play):
    await play("Long.mp3"); play.entry.runtime_data.retry_min = 1; device.stop(); await until(hass, lambda: not running(), 5); assert play.state().state == "unavailable"
    await asyncio.to_thread(device.start); await until(hass, lambda: play.state().state == "idle", 20)
    await play("Long.mp3"); assert running(); assert await hass.config_entries.async_unload(play.entry.entry_id); assert not running(); await until(hass, lambda: not play.s["media"].open, 1)

async def test_older_device_offers_no_media(hass, device, play):
    c = play.entry.runtime_data; d = await raw(device); del d["streams"]; c.async_set_updated_data(d); await hass.async_block_till_done()
    assert not play.state().attributes["supported_features"] & (F.PLAY_MEDIA | F.BROWSE_MEDIA | F.PAUSE)

async def test_other_sources_cannot_be_controlled(hass, device, play):
    await play("Long.mp3"); c = play.entry.runtime_data; d = await raw(device); c.async_set_updated_data({**d, "status": {**d["status"], "active": True, "source": "tv"}}); await hass.async_block_till_done()
    s = play.state(); assert s.state == "playing" and s.attributes["media_title"] == "TV" and not s.attributes["supported_features"] & (F.PAUSE | F.PLAY | F.STOP)
