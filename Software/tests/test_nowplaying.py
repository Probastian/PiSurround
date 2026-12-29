"""Titles: real packet formats of Shairport Sync, librespot and BlueZ."""
import asyncio, json, os, socket, subprocess, sys
import pytest
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
import pisurround_control as pc, front, nowplaying as np
from test_control import until

def ctl(tmp, src): c = pc.Control(tmp/"c.json", str(tmp/"no.sock")); c.online = True; c.status = {"out_open": True, "source": src, "active": True}; return c
def test_airplay_and_spotify_over_udp(tmp_path, monkeypatch):
    monkeypatch.setattr(np, "PORT", 0)                     # any free port: 5555 belongs to whichever control service runs first
    async def go():
        c = ctl(tmp_path, "airplay"); t = asyncio.create_task(c.now.run()); assert await until(lambda: c.now.tr); port = c.now.tr.get_extra_info("sockname")[1]; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        def send(*p): [s.sendto(x, ("127.0.0.1", port)) for x in p]
        send(b"ssncmdst", b"coreasar" + "Björk".encode(), b"coreminmJ\xc3\xb3ga\x00\n", b"coreasalHomogenic"); assert await until(lambda: len(c.now.air or ()) == 3); assert c.now.current() is None   # only show it once complete
        send(b"ssncmden"); await until(c.now.current); assert c.now.current() == {"title": "Jóga", "artist": "Björk", "album": "Homogenic"} == c.public()["track"]
        assert c.front.menu.scene() == ("off",); await c.front.menu.press(); assert c.front.menu.scene()[:3] == ("track", "Jóga", "Björk")
        send(b"", b"x", b"{broken", b"[]", b"ssncpend"); assert await until(lambda: c.now.current() is None)
        env = {"PATH": os.environ["PATH"], "PLAYER_EVENT": "track_changed", "NAME": "Song", "ARTISTS": "One\nTwo", "ALBUM": "LP", "PISURROUND_META_PORT": str(port)}
        await (await asyncio.create_subprocess_exec(sys.executable, os.path.join(HERE, "../tools/pisurround-spotify-event"), env=env)).wait(); assert await until(lambda: c.now.tracks.get("spotify"))
        assert c.now.current() is None; c.status["source"] = "spotify"; assert c.now.current() == {"title": "Song", "artist": "One, Two", "album": "LP"}
        c.status["active"] = False; assert c.now.current() is None; t.cancel(); await asyncio.gather(t, return_exceptions=True)
    asyncio.run(go())
def test_display_wakes_for_new_song_only_if_wanted(tmp_path):
    async def go():
        c = ctl(tmp_path, "spotify"); c.save = lambda: None; m = c.front.menu; m.changed(); T = lambda n: c.now.put("spotify", n and {"title": n})
        T("A"); await asyncio.sleep(.05); assert m.view == "off"
        c.cfg["display"]["on_change"] = True; T("B"); await asyncio.sleep(.05); assert m.view == "home"; m.sleep(); T(None); await asyncio.sleep(.05); assert m.view == "off"
    asyncio.run(go())
def test_scroll():
    f = lambda t: front.scroll(90, t); assert (f(0), f(1), f(2.5), f(4), f(5.4)) == (0, 0, 44 if f(2.5) == 44 else 46, 90, f(5.4)) and 0 < f(5.4) < 90 and front.scroll(0, 9) == 0
    long = ("track", "A really very long title that doesn't fit anywhere at all, not even here (Remastered 2011)", "x" * 300, "Spotify", "25"); assert front.overflow(long) > 200 and front.render(long, 50).size == (256, 64)
def test_bluetooth_via_real_dbus(tmp_path):
    """A simulated BlueZ on a D-Bus of its own, queried with the real busctl."""
    pytest.importorskip("dbus_fast")
    from dbus_fast import Variant, Message, MessageType
    from dbus_fast.aio import MessageBus
    d = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE, text=True); addr = d.stdout.readline().strip()
    async def go():
        bus = await MessageBus(bus_address=addr).connect(); await bus.request_name("org.bluez")
        pl = lambda st, t: {"org.bluez.MediaPlayer1": {"Status": Variant("s", st), "Track": Variant("a{sv}", {"Title": Variant("s", t), "Artist": Variant("s", "Who"), "Duration": Variant("u", 9)})}}
        objs = {"/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": Variant("b", True)}}, "/a/player0": pl("paused", "Old"), "/b/player0": pl("playing", "New"), "/c/player0": {"org.bluez.MediaPlayer1": {"Status": Variant("s", "stopped")}}}
        bus.add_message_handler(lambda m: Message.new_method_return(m, "a{oa{sa{sv}}}", [objs]) if m.member == "GetManagedObjects" else None)
        os.environ["PISURROUND_BUS"] = "--address=" + addr; c = ctl(tmp_path, "bluetooth"); t = asyncio.create_task(c.now.run())
        for _ in range(40):
            await asyncio.sleep(.05)
            if c.now.current(): break
        assert c.now.current() == {"title": "New", "artist": "Who", "album": ""}; t.cancel(); await asyncio.gather(t, return_exceptions=True); bus.disconnect()
    try: asyncio.run(go())
    finally: d.terminate(); os.environ.pop("PISURROUND_BUS", None)

def test_airplay_may_create_its_pipe():
    """shairport-sync puts its pipe for titles into /tmp and ends if it can't. ProtectSystem=strict alone makes /tmp read-only."""
    u = open(os.path.join(HERE, "../image/root/etc/systemd/system/pisurround-airplay.service")).read().splitlines(); assert "ProtectSystem=strict" in u and "PrivateTmp=yes" in u
