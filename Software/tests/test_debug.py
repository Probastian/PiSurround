"""Debug mode in the web interface: what it allows, and that it can only be switched off."""
import asyncio, os
import pytest
from aiohttp.test_utils import TestClient, TestServer
import debug, pisurround_control as pc

@pytest.fixture
def rig(tmp_path, monkeypatch):
    class Rig: pass
    r = Rig(); r.tmp = tmp_path; r.asked = []; r.flag = tmp_path/"root"/"on"; r.flag.parent.mkdir(mode=0o755); r.c = pc.Control(tmp_path/"c.json", "x"); real = debug.on
    async def ask(op, **a): r.asked.append((op, a)); return {"ok": True}
    r.c.net.request = r.c.update.request = ask; monkeypatch.setattr(debug, "REQUESTS", tmp_path); monkeypatch.setattr(debug, "WAIT", .5)
    monkeypatch.setattr(debug, "on", lambda: real(r.flag, os.getuid())); r.start = lambda: (r.flag.write_text(""), r.flag.chmod(0o644)); return r
def use(rig, f):
    async def go():
        async with TestClient(TestServer(pc.make_app(rig.c, background=False))) as cl:
            async def post(d, u="/api/debug", **k):
                a = await cl.post(u, json=d, **k); return a.status, (await a.json() if a.content_type == "application/json" else {}).get("code")
            await f(cl, post)
    asyncio.run(go())
files = lambda rig: {p.name for p in rig.tmp.iterdir()} & {"debug-off", "poweroff", "reset", "pair"}

def test_nothing_works_without_the_file_on_the_card(rig):
    async def f(cl, post):
        for op in ("off", "poweroff", "reset"): assert await post({"op": op}) == (400, "debug.error.device_only")
        for d in ({"op": "on"}, {"op": "enable"}, {"op": ["off"]}, {"on": True}, {}, []): assert (await post(d))[0] == 400
        assert not files(rig) and not rig.asked and rig.c.public()["debug"] is False
    use(rig, f)
def test_it_cannot_be_switched_on(rig):
    rig.start()
    async def f(cl, post):
        for d in ({"op": "on"}, {"op": "off", "on": True, "path": "x"} | {"op": "debug-on"}, {"op": True}): assert (await post(d))[0] == 400
        assert not files(rig)
    use(rig, f)
def test_other_websites_are_kept_out(rig):
    rig.start()
    async def f(cl, post):
        for h in ({"Host": "evil.example.com"}, {"Origin": "http://evil.example.com"}): assert (await post({"op": "reset"}, headers=h))[0] == 403
        assert (await cl.post("/api/debug", data='{"op": "reset"}', headers={"Content-Type": "text/plain"})).status == 415 and not rig.asked
    use(rig, f)
def test_what_otherwise_needs_the_menu(rig):
    rig.start()
    async def f(cl, post):
        assert rig.c.public()["debug"] is True and await post({"op": "poweroff"}) == (200, None) and files(rig) == {"poweroff"}
        assert await post({"op": "reset"}) == (200, None) and rig.asked == [("reset", {})]
    use(rig, f)
def test_switching_off_waits_until_it_is_true(rig):
    rig.start(); rig.c.update.tickets = {"k": ("upload", 1e9)}
    async def f(cl, post):
        async def helper():
            while not (rig.tmp/"debug-off").exists(): await asyncio.sleep(.02)
            rig.flag.unlink()
        k = asyncio.ensure_future(helper()); assert await post({"op": "off"}) == (200, None); await k; assert rig.c.public()["debug"] is False and not rig.c.update.tickets
        assert (await post({"op": "poweroff"}))[1] == "debug.error.device_only"
    use(rig, f)
def test_a_card_that_cannot_be_changed_is_reported(rig):
    rig.start()
    async def f(cl, post): assert await post({"op": "off"}) == (400, "debug.error.card") and rig.c.public()["debug"] is True
    use(rig, f)
def test_updates_without_the_knob(rig):
    async def f(cl, post):
        rig.c.update.state = {"enabled": False, "auto": False, "available": True, "allowed": False}; u = "/api/update"
        assert (await post({"op": "enable", "on": True}, u))[1] == "update.error.no_display" and not rig.asked
        rig.start(); assert await post({"op": "enable", "on": True}, u) == (200, None) and rig.asked == [("set", {"enabled": True})]
        rig.c.update.state["enabled"] = True
        for op in ("upload", "downgrade"): r = await (await cl.post(u, json={"op": op})).json(); assert r["done"] and list(rig.c.update.tickets) == [r["ticket"]]
        rig.flag.unlink(); assert (await post({"op": "upload"}, u))[1] == "update.error.no_display"
    use(rig, f)
