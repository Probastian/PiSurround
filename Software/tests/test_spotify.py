"""Spotify: the loader (what it fetches, keeps and refuses), the way of the key, the confirmation at the device and the titles. Nothing here talks to Spotify."""
import asyncio, http.client, importlib.machinery, importlib.util, io, json, os, re, struct, sys, tarfile
from pathlib import Path
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import debug, pisurround_control as pc, spotify
from i18n import Err
S = Path(__file__).resolve().parent.parent; UNITS = S/"image/root/etc/systemd/system"; KEY = "Example-Key_0123456789"
ELF = b"\x7fELF\x02" + bytes(13) + b"\xb7\x00" + bytes(5000)
def archive(data=ELF, name="soloist", kind=None):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for n, d in (("CHANGELOG.md", b"x"), (name, data)):
            i = tarfile.TarInfo(n); i.size = len(d)
            if kind and n == name: i.type = kind; i.linkname = "/etc/shadow"; i.size = 0
            t.addfile(i, io.BytesIO(d))
    return b.getvalue()

class Answer(io.BytesIO):
    def __init__(self, data, size=None, when="Tue, 29 Dec 2026 00:24:13 GMT"): super().__init__(data); self.headers = {"Content-Length": str(len(data) if size is None else size), "Last-Modified": when}; self.hold = io.BytesIO()
class Shop:
    """Instead of Spotify's server."""
    def __init__(self): self.next = archive(); self.asked = []; self.size = None; self.when = "Tue, 29 Dec 2026 00:24:13 GMT"
    def open(self, since):
        self.asked.append(since)
        if isinstance(self.next, Exception): raise self.next
        return None if since == self.when else Answer(self.next, self.size, self.when)

@pytest.fixture
def box(tmp_path, monkeypatch):
    for k, n in (("SOLOIST_RUN", "run"), ("SOLOIST_DATA", "data"), ("SPOTIFY_RUN", "player")): (tmp_path/n).mkdir(); monkeypatch.setenv("PISURROUND_" + k, str(tmp_path/n))
    monkeypatch.setattr(sys, "dont_write_bytecode", True); l = importlib.machinery.SourceFileLoader("soloist", str(S/"image/pisurround-soloist")); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("soloist", l)); l.exec_module(m)
    class Box: pass
    b = Box(); b.d, b.m, b.now, b.shop = tmp_path, m, 1.8e9, Shop(); b.new = lambda: m.Loader(b.shop, lambda: b.now); b.l = b.new()
    async def setup(): await b.l.op_setup({"key": KEY}); await b.done()
    async def done():
        if b.l.job: await b.l.job
    b.setup, b.done = setup, done; b.flags = lambda: {p.name for p in (tmp_path/"run").iterdir()}; return b

# --- The loader ------------------------------------------------------------------
def test_nothing_is_loaded_without_a_key(box):
    async def go():
        t = asyncio.ensure_future(box.l.watch()); await asyncio.sleep(.05); t.cancel(); assert not box.shop.asked and not box.flags() and box.l.state()["set"] is False
        with pytest.raises(box.m.Refused): await box.l.op_update({})
    asyncio.run(go())
def test_set_up(box):
    async def go():
        await box.setup(); s = box.l.state(); assert s["set"] and s["error"] is None and s["phase"] == "idle" and box.flags() == {"ready", "apply"}
        assert (box.d/"data/key").stat().st_mode & 0o777 == 0o600 and (box.d/"data/soloist.tar.gz").stat().st_mode & 0o777 == 0o644 and not list((box.d/"data").glob("*.tmp"))
        assert KEY not in json.dumps(s) and KEY not in (box.d/"data/state.json").read_text()
        (box.d/"player/build").write_text("1798502473\n"); assert box.l.state()["until"] == 1798502473 + 90 * 86400
    asyncio.run(go())
@pytest.mark.parametrize("key", ["", "short", "with space 123", "line\nbreak123", "\u00fcmlaut12345", "x" * 4097, None, 5, ["x" * 20]])
def test_odd_keys(box, key):
    with pytest.raises(box.m.Refused): asyncio.run(box.l.op_setup({"key": key}))
    assert not (box.d/"data/key").exists()
def test_what_the_untrusted_player_leaves_behind_can_do_no_harm(box):
    (box.d/"data/key").write_text("1798502473"); b = box.d/"player/build"; b.symlink_to(box.d/"data/key"); assert box.l.build() is None
    b.unlink(); os.mkfifo(b); assert box.l.build() is None          # would block forever if opened carelessly
    b.unlink(); b.write_text("9" * 5000); assert box.l.build() is None
