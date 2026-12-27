"""Alle Ansichten des 2,23"-Displays als Übersicht, gemalt vom echten Menü und Renderer.  python3 tests/gallery.py bild.png"""
import asyncio, os, pathlib, sys, tempfile
sys.path[:0] = [os.path.dirname(__file__), os.path.join(os.path.dirname(__file__), "..", "control")]
import oled223 as o
from test_front import Rig
from PIL import Image, ImageDraw, ImageFont
Z = 5; groups = []
async def shots(tmp):
    r = Rig(tmp); m = r.m; c = r.c; c.net.state = {"mode": "station", "ssid": "Zuhause", "hotspot_name": "PiSurround-7K3F", "hotspot": None}
    def group(t): groups.append((t, []))
    def snap(n, move=()): groups[-1][1].append((n, o.render(m.scene(), move)))
    async def menu(*path):
        m.sleep(); await m.press()
        if m.view == "home": await m.press()
        for p in path: await r.to(p); await m.press()
    group("Im Alltag"); await m.press(); snap("Knopf gedrückt: Quelle, Lautstärke")
    m.sleep(); await c.action("volume_up"); await c.patch({"volume": 38}); snap("Lautstärke drehen"); await c.action("mute"); snap("Stumm"); await c.action("mute")
    m.sleep(); await m.turn(1); await m.turn(1); snap("Quelle wählen"); m.pick_at = None; m.sleep()
    c.status.update(source="spotify"); c.now.current = lambda: {"title": "Nordlicht", "artist": "Beispielband", "album": ""}; await m.press(); snap("Musik: Titel und Interpret")
    c.now.current = lambda: {"title": "Ein ziemlich langer Titel", "artist": "Beispielorchester mit Chor", "album": ""}
    snap("Langer Titel läuft durch", o.frame(m.scene(), 2.6)); c.now.current = lambda: None; c.status.update(source="tv")
    group("Menü"); await menu(); n = len(m.stack[0]["items"])
    for i in range(n): m.stack[0]["i"] = i; snap(m.item().text)
    group("Klang anpassen"); await menu("Klang anpassen")
    for i in range(len(m.stack[-1]["items"])): m.stack[-1]["i"] = i; snap(m.item().text)
    group("Werte einstellen")
    for p in (["Nachtmodus"], ["Stimmen anheben"], ["Klang anpassen", "Bass"], ["Klang anpassen", "Subwoofer"], ["Klang anpassen", "TV-Ton verzögern"], ["Anzeige", "Helligkeit"], ["Anzeige", "Geht aus nach"]): await menu(*p); await m.turn(1); snap(p[-1])
    group("Auswahllisten und Info")
    for p in ("Klangprofil", "Stereo verteilen"):
        await menu(p)
        for i in range(len(m.stack[-1]["items"])): m.stack[-1]["i"] = i; snap(p)
    for p in ("Anzeige", "Netzwerk", "Info", "Herunterfahren", "Werkseinstellungen"):
        await menu(p)
        for i in range(len(m.stack[-1]["items"])): m.stack[-1]["i"] = i; snap(p)
    group("Boxen testen"); await menu("Boxen testen")
    for _ in range(6): snap("Testton"); await m.turn(1)
    group("Einrichten und Meldungen"); c.net.state["hotspot"] = {"ssid": "PiSurround-7K3F", "password": "pisurround", "address": "10.51.0.1"}; m.stack = []; m.wake("hotspot", 600); snap("Hotspot: Name und Passwort"); snap("im Wechsel: Adresse", ("web",)); c.net.state["hotspot"] = None
    for a, b in (("Verbinde …", "Zuhause"), ("pisurround.local", "Zuhause  ·  192.168.1.42"), ("Bluetooth offen", "2 Minuten lang am Handy koppeln"), ("Fährt herunter", "Nach 15 Sekunden Strom trennen")): m.note = (a, b); m.wake("note"); snap("Meldung", o.frame(m.scene(), 0))
    c.online = False; m.sleep(); await m.press(); snap("Karte fehlt")
def sheet(path):
    tmp = pathlib.Path(tempfile.mkdtemp()); asyncio.run(shots(tmp)); f = lambda s: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", s)
    cols, cw, ch, pad = 4, o.W * Z + 24, o.H * Z + 24 + 34, 28
    H = 90 + sum(70 + -(-len(g) // cols) * (ch + 14) for _, g in groups); im = Image.new("RGB", (cols * (cw + pad) + pad, H), "#ebe7dd"); d = ImageDraw.Draw(im); y = 74
    d.text((pad, 24), "Was am Rand abgeschnitten ist, läuft auf dem Gerät durch.", font=f(26), fill="#5c564c")
    for t, g in groups:
        d.text((pad, y), t, font=f(34), fill="#2b2926"); y += 60
        for i, (n, s) in enumerate(g):
            x = pad + i % cols * (cw + pad); yy = y + i // cols * (ch + 14); d.rounded_rectangle((x, yy, x + cw, yy + o.H * Z + 24), 6, fill="#08090a")
            big = s.resize((o.W * Z, o.H * Z), 0).convert("L"); im.paste(Image.new("RGB", big.size, "#f4f6ff"), (x + 12, yy + 12), big); d.text((x + 2, yy + o.H * Z + 28), n, font=f(19), fill="#5c564c")
        y += -(-len(g) // cols) * (ch + 14) + 10
    im.save(path); print(im.size, sum(len(g) for _, g in groups))
if __name__ == "__main__": sheet(sys.argv[1])
