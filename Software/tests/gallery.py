"""Every screen of the 2.23" display on one sheet, painted by the real menu and renderer.  python3 tests/gallery.py picture.png [language]"""
import asyncio, os, pathlib, sys, tempfile
sys.path[:0] = [os.path.dirname(__file__), os.path.join(os.path.dirname(__file__), "..", "control")]
import i18n, oled223 as o
from i18n import t
from test_front import Rig
from PIL import Image, ImageDraw, ImageFont
Z = 5; groups = []
async def shots(tmp, lang):
    r = Rig(tmp); m = r.m; c = r.c; c.net.state = {"mode": "station", "ssid": "Home", "hotspot_name": "PiSurround-7K3F", "hotspot": None}; await c.patch({"language": lang})
    def group(name): groups.append((name, []))
    def snap(n, move=()): groups[-1][1].append((n, o.render(m.scene(), move)))
    async def menu(*path):
        m.sleep(); await m.press()
        if m.view == "home": await m.press()
        for p in path: await r.to(p); await m.press()
    async def each(p):
        await menu(p)
        for i in range(len(m.stack[-1]["items"])): m.stack[-1]["i"] = i; snap(t(p))
    group("Everyday"); await m.press(); snap("Knob pressed: source, volume")
    m.sleep(); await c.action("volume_up"); await c.patch({"volume": 38}); snap("Turning the volume"); await c.action("mute"); snap("Muted"); await c.action("mute")
    m.sleep(); await m.turn(1); await m.turn(1); snap("Picking a source"); m.pick_at = None; m.sleep()
    await c.select.set_devices([{"id": "bt_aabbccdd0011", "name": "Somebody's phone with a long name", "active": False}]); await m.turn(-1); snap("A Bluetooth device"); m.pick_at = None; m.sleep(); await c.select.set_devices(None)
    c.status.update(source="spotify"); c.now.current = lambda: {"title": "Northern Light", "artist": "Example Band", "album": ""}; await m.press(); snap("Music: title and artist")
    c.now.current = lambda: {"title": "A rather long song title", "artist": "Example orchestra with choir", "album": ""}
    snap("A long title scrolls", o.frame(m.scene(), 2.6)); c.now.current = lambda: None; c.status.update(source="tv")
    group("Menu"); await menu(); n = len(m.stack[0]["items"])
    for i in range(n): m.stack[0]["i"] = i; snap(m.item().text)
    group("Adjust sound"); await each("menu.sound")
    group("Sources"); await each("menu.sources"); await c.patch({"source": "tv"}); await menu("menu.sources"); snap("While a source is held")
    group("Setting values")
    for p in (["menu.night"], ["menu.dialog"], ["menu.sound", "sound.bass"], ["menu.sound", "speaker.LFE"], ["menu.sound", "menu.lipsync"], ["menu.sources", "sources.return"], ["menu.display", "display.brightness"], ["menu.display", "display.timeout"]): await menu(*p); await m.turn(1); snap(t(p[-1]))
    group("Lists and info")
    for p in ("menu.profile", "menu.upmix", "menu.display", "menu.language", "menu.network", "menu.info", "menu.poweroff", "menu.reset"): await each(p)
    group("Test speakers"); await menu("menu.test")
    for _ in range(6): snap(t("oled.test")); await m.turn(1)
    group("Setup and messages"); c.net.state["hotspot"] = {"ssid": "PiSurround-7K3F", "password": "pisurround", "address": "10.51.0.1"}; m.stack = []; m.wake("hotspot", 600); snap("Hotspot: name and password"); snap("alternating: address", ("web",)); c.net.state["hotspot"] = None
    for a, b in ((t("note.connecting"), "Home"), ("pisurround.local", "Home  ·  192.168.1.42"), (t("note.pair"), t("note.pair_text")), (t("note.poweroff"), t("note.poweroff_text"))): m.note = (a, b); m.wake("note"); snap("Message", o.frame(m.scene(), 0))
    c.online = False; m.sleep(); await m.press(); snap("Card missing")
def sheet(path, lang="en"):
    tmp = pathlib.Path(tempfile.mkdtemp()); asyncio.run(shots(tmp, lang)); f = lambda s: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", s)
    cols, cw, ch, pad = 4, o.W * Z + 24, o.H * Z + 24 + 34, 28
    H = 90 + sum(70 + -(-len(g) // cols) * (ch + 14) for _, g in groups); im = Image.new("RGB", (cols * (cw + pad) + pad, H), "#ebe7dd"); d = ImageDraw.Draw(im); y = 74
    d.text((pad, 24), f"Display language: {i18n.names()[lang]}. Whatever is cut off at the edge scrolls on the device.", font=f(26), fill="#5c564c")
    for name, g in groups:
        d.text((pad, y), name, font=f(34), fill="#2b2926"); y += 60
        for i, (n, s) in enumerate(g):
            x = pad + i % cols * (cw + pad); yy = y + i // cols * (ch + 14); d.rounded_rectangle((x, yy, x + cw, yy + o.H * Z + 24), 6, fill="#08090a")
            big = s.resize((o.W * Z, o.H * Z), 0).convert("L"); im.paste(Image.new("RGB", big.size, "#f4f6ff"), (x + 12, yy + 12), big); d.text((x + 2, yy + o.H * Z + 28), n, font=f(19), fill="#5c564c")
        y += -(-len(g) // cols) * (ch + 14) + 10
    im.save(path); print(im.size, sum(len(g) for _, g in groups))
if __name__ == "__main__": sheet(*sys.argv[1:])
