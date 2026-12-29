"""Menu on the device: operation, applying values and every screen."""
import asyncio, os, sys
import pytest
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
import pisurround_control as pc, front

class Rig:
    def __init__(self, tmp):
        self.t = 100.; self.c = pc.Control(tmp/"c.json", str(tmp/"no.sock")); self.c.save = lambda: None
        async def ok(*l): self.sent = l; return [{"ok": True}] * len(l)
        self.c.engine.send = ok; self.c.online = True; self.c.status = {"out_open": True, "source": "tv", "active": True, "tv_format": "dolby_digital", "buffer_ms": 14.7}
        self.m = self.c.front.menu; self.m.clock = lambda: self.t; self.m.changed()
    async def wait(self, s): self.t += s; await self.m.tick()
    async def to(self, id):
        for _ in range(30): await self.m.turn(-1)
        for _ in range(30):
            if self.m.item().id == id: return
            await self.m.turn(1)
        raise AssertionError(id)
def go(f, tmp): asyncio.run(f(Rig(tmp)))

def test_dark_by_default_and_after_use(tmp_path):
    async def f(r):
        assert r.m.scene() == ("off",); await r.m.press(); assert r.m.scene()[:3] == ("home", "TV", "Dolby Digital")
        await r.wait(7.9); assert r.m.view == "home"; await r.wait(.2); assert r.m.scene() == ("off",)
        await r.m.press(); await r.m.press(); assert r.m.view == "menu"; await r.wait(9); assert r.m.view == "off" and not r.m.stack
    go(f, tmp_path)
def test_turning_picks_source_after_settling(tmp_path):
    async def f(r):
        await r.m.turn(1); await r.m.turn(1); assert r.c.cfg["source"] == "tv" and r.m.scene()[1] == "Spotify"
        await r.wait(.5); assert r.c.cfg["source"] == "tv"; await r.wait(.4); assert r.c.cfg["source"] == "spotify" and r.m.view == "home"
        await r.m.turn(-1); await r.m.press(); assert r.c.cfg["source"] == "airplay"
    go(f, tmp_path)
def test_menu_changes_settings(tmp_path):
    async def f(r):
        await r.m.press(); await r.m.press()
        await r.to("menu.profile"); await r.m.press(); await r.to("night"); await r.m.press(); assert r.c.cfg["profile"] == "night" and len(r.m.stack) == 1
        await r.to("menu.sound"); await r.m.press(); await r.to("menu.rear"); await r.m.press(); assert r.m.view == "edit"
        for _ in range(40): await r.m.turn(1)
        g = r.c.cfg["profiles"]["night"]["gains"]; assert g["RL"] == g["RR"] == 12
        await r.m.press(); await r.m.long(); await r.to("menu.night"); await r.m.press(); await r.m.turn(1); assert r.c.cfg["profiles"]["night"]["night"] == 3; await r.m.press(); await r.to("menu.display"); await r.m.press(); await r.m.press()
        for _ in range(20): await r.m.turn(-1)
        assert r.c.cfg["display"]["brightness"] == 1; await r.m.long(); await r.m.long(); assert len(r.m.stack) == 1; await r.m.long(); assert r.m.view == "off"
    go(f, tmp_path)
def test_volume_overlay_never_hijacks_menu(tmp_path):
    async def f(r):
        await r.c.action("volume_up"); assert r.m.scene() == ("volume", 27, False); await r.wait(3.1); assert r.m.view == "off"
        await r.c.patch({"profile": "music"}); assert r.m.view == "off"      # a remote change leaves the display dark
        await r.m.press(); await r.m.press(); await r.c.action("volume_up"); assert r.m.view == "menu"
    go(f, tmp_path)
def test_test_tone_always_stops(tmp_path):
    async def f(r):
        for leave in (r.m.press, r.m.long, lambda: r.wait(20)):
            r.m.sleep(); await r.m.press(); await r.m.press(); await r.to("menu.test"); await r.m.press(); assert r.c.test == "FL"
            await r.m.turn(1); assert r.c.test == "FC"; await leave(); assert r.c.test is None
    go(f, tmp_path)
def test_power_needs_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "REQUESTS", tmp_path)
    async def f(r):
        await r.m.press(); await r.m.press(); await r.to("menu.poweroff"); await r.m.press(); await r.m.press(); assert not (tmp_path/"poweroff").exists()
        await r.m.press(); await r.m.turn(1); await r.m.press(); assert (tmp_path/"poweroff").exists() and r.m.view == "note"
    go(f, tmp_path)
@pytest.fixture(params=["ssd1305", "ssd1322"])
def oled(request, monkeypatch): monkeypatch.setenv("PISURROUND_OLED", request.param); return front.panel(), {"ssd1305": (128, 32), "ssd1322": (256, 64)}[request.param]
def test_small_display_is_default(monkeypatch):
    monkeypatch.delenv("PISURROUND_OLED", raising=False); assert front.panel().__name__ == "oled223"
