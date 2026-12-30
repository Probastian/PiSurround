"""Covers: what other devices send, what Spotify's server answers, and what the web server passes on."""
import asyncio, os, sys
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
import pisurround_control as pc, covers, spotify
from test_control import until
JPG, PNG = b"\xff\xd8\xff\xe0", b"\x89PNG\r\n\x1a\n"; U = "https://i.scdn.co/image/"
def ctl(tmp, src="airplay"): c = pc.Control(tmp/"c.json", str(tmp/"no.sock")); c.online = True; c.save = lambda: None; c.status = {"out_open": True, "source": src, "active": True}; return c
def packets(data, size=65000):
    """metadata_multicast_process() in rtsp.c of Shairport Sync 3.3.8, the version in Ubuntu 24.04. Checked against the real program."""
    if len(data) < size - 8: return [b"ssncPICT" + data]
    n = size - 24; l = [data[i:i+n] for i in range(0, len(data), n)]; return [b"ssncchnk" + i.to_bytes(4, "big") + len(l).to_bytes(4, "big") + b"ssncPICT" + p for i, p in enumerate(l)]

def test_only_pictures_only_a_few():
    c = covers.Covers()
    for bad in (b"", b"<svg onload=alert(1)>", b"<html>", b"GIF89a", b"RIFF....WEBP", JPG[:2], b"\x89PNG", JPG + b"x" * covers.LIMIT): assert c.add(bad) is None
    a = c.add(JPG); assert len(a) == 32 and c.get(a) == (JPG, "image/jpeg") and c.add(JPG) == a and len(c.all) == 1
    ids = [c.add(PNG + bytes([i])) for i in range(9)]; assert len(c.all) == covers.KEEP and a not in c and c.get(ids[-1])[1] == "image/png"
    for i in range(9): c.add(JPG + bytes([i]), [ids[-1]])
    assert ids[-1] in c and len(c.all) == covers.KEEP

def test_airplay(tmp_path):
    async def go():
        c = ctl(tmp_path); n = c.now; say = lambda *p: [n.datagram_received(x, None) for x in p]; now = lambda: n.current()["cover"]
        song = lambda t, stamp, album=b"": say(b"ssncmdst" + stamp, b"coreminm" + t, b"coreasal" + album, b"ssncmden" + stamp); pic = lambda d, stamp: say(b"ssncpcst" + stamp, *packets(d), b"ssncpcen" + stamp)
        song(b"A", b"1"); assert now() is None; small, big = JPG + b"a", PNG + bytes(range(256)) * 4000                 # 1 MB, 16 packets
        pic(small, b"1"); assert n.covers.get(now())[0] == small; pic(big, b"1"); assert n.covers.get(now()) == (big, "image/png")
        song(b"A", b"1"); assert now(); song(b"B", b"2"); assert now() is None                                          # not the cover of the song before
        pic(small, b"3"); song(b"C", b"3"); a = now(); assert a                                                         # the picture may come first
        song(b"D", b"4", b"LP"); pic(small, b"4"); song(b"E", b"5", b"LP"); assert now() == a                           # same album
        pic(b"", b"5"); assert now() is None                                                                            # "no picture"
        pic(big, b"5"); assert now(); pic(b"<html>", b"5"); assert now() is None; pic(small, b"5"); say(b"ssncpend"); assert n.current() is None and n.art[0] is None
        n.put("bluetooth", {"title": "X"}); assert n.tracks["bluetooth"]["cover"] is None
    asyncio.run(go())
def test_broken_chunks():
    p = packets(JPG + b"x" * 200000); whole = lambda l: [x for x in map(covers.Chunks().add, [q[8:] for q in l]) if x is not None]
    assert whole(p) == [JPG + b"x" * 200000]
    for bad in (p[1:], p[:1] + p[2:], p[:-1], [p[1], p[0], *p[2:]], [p[0], p[0]]): assert not whole(bad)
    assert whole(p[:2] + p) == [JPG + b"x" * 200000]                                                                    # starts again
    assert not whole([b"ssncchnk"]) and not whole([p[0][:16]]) and not whole([p[0][:16] + b"coreminm" + p[0][24:], *p[1:]])
    c = covers.Chunks(); big = [b"\xff\xff\xff\xff".join([i.to_bytes(4, "big"), b""]) + b"ssncPICT" + b"x" * 60000 for i in range(200)]
    for q in big: assert c.add(q) is None; assert c.buf is None or len(c.buf) <= covers.LIMIT
    assert c.buf is None
def test_real_socket_takes_a_big_one(tmp_path, monkeypatch):
    import nowplaying, socket; monkeypatch.setattr(nowplaying, "PORT", 0)
    async def go():
        c = ctl(tmp_path); t = asyncio.create_task(c.now.run()); assert await until(lambda: c.now.tr); s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); to = c.now.tr.get_extra_info("sockname")
        for q in (b"ssncmdst", b"coreminmA", b"ssncmden", b"ssncpcst", *packets(JPG + b"x" * 300000), b"ssncpcen"): s.sendto(q, to)
        assert await until(lambda: (c.now.current() or {}).get("cover")); t.cancel(); await asyncio.gather(t, return_exceptions=True)
    asyncio.run(go())
def test_display_doesnt_wake_for_a_cover(tmp_path):
    async def go():
        c = ctl(tmp_path); c.cfg["display"]["on_change"] = True; m = c.front.menu; m.changed(); c.now.put("airplay", {"title": "A"}); await asyncio.sleep(.05); assert m.view == "home"
        m.sleep(); c.now.paint("airplay", c.now.cover(JPG)); await asyncio.sleep(.05); assert m.view == "off" and c.now.current()["cover"]
    asyncio.run(go())