@pytest.mark.parametrize("data,code", [(b"<html>", "damaged"), (archive()[:-60], "damaged"), (archive(name="other"), "damaged"), (archive(name="../soloist"), "damaged"), (archive(kind=tarfile.SYMTYPE), "damaged"), (archive(b"#!/bin/sh\n" * 90), "damaged"), (archive(ELF.replace(b"\xb7", b"\x3e")), "damaged")], ids=["page", "cut", "name", "path", "link", "script", "x86"])
def test_a_wrong_file_never_replaces_the_good_one(box, data, code):
    async def go():
        await box.setup(); good = (box.d/"data/soloist.tar.gz").read_bytes(); box.shop.next = data; box.shop.when = "later"; box.l.start(); await box.done()
        assert box.l.error == code and (box.d/"data/soloist.tar.gz").read_bytes() == good and not box.l.waiting and not list((box.d/"data").glob("*.tmp"))
    asyncio.run(go())
def test_sizes(box):
    async def go():
        for size, code in ((box.m.BIGGEST + 1, "size"), (0, "size"), ("x", "size"), (100, "size"), (10**6, "offline")):
            box.shop.size = size; await box.setup(); assert box.l.error == code and not (box.d/"data/soloist.tar.gz").exists() and "ready" not in box.flags()
    asyncio.run(go())
def test_a_bomb_is_stopped(box, monkeypatch): monkeypatch.setattr(box.m, "UNPACKED", 4000); p = box.d/"x"; p.write_bytes(archive()); pytest.raises(box.m.Refused, box.m.check, p)
def test_renewal_waits_for_silence(box):
    async def go():
        await box.setup(); (box.d/"run/apply").unlink(); assert not box.l.due(); box.now += 15 * 86400; assert box.l.due(); box.l.start(); await box.done()
        assert box.shop.asked[-1] == box.shop.when and not box.l.waiting and not box.l.due()                # nothing new, nothing loaded
        box.shop.when = "Wed, 30 Dec 2026 00:00:00 GMT"; box.now += 15 * 86400; box.l.start(); await box.done(); assert box.l.waiting and "apply" not in box.flags()
        await box.l.op_apply({}); assert not box.l.waiting and "apply" in box.flags()
    asyncio.run(go())
def test_expired(box):
    async def go():
        await box.setup(); (box.d/"run/apply").unlink(); (box.d/"player/expired").touch(); box.l.next = 0; assert box.l.due(); box.l.start(); await box.done(); assert box.l.error == "expired" and not box.l.due() and "apply" not in box.flags()
        box.now += 8 * 3600; assert box.l.due(); box.shop.when = "later"; box.l.start(); await box.done(); assert box.l.error is None and "apply" in box.flags()        # at once, there is no music to interrupt
    asyncio.run(go())
def test_tries_again_with_growing_pauses(box):
    async def go():
        box.shop.next = box.m.Refused("offline"); waits = []; await box.setup()
        for _ in range(8): waits.append(box.l.next - box.now); assert not box.l.due(); box.now = box.l.next; assert box.l.due(); box.l.start(); await box.done()
        assert waits[0] < 80 and waits[-1] <= 86400 * 1.2 and waits[2] > 5 * waits[0]
    asyncio.run(go())
def test_removing_leaves_nothing(box):
    async def go(): await box.setup(); (box.d/"run/apply").unlink(); await box.l.op_remove({}); assert not list((box.d/"data").iterdir()) and box.flags() == {"apply"} and box.l.state()["set"] is False
    asyncio.run(go())
def test_only_one_server(box, monkeypatch):
    seen = []
    class Conn:
        status = 302
        def __init__(self, host, **k): seen.append(host); assert k["context"].check_hostname and k["context"].verify_mode.name == "CERT_REQUIRED"
        def request(self, *a, **k): seen.append(a)
        def getresponse(self): return self
        def close(self): pass
    monkeypatch.setattr(http.client, "HTTPSConnection", Conn)
    with pytest.raises(box.m.Refused, match="server"): box.m.Web().open("")          # a redirect isn't followed
    assert seen == ["soloist-builds.spotifycdn.com", ("GET", "/soloist_release_arm64.tar.gz")]

# --- The whole way: browser, control service, loader ------------------------------
class Screen:
    on = True
