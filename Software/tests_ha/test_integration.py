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
    a = hass.states.get(P).attributes; assert (a["media_title"], a["media_artist"], a["media_album_name"], a["app_name"]) == ("Song", "Who", "LP", "Spotify")

async def test_update_only_with_permission_from_the_device(hass, image):
    e = await add(hass, image); u = "update.pisurround_update"; await until(hass, lambda: hass.states.get(u)); s = hass.states.get(u); assert s.state == "unknown" and s.attributes["installed_version"] == "1.6.0" and s.attributes["latest_version"] is None and not s.attributes["supported_features"] & 1
    with pytest.raises(HomeAssistantError): await hass.services.async_call("update", "install", {"entity_id": u}, blocking=True)
    async def ask(**d):
        async with aiohttp.ClientSession() as c, c.post(f"http://127.0.0.1:{image.port}/api/update", json=d) as r: assert r.status == 200, await r.text()
    await ask(op="enable", on=True); await until(hass, lambda: hass.states.get(u).state == "off"); await ask(op="check"); await until(hass, lambda: hass.states.get(u).state == "on"); s = hass.states.get(u)
    assert s.attributes["latest_version"] == "9.9.0" and s.attributes["release_url"] == "https://github.com/example/pisurround/releases"; assert "Show the version" in await hass.data["update"].get_entity(u).async_release_notes()
    await hass.services.async_call("update", "install", {"entity_id": u}, blocking=True); await until(hass, lambda: hass.states.get(u).attributes["in_progress"]); await until(hass, lambda: hass.states.get(u).state == "off" and hass.states.get(u).attributes["installed_version"] == "9.9.0")