def test_web(tmp_path):
    async def go():
        c = ctl(tmp_path)
        async with TestClient(TestServer(pc.make_app(c, background=False))) as cl:
            i = c.now.cover(JPG + b"abc"); r = await cl.get("/api/cover/" + i); h = r.headers
            assert r.status == 200 and h["Content-Type"] == "image/jpeg" and h["X-Content-Type-Options"] == "nosniff" and "sandbox" in h["Content-Security-Policy"] and await r.read() == JPG + b"abc"
            for bad in ("0" * 32, i[:-1], i.upper(), "..%2f..%2fetc%2fpasswd", "%00", "x"): assert (await cl.get("/api/cover/" + bad)).status == 404, bad
    asyncio.run(go())

def test_only_spotifys_image_server(monkeypatch):
    def never(*a, **k): raise AssertionError("asked")
    monkeypatch.setattr(covers.aiohttp, "ClientSession", never)
    for u in (None, 5, "", "http://i.scdn.co/image/ab", "https://i.scdn.co:8080/image/ab", "https://i.scdn.co.evil.example/image/ab", "https://evil.example/i.scdn.co/image/ab", "https://x@i.scdn.co/image/ab", "https://i.scdn.co@evil.example/image/ab",
              "https://127.0.0.1/image/ab", U, U + "../x", U + "ab?x=1", U + "ab\n", U + "a" * 200, "file:///etc/passwd", " " + U + "ab"): assert asyncio.run(covers.load(u)) is None, u
def test_answers_of_the_image_server(monkeypatch):
    async def go():
        seen = []
        async def img(r):
            k = r.match_info["k"]; seen.append(k)
            if k == "away": raise web.HTTPFound("/image/good")
            if k == "gone": raise web.HTTPNotFound()
            if k == "endless":
                s = web.StreamResponse(); await s.prepare(r)
                try:
                    for _ in range(100): await s.write(JPG + b"x" * 65536)
                except ConnectionError: pass
                return s
            return web.Response(body=JPG + b"x" * (covers.LIMIT if k == "big" else 5))
        app = web.Application(); app.add_routes([web.get("/image/{k}", img)])
        async with TestServer(app) as s:
            base = str(s.make_url("")).rstrip("/")
            real = covers.aiohttp.ClientSession.get; monkeypatch.setattr(covers.aiohttp.ClientSession, "get", lambda self, u, **k: real(self, u.replace("https://i.scdn.co", base), **k))
            assert await covers.load(U + "good") == JPG + b"xxxxx"
            for k in ("away", "gone", "big", "endless"): assert await covers.load(U + k) is None, k
            assert seen == ["good", "away", "gone", "big", "endless"]
        assert await covers.load(U + "good") is None                                                                    # nobody there
    asyncio.run(go())

def song(name, url=None, **k): return {"type": "playback_state", "status": "playing", "is_active": True, "item": {"decorations": {"identity": {"name": name}, **({"visual_identity": {"cover": [{"url": url + "s", "size": "small"}, {"url": url, "size": "large"}]}} if url else {})}}, **k}
def test_which_cover():
    assert spotify.cover(song("A", U + "a")) == U + "a" and spotify.cover(song("A")) is None and spotify.cover({}) is None
    assert spotify.cover({"item": {"decorations": {"parent": {"entity": {"decorations": {"visual_identity": {"cover": [{"url": "p", "size": "xlarge"}]}}}}}}}) == "p"
def test_spotify(tmp_path, monkeypatch):
    async def go():
        c = ctl(tmp_path, "spotify"); s = c.spotify; asked = []; gate = asyncio.Event(); now = lambda: c.now.current()["cover"]; answer = {"a": JPG + b"a", "b": JPG + b"b", "bad": b"<html>"}
        async def load(u): asked.append(u[len(U):]); await gate.wait(); return answer.get(asked[-1])
        monkeypatch.setattr(covers, "load", load); await s.event(song("A", U + "a")); assert c.now.current()["title"] == "A" and now() is None       # the title doesn't wait
        await asyncio.sleep(0); await s.event(song("B", U + "b")); gate.set(); assert await until(now); assert c.now.covers.get(now())[0] == JPG + b"b"   # a late answer for A changes nothing
        i = now(); await s.event(song("B", U + "b", status="paused")); assert now() == i and asked == ["a", "b"]                                    # loaded once
        await s.event(song("C", U + "bad")); assert now() is None; await asyncio.sleep(.02); assert now() is None; await s.event(song("C", U + "bad")); await asyncio.sleep(.02); assert asked[2:] == ["bad", "bad"]
        await s.event(song("D")); assert now() is None and s.job is None
        for bad in ([], 5, [5], {"x": 1}):
            m = song("E"); m["item"]["decorations"]["visual_identity"] = {"cover": bad}
            try: await s.event(m)
            except (ValueError, AttributeError, TypeError, KeyError): pass                                              # listen() ignores these
        await s.event({**song("A", U + "a"), "is_active": False}); assert c.now.current() is None
    asyncio.run(go())

def test_settings_of_airplay():
    S = os.path.join(HERE, "..")
    for f in ("image/root/etc/shairport-sync.conf", "install.sh"): t = open(os.path.join(S, f)).read(); assert 'include_cover_art = "yes"; cover_art_cache_directory = "";' in t and "socket_msglength = 65000" in t
    assert int(open(os.path.join(S, "image/root/etc/sysctl.d/90-pisurround.conf")).read().split("rmem_max = ")[1]) >= covers.LIMIT