def whole(box, tmp, f, player="ws://127.0.0.1:9", display=True):
    async def go():
        path = f"/tmp/ps-{os.getpid()}.sock"; srv = await asyncio.start_unix_server(box.l.serve, path, limit=1 << 16); c = pc.Control(tmp/"c.json", "x"); c.save = lambda: None
        c.spotify = spotify.Spotify(c, path, player); jobs = [asyncio.ensure_future(c.spotify.run()), asyncio.ensure_future(c.spotify.listen())]
        if display: c.front.dev = Screen()
        for _ in range(200):
            if c.spotify.state: break
            await asyncio.sleep(.01)
        async with TestClient(TestServer(pc.make_app(c, background=False))) as cl:
            async def post(d, **k): a = await cl.post("/api/spotify", json=d, **k); return a.status, await a.json() if a.content_type == "application/json" else {}
            try: await f(c, cl, post)
            finally: [j.cancel() for j in jobs]; await asyncio.gather(*jobs, return_exceptions=True); srv.close(); os.unlink(path)
    asyncio.run(go())
def test_setting_up_needs_somebody_at_the_device(box, tmp_path):
    async def f(c, cl, post):
        s, a = await post({"op": "setup", "key": f" {KEY}\n"}); assert s == 200 and re.fullmatch(r"\d{3}", a["confirm"]) and c.public()["spotify"]["confirm"] == a["confirm"] and c.public()["update"]["confirm"] is None
        assert not (box.d/"data/key").exists() and not box.shop.asked; await c.update.answer(False); assert not (box.d/"data/key").exists() and c.public()["spotify"]["confirm"] is None
        await post({"op": "setup", "key": KEY}); c.update.question["since"] -= 5; await c.update.answer(True); await box.done(); assert (box.d/"data/key").read_text() == KEY + "\n"
        assert KEY not in await (await cl.get("/api/state")).text()
        assert (await post({"op": "remove"}))[0] == 200 and not (box.d/"data/key").exists()                 # less is always allowed
    whole(box, tmp_path, f)
def test_without_display_or_in_debug_mode(box, tmp_path, monkeypatch):
    async def f(c, cl, post):
        s, a = await post({"op": "setup", "key": KEY}); assert s == 400 and a["code"] == "update.error.no_display" and not (box.d/"data/key").exists()
        monkeypatch.setattr(debug, "on", lambda: True); assert (await post({"op": "setup", "key": KEY}))[1]["done"] is True and (box.d/"data/key").exists()
    whole(box, tmp_path, f, display=False)
def test_cancel_takes_back_only_its_own_question(box, tmp_path):
    async def f(c, cl, post):
        await post({"op": "setup", "key": KEY}); assert c.front.menu.view == "confirm"; await post({"op": "cancel"}); assert c.update.question is None and c.front.menu.view == "off" and c.update.no == 0
        async def no(): pass
        await c.update.confirm("enable", no); await post({"op": "cancel"}); await post({"op": "remove"}); assert c.update.question["what"] == "enable"
        assert (await post({"op": "setup", "key": KEY}))[1]["code"] == "update.error.asking"
    whole(box, tmp_path, f)
def test_strange_requests(box, tmp_path):
    async def f(c, cl, post):
        for d in ({"op": "setup"}, {"op": "setup", "key": "a b"}, {"op": "apply"}, {"op": ["setup"]}, {}, []): assert (await post(d))[0] == 400
        assert (await post({"op": "remove"}, headers={"Host": "evil.example.com"}))[0] == 403 and (await post({"op": "remove"}, headers={"Origin": "http://evil.example.com"}))[0] == 403
    whole(box, tmp_path, f)
def test_spotify_is_a_source_only_once_set_up(box, tmp_path):
    async def f(c, cl, post):
        ids = lambda: [s["id"] for s in c.sources()]; assert "spotify" not in ids(); c.spotify.state = {**c.spotify.state, "set": True}; assert ids()[2] == "spotify"; c.spotify.state = None; assert "spotify" in ids()
    whole(box, tmp_path, f)

# --- The player ---------------------------------------------------------------------
who = lambda n: {"entity": {"decorations": {"identity": {"name": n}}}}
SONG = {"type": "playback_state", "status": "playing", "is_active": True, "item": {"entity_type": "track", "decorations": {"identity": {"name": "Song\n"}, "creators": [who("One"), who("Two")], "parent": who("LP")}}}
def test_titles():
    assert spotify.track(SONG) == {"title": "Song\n", "artist": "One, Two", "album": "LP"} and spotify.track({**SONG, "status": "idle"}) is None and spotify.track({**SONG, "is_active": False}) is None
    assert spotify.track({"status": "playing"})["title"] == "" and spotify.track({**SONG, "item": {"entity_type": "episode", "decorations": {"identity": {"name": "E"}, "parent": who("Show")}}})["artist"] == "Show"