@pytest.mark.parametrize("lang", ["en", "de"])
def test_every_screen_renders_inside_frame(tmp_path, oled, lang):
    panel, size = oled
    async def f(r):
        await r.c.patch({"language": lang, "save_profile": "A very long profile name for tests"[:30]}); shots = {}
        def snap(n): im = panel.render(r.m.scene()).convert("L"); assert im.size == size and im.getextrema()[1] > 200, n; shots[n] = im
        r.m.sleep(); await r.m.press(); snap("home"); await r.m.turn(1); snap("source"); r.m.sleep(); await r.c.action("volume_up"); snap("volume"); await r.c.action("mute"); snap("mute")
        r.m.sleep(); await r.m.press(); await r.m.press(); n = len(r.m.stack[0]["items"])
        for i in range(n):
            r.m.stack = r.m.stack[:1]; r.m.stack[0]["i"] = i; r.m.wake("menu"); snap(f"menu{i}"); it = r.m.item()
            if it.open or it.turn: await r.m.press(); snap(f"sub{i}")
            if it.id in ("menu.sound", "menu.sources"):
                for j in range(len(r.m.stack[-1]["items"])): r.m.stack[-1]["i"] = j; r.m.wake("menu"); snap(f"sound{j}")
        out = os.environ.get("SHOTS")
        if out:
            from PIL import Image
            w, h = size; W = Image.new("L", (w*3+40, (h+10)*((len(shots)+2)//3)+10), 60)
            for k, im in enumerate(shots.values()): W.paste(im, (10+(k%3)*(w+10), 10+(k//3)*(h+10)))
            W.resize((W.width*2, W.height*2), 0).save(out)
    go(f, tmp_path)
def test_display_driver(tmp_path, monkeypatch):
    """Real luma driver against an SPI dummy: off really means off."""
    pytest.importorskip("luma.oled"); monkeypatch.setenv("PISURROUND_OLED", "ssd1322"); from luma.oled.device import ssd1322
    log = []
    class Bus:
        def command(self, *c): log.append(c)
        def data(self, d): log.append(("data", len(d)))
        def cleanup(self): pass
    async def f(r):
        fr = r.c.front; fr.opener = lambda: ssd1322(Bus(), width=256, height=64); t = asyncio.create_task(fr.run()); r.m.clock = __import__("time").monotonic
        await asyncio.sleep(.3); assert (0xAE,) in log and fr.lit is False; log.clear()
        await r.m.press(); await asyncio.sleep(.3); assert fr.lit and any(l[0] == "data" for l in log) and (0xAF,) in log
        n = len(log); await asyncio.sleep(.3); assert len(log) == n        # a still picture causes no load
        t.cancel(); await asyncio.gather(t, return_exceptions=True); assert (0xAE,) in log[-3:]
    go(f, tmp_path)
def test_display_settings_validated(tmp_path):
    async def f(r):
        for bad in ({"timeout": 0}, {"timeout": 99}, {"brightness": 0}, {"brightness": 2.5}, {"on_change": 1}, {"x": 1}):
            with pytest.raises(ValueError): await r.c.patch({"display": bad})
        await r.c.patch({"display": {"timeout": 20}}); assert r.c.cfg["display"]["timeout"] == 20
    go(f, tmp_path)

class Glass:
    """Simulated chip: 132 columns, 8 pages. Understands exactly the commands the driver sends."""
    TWO = {0xD5, 0xA8, 0xD3, 0x20, 0xDA, 0x81, 0xD8, 0xD9, 0xDB}
    def __init__(self, ready=True): self.ram = [[0xFF] * 132 for _ in range(8)]; self.on = None; self.page = self.col = 0; self.ready = ready; self.sent = 0; self.contrast = 0
    def command(self, *c):
        c = list(c)
        while c:
            x = c.pop(0)
            if x in self.TWO:
                v = c.pop(0)
                if x == 0x81: self.contrast = v
                if x == 0x20: assert v == 2
                if x == 0xA8: assert v == 31
            elif 0xB0 <= x <= 0xB7: self.page = x & 7
            elif x < 0x10: self.col = self.col & 0xF0 | x
            elif x < 0x20: self.col = self.col & 15 | (x & 15) << 4
            elif x in (0xAE, 0xAF): self.on = x == 0xAF
            else: assert x in (0x40, 0xA0, 0xA1, 0xC0, 0xC8, 0xA4, 0xA6), hex(x)
    def data(self, d):
        self.sent += 1
        for v in d: self.ram[self.page][self.col] = v; self.col += 1
    def cleanup(self): pass
    def image(self, offset=4): return [[self.ram[y // 8][x + offset] >> y % 8 & 1 for x in range(128)] for y in range(32)]
def test_small_driver_end_to_end(tmp_path):
    """Menu, picture and driver together: exactly the painted image ends up in the memory of the chip."""
    import oled223, time
    async def f(r):
        g = Glass(); fr = r.c.front; fr.opener = lambda: oled223.SSD1305(g); t = asyncio.create_task(fr.run()); r.m.clock = time.monotonic
        await asyncio.sleep(.2); assert g.on is False and not any(map(any, g.ram[:4]))
        await r.m.press(); await asyncio.sleep(.3); assert g.on is True
        im = oled223.render(r.m.scene()); assert g.image() == [[1 if im.getpixel((x, y)) else 0 for x in range(128)] for y in range(32)]
        assert not any(row[c] for row in g.ram[:4] for c in range(4)); n = g.sent; await asyncio.sleep(.3); assert g.sent == n
        r.m.sleep(); await asyncio.sleep(.2); assert g.on is False and not any(map(any, g.ram[:4]))
        t.cancel(); await asyncio.gather(t, return_exceptions=True); assert g.on is False
    go(f, tmp_path)
def test_small_driver_offset_and_flip():
    import oled223
    from PIL import Image
    dot = Image.new("1", (128, 32)); dot.putpixel((0, 9), 1)
    for kw, col in (({}, 4), ({"offset": 0}, 0), ({"flip": True}, 0)):
        g = Glass(); d = oled223.SSD1305(g, **kw); d.display(dot); assert g.ram[1][col] == 2 and sum(map(sum, g.ram[:4])) == 2
    with pytest.raises(ValueError): d.display(Image.new("L", (128, 32)))
def test_small_pins_follow_the_board(monkeypatch):
    """As shipped DC 24, RST 25. Neither may collide with knobs or IR."""
    import oled223, types
    seen = {}; mod = types.ModuleType("luma.core.interface.serial"); mod.spi = lambda **k: seen.update(k) or Glass()
    for n in ("luma", "luma.core", "luma.core.interface"): monkeypatch.setitem(sys.modules, n, types.ModuleType(n))
    monkeypatch.setitem(sys.modules, "luma.core.interface.serial", mod); oled223.open_oled()
    assert (seen["gpio_DC"], seen["gpio_RST"], seen["port"], seen["device"]) == (24, 25, 0, 0)
    assert not {24, 25, 8, 9, 10, 11} & {17, 27, 22, 5, 6, 13, 18}
def test_small_lines_scroll_and_never_collide():
    """Long texts scroll all the way through and stay in their column."""
    import oled223 as o
    sc = ("track", "A really very long song title (Remastered)", "A band with a long name & friends", "AirPlay  ·  Movie", "100")
    fr = [o.frame(sc, t / 20) for t in range(600)]; assert fr[0] == (0, 0)
    for i, (t, f, x, w) in enumerate(o.lines(sc)): assert max(q[i] for q in fr) == o.width(t, o.font(*f)) - w > 0
    a, b = o.render(sc, (0, 0)), o.render(sc, (0, 55)); vol = (128 - o.width("100", o.font(11, True)) - 2, 17, 128, 32)
    assert a.crop(vol).tobytes() == b.crop(vol).tobytes() and a.tobytes() != b.tobytes()
    assert o.frame(("track", "Short", "Band", "", "38"), 5) == (0, 0)
def test_small_hotspot_shows_all_three():
    import oled223 as o
    sc = ("hotspot", "PiSurround-7K3F", "surround", "192.168.4.1"); assert o.width(sc[1], o.font(12)) <= 128 - o.ICON      # the name stands still
    assert {o.frame(sc, t) for t in range(24)} == {(0, 0), ("web",)}; assert o.render(sc).tobytes() != o.render(sc, ("web",)).tobytes()
def test_language_from_the_menu_applies_at_once(tmp_path):
    async def f(r):
        await r.m.press(); await r.m.press(); await r.to("menu.language"); i = r.m.stack[0]["i"]; await r.m.press(); await r.to("de"); await r.m.press()
        assert r.c.cfg["language"] == "de" and len(r.m.stack) == 1 and r.m.stack[0]["i"] == i and r.m.stack[0]["title"] == "Menü"
        await r.to("menu.night"); assert r.m.scene()[2][r.m.scene()[3]][:2] == ("Nachtmodus", "aus")
        await r.c.action("mute"); r.m.wake("home"); assert r.m.scene()[3] == "Film"; a = front.render(("volume", 5, True)).tobytes()
        await r.c.patch({"language": "en"}); assert r.m.scene()[3] == "Movie" and front.render(("volume", 5, True)).tobytes() != a
    go(f, tmp_path)
@pytest.mark.parametrize("lang", ["en", "de"])
def test_small_display_fits_or_scrolls_every_menu_text(lang):
    """Titles may scroll, but values, hints and labels next to something else must fit."""
    import i18n, oled223 as o
    i18n.use(lang); w = lambda k, f: o.width(i18n.t(k), o.font(*f))
    for k in ("menu.selected", "menu.open", "menu.press", "menu.on_change_yes", "menu.on_change_no"): assert w(k, o.SMALL) <= 128 - o.width("13/13", o.font(*o.SMALL)) - 5, k
    for k in ("oled.browser", "oled.test"): assert w(k, o.SMALL) <= 128, k
    assert w("oled.mute", (24, True)) <= 106 and all(o.width(i18n.t("source." + k), o.font(*o.BIG)) <= 112 for k in ("tv", "airplay", "spotify", "bluetooth")) and w("oled.auto", o.BIG) <= 112
