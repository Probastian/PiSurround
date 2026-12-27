"""Kleines Display: Waveshare 2.23inch OLED HAT, 128x32 Punkte, reines Schwarzweiss.

Eigene Bilder statt verkleinerter: höchstens zwei Zeilen, die obere gross. Was zu lang ist, läuft durch.
Dazu ein kleiner Treiber, weil ältere luma-Pakete (vor 3.15) den SSD1305 nicht kennen."""
import os

W, H = 128, 32

# --- Treiber ------------------------------------------------------------------
class SSD1305:
    """Seitenweise Ausgabe, wie im Beispielcode des Herstellers. Der Chip hat 132 Spalten, das Glas nutzt 128 ab Spalte 4.
    Waveshare nennt auf der Produktseite inzwischen den SSD1309. Der versteht dieselben Befehle, beginnt aber
    womöglich bei Spalte 0: dafür gibt es PISURROUND_OLED_OFFSET."""
    mode, size = "1", (W, H)
    def __init__(self, bus, offset=4, flip=False):
        self.bus, self.offset = bus, offset
        bus.command(0xAE, 0xD5, 0xF0, 0xA8, H - 1, 0xD3, 0x00, 0x40, 0x20, 0x02,     # aus, Takt, 32 Zeilen, seitenweise
                    0xA0 if flip else 0xA1, 0xC0 if flip else 0xC8, 0xDA, 0x12, 0x81, 0x80,
                    0xD8, 0x05, 0xD9, 0xC2, 0xDB, 0x08, 0xA4, 0xA6)
        if flip: self.offset = 0                                                       # gedreht zählt der Chip von der anderen Seite
        self.clear()
    def contrast(self, v): self.bus.command(0x81, max(0, min(255, v)))
    def show(self): self.bus.command(0xAF)
    def hide(self): self.bus.command(0xAE)
    def clear(self):
        """Auch die vier Spalten neben dem Bild leeren, dort steht nach dem Einschalten Zufall."""
        for p in range(H // 8): self.bus.command(0xB0 + p, 0x00, 0x10); self.bus.data([0] * 132)
    def display(self, im):
        if im.size != self.size or im.mode != "1": raise ValueError("Bild muss 128x32 in Schwarzweiss sein")
        px = im.load()
        for p in range(H // 8):
            row = [sum(1 << b for b in range(8) if px[x, p * 8 + b]) for x in range(W)]
            self.bus.command(0xB0 + p, self.offset & 15, 0x10 | self.offset >> 4); self.bus.data(row)

def open_oled():
    from luma.core.interface.serial import spi
    env = os.environ.get
    return SSD1305(spi(port=0, device=0, gpio_DC=int(env("PISURROUND_OLED_DC") or 24), gpio_RST=int(env("PISURROUND_OLED_RST") or 25),
                       bus_speed_hz=4000000), offset=int(env("PISURROUND_OLED_OFFSET") or 4), flip=env("PISURROUND_OLED_FLIP") == "1")

# --- Schrift ------------------------------------------------------------------
# DejaVu ist für genau solche harten Pixel nachgearbeitet, Inter sähe hier zerfranst aus.
_fonts = {}
def font(size, bold=False):
    from PIL import ImageFont
    k = (size, bold)
    if k not in _fonts:
        p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
        _fonts[k] = ImageFont.truetype(p, size, layout_engine=ImageFont.Layout.BASIC) if os.path.exists(p) else ImageFont.load_default(size)
    return _fonts[k]
_probe = None
def width(t, f):
    global _probe
    if _probe is None:
        from PIL import Image, ImageDraw
        _probe = ImageDraw.Draw(Image.new("1", (1, 1))); _probe.fontmode = "1"
    return round(_probe.textlength(t, f))

BIG, SMALL = (16, True), (11, False)
ICON = 14            # Platz für ein Symbol links

def big(t, w):
    """Etwas kleiner, wenn der Text dann stehen bleiben kann, sonst gross und laufend."""
    return next((f for f in (BIG, (14, True), (13, True), (12, True)) if width(t, font(*f)) <= w), BIG)

def lines(sc):
    """Die Zeilen einer Ansicht: (Text, Schrift, linker Rand, verfügbare Breite). Nur diese dürfen laufen."""
    k = sc[0]
    if k == "home":
        _, head, sub, prof, v, mute = sc; r = width("Stumm", font(*SMALL)) if mute else width(str(v), font(*BIG))
        return [(head, big(head, W - r - 5), 0, W - r - 5), (f"{sub} · {prof}" if sub else prof, SMALL, 0, W)]
    if k == "track": return [(sc[1], big(sc[1], W), 0, W), (sc[2], SMALL, 0, W - width(sc[4], font(11, True)) - 6)]
    if k == "note": return [(sc[1], big(sc[1], W), 0, W), (sc[2], SMALL, 0, W)]
    if k == "menu":
        t, val, sub = sc[2][sc[3]]; n = width(f"{sc[4] + sc[3] + 1}/{sc[5]}", font(*SMALL))
        hint = "ausgewählt" if val == "\u2713" else val or ("öffnen" if sub else "drücken")
        return [(t, big(t, W), 0, W), (hint, SMALL, 0, W - n - 5)]
    if k == "edit": return [(sc[1], SMALL, 0, W - width(sc[2], font(*BIG)) - 5)]
    if k == "test": return [(sc[1], big(sc[1], 92), 0, 92), ("Testton", SMALL, 0, 92)]
    if k == "hotspot": return [(sc[1], (12, False), ICON, W - ICON), (sc[2], (12, False), ICON, W - ICON)]
    return []

def travel(over, t):
    """Kurz stehen, durchlaufen, stehen, zurückspringen."""
    if not over: return 0
    run = over / 40; t %= run + 3.5
    return 0 if t < 1.5 else min(over, round((t - 1.5) * 40))
def frame(sc, t):
    """Bewegungszustand zur Zeit t seit Beginn der Ansicht. Ändert er sich nicht, wird nicht neu gemalt."""
    if sc[0] == "hotspot" and t % 12 >= 8: return ("web",)
    return tuple(travel(max(0, width(x, font(*f)) - w), t) for x, f, _, w in lines(sc))

# --- Zeichnen -------------------------------------------------------------------
def render(sc, move=()):
    from PIL import Image, ImageDraw
    im = Image.new("1", (W, H), 0); d = ImageDraw.Draw(im); d.fontmode = "1"; kind = sc[0]; move = move or (0, 0)
    def text(x, y, t, f, anchor="ls"): d.text((x, y), t, font=font(*f), fill=1, anchor=anchor)
    def line(i, y):
        t, f, x, w = lines(sc)[i]; strip = Image.new("1", (max(1, w), H), 0); s = ImageDraw.Draw(strip); s.fontmode = "1"
        s.text((-move[i], y), t, font=font(*f), fill=1, anchor="ls"); im.paste(strip, (x, 0), strip)
    def bar(x, y, w, h, v):
        d.rectangle((x, y, x + w - 1, y + h - 1), outline=1)
        if v > 0: d.rectangle((x + 2, y + 2, x + 2 + round((w - 5) * min(1, v)), y + h - 3), fill=1)
    if kind == "volume":
        _, v, mute = sc
        if mute: text(0, 23, "Stumm", (24, True)); d.line((110, 8, 125, 23), fill=1, width=2); d.line((125, 8, 110, 23), fill=1, width=2)
        else: text(-1, 27, str(v), (30, True)); bar(66, 9, 62, 14, v / 100)
    elif kind == "home":
        line(0, 14); line(1, 29)
        if sc[5]: text(W - 1, 13, "Stumm", SMALL, "rs")
        else: text(W - 1, 14, str(sc[4]), BIG, "rs")
    elif kind == "track": line(0, 14); line(1, 29); text(W - 1, 29, sc[4], (11, True), "rs")
    elif kind == "note": line(0, 14); line(1, 29)
    elif kind == "source":
        _, name, i, n = sc; text(W // 2, 18, name, BIG, "ms")
        d.polygon([(0, 12), (5, 7), (5, 17)], fill=1); d.polygon([(127, 12), (122, 7), (122, 17)], fill=1)
        for k in range(n):
            x = W // 2 - (n - 1) * 5 + k * 10
            d.rectangle((x - 2, 26, x + 2, 30), fill=1) if k == i else d.rectangle((x - 1, 27, x + 1, 29), fill=1)
    elif kind == "menu":
        line(0, 14); line(1, 29); text(W - 1, 29, f"{sc[4] + sc[3] + 1}/{sc[5]}", SMALL, "rs")
    elif kind == "edit":
        line(0, 13); text(W - 1, 14, sc[2], BIG, "rs"); bar(0, 20, W, 11, sc[3])
    elif kind == "test":
        line(0, 13); line(1, 29); pos = {"FL": (99, 4), "FC": (111, 4), "FR": (123, 4), "RL": (99, 27), "RR": (123, 27), "LFE": (103, 15)}
        for k, (x, y) in pos.items(): d.rectangle((x - 4, y - 4, x + 4, y + 4), fill=1) if k == sc[2] else d.rectangle((x - 2, y - 2, x + 2, y + 2), outline=1)
        d.point([(111, 17), (110, 18), (112, 18), (111, 19)], fill=1)
    elif kind == "hotspot":
        if move == ("web",): text(0, 11, "Dann im Browser:", SMALL); text(0, 28, sc[3], (14, True) if width(sc[3], font(14, True)) <= W else SMALL)
        else:
            line(0, 13); line(1, 29)
            for r in (4, 8): d.arc((5 - r, 11 - r, 5 + r, 11 + r), 225, 315, fill=1)             # WLAN-Fächer
            d.rectangle((4, 10, 6, 12), fill=1)
            d.ellipse((0, 21, 6, 27), outline=1); d.line((6, 24, 11, 24), fill=1); d.line((9, 24, 9, 26), fill=1); d.line((11, 24, 11, 27), fill=1)   # Schlüssel
    return im