def test_player_reports(box, tmp_path):
    async def go():
        say = asyncio.Queue()
        async def ws(r):
            s = web.WebSocketResponse(); await s.prepare(r)
            while m := await say.get(): await s.send_str(m if isinstance(m, str) else json.dumps(m))
            await s.close(); return s
        app = web.Application(); app.add_routes([web.get("/", ws)]); r = web.AppRunner(app); await r.setup(); site = web.TCPSite(r, "127.0.0.1", 0); await site.start(); port = site._server.sockets[0].getsockname()[1]
        c = pc.Control(tmp_path/"c.json", "x"); c.online = True; c.status = {"out_open": True, "source": "spotify", "active": True}; t = [0.]; p = c.spotify = spotify.Spotify(c, "x", f"ws://127.0.0.1:{port}", lambda: t[0]); p.state = {"set": True, "waiting": True}; asked = []
        async def request(op, **k): asked.append(op)
        p.request = request; j = asyncio.ensure_future(p.listen())
        async def until(f):
            for _ in range(300):
                if f(): return True
                await asyncio.sleep(.01)
        for m in ("{broken", "[]", {"type": "auth_state", "logged_in": True}, {"type": "playback_state", "status": "playing", "item": 5}, SONG): say.put_nowait(m)
        assert await until(c.now.current) and c.now.current() == {"title": "Song", "artist": "One, Two", "album": "LP", "cover": None} and p.linked and p.up and p.playing
        t[0] = 9999; await p.step(); assert not asked; say.put_nowait({**SONG, "status": "paused"}); assert await until(lambda: not p.playing)       # a new build waits for the end of the music
        t[0] += 599; await p.step(); assert not asked; t[0] += 2; await p.step(); assert asked == ["apply"]
        say.put_nowait(None); assert await until(lambda: not p.up) and c.now.current() is None and not p.linked; j.cancel(); await asyncio.gather(j, return_exceptions=True); await r.cleanup()
    asyncio.run(go())

# --- The walls --------------------------------------------------------------------
def unit(n): return (UNITS/f"{n}.service").read_text().splitlines()
def test_the_player_gets_nothing_but_sound_network_and_its_own_folder():
    u = unit("pisurround-spotify"); own = [l.split("=", 1)[1] for l in u if l.startswith("ReadWritePaths=")]; hidden = " ".join(l for l in u if l.startswith("InaccessiblePaths="))
    assert own == ["/data/spotify"] and all(f"-{p} " in hidden + " " for p in ("/data/net", "/data/pisurround", "/data/ssh", "/data/bluetooth", "/data/update", "/run/dbus", "/run/pisurround-control", "/run/pisurround-update", "/run/pisurround-soloist"))
    for l in ("User=pisurround-spotify", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "DevicePolicy=closed", "RestrictNamespaces=yes"): assert l in u
    assert [l for l in u if "/data/soloist" in l] == ["LoadCredential=key:/data/soloist/key"]
def test_loader_and_player_can_look_up_names():
    """/etc/resolv.conf is a link into /run/pisurround-net. With that folder hidden, Soloist found no server and nobody could log in."""
    where = re.search(r"l (\S+) etc/resolv\.conf", (S/"image/build.sh").read_text())[1]
    for n in ("pisurround-soloist", "pisurround-spotify"):
        for p in " ".join(l.split("=", 1)[1] for l in unit(n) if l.startswith("InaccessiblePaths=")).split(): assert not where.startswith(p.lstrip("-") + "/"), (n, p)
    net = (S/"image/pisurround-net").read_text(); assert 'write(RUN / "wpa.conf", conf, 0o600)' in net and "os.chmod(path, 0o660)" in net          # what else is in there is closed
def test_loader_and_player_are_different_users():
    l = unit("pisurround-soloist"); assert "User=pisurround-soloist" in l and "ReadWritePaths=-/data/soloist" in l and "PrivateDevices=yes" in l and not [x for x in l if x.startswith("SupplementaryGroups")]
def test_the_key_never_shows_up_in_a_command_line():
    t = (S/"image/pisurround-spotify").read_text(); assert "--api-key" not in t and " -k " not in t and '< "$CREDENTIALS_DIRECTORY/key"' in t and "--ws 127.0.0.1:" in t
def test_librespot_is_gone():
    for f in ("image/build.sh", "install.sh", "control/nowplaying.py", "README.md"): assert not re.search("librespot|raspotify", (S/f).read_text(), re.I), f
