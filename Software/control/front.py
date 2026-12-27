"""Bedienung am Gerät: OLED und Menüknopf. Standard ist das 2,23"-Display (128x32, siehe oled223.py), wahlweise 3,12" (256x64, SSD1322).

Grundregel: Das Display ist aus. Es geht nur an, wenn jemand etwas bedient, und danach wieder aus.
Menu enthält die ganze Logik ohne Hardware, render() malt ein Bild, Front spricht mit dem Display."""
import asyncio, os, socket, time
from pathlib import Path

W, H = 256, 64
SRC = {"auto": "Automatisch", "tv": "TV", "airplay": "AirPlay", "spotify": "Spotify", "bluetooth": "Bluetooth"}
UPMIX = {"stereo": "Nur vorn", "matrix": "Surround", "all": "Alle Boxen"}
FMT = {"none": "Kein Signal", "checking": "Prüfe Signal", "pcm": "Stereo", "dolby_digital": "Dolby Digital", "dts": "DTS",
       "unsupported": "Format unbekannt", "suspect": "Signal gestört"}
SPK = [("FL", "Vorn links"), ("FC", "Center"), ("FR", "Vorn rechts"), ("RR", "Hinten rechts"), ("RL", "Hinten links"), ("LFE", "Subwoofer")]
NIGHT = ["aus", "sanft", "mittel", "stark"]
SETTLE = .8          # so lange nach dem letzten Dreh wird die gewählte Quelle übernommen
REQUESTS = Path(os.environ.get("PISURROUND_REQUESTS", "/run/pisurround-control"))

def signed(v): return "0 dB" if not v else f"{v:+g} dB".replace("-", "\u2212")

class Item:
    """Menüzeile. value() = Text rechts, open = Untermenü, turn = Wert ändern, do = sofort ausführen."""
    def __init__(self, text, value=None, open=None, turn=None, do=None, bar=None):
        self.text, self.value, self.open, self.turn, self.do, self.bar = text, value or (lambda: ""), open, turn, do, bar

class Menu:
    def __init__(self, ctl, clock=time.monotonic):
        self.c, self.clock = ctl, clock
        self.view = "off"; self.until = 0; self.stack = []; self.pick = 0; self.pick_at = None; self.note = ("", ""); self.seen = None

    # --- Zustand ---------------------------------------------------------
    def cfg(self): return self.c.cfg["display"]
    def wake(self, view, seconds=None): self.view = view; self.until = self.clock() + (seconds or self.cfg()["timeout"])
    def sleep(self): self.view = "off"; self.stack = []; self.pick_at = None
    def prof(self): return self.c.cfg["profiles"][self.c.cfg["profile"]]

    def net_changed(self, old, new):
        """Der Hotspot meldet sich von selbst, sonst wüsste niemand, wohin. Auch das Ergebnis der WLAN-Suche ist kurz zu sehen."""
        old = old or {}; new = new or {}; h = new.get("hotspot")
        if h and not old.get("hotspot"): self.stack = []; self.wake("hotspot", 600)
        elif not h and self.view == "hotspot": self.sleep()
        if new.get("busy") and not old.get("busy"): self.stack = []; self.note = ("Verbinde …", new["busy"]); self.wake("note", 40)
        elif new.get("mode") == "station" and new.get("ip") and old.get("busy"): self.stack = []; self.note = ("pisurround.local", f"{new['ssid']}  ·  {new['ip']}"); self.wake("note", 120)
    async def tick(self):
        """Regelmässig aufrufen: übernimmt die Quellenwahl und schaltet das Display aus."""
        now = self.clock()
        if self.pick_at and now >= self.pick_at: await self.take_source()
        if self.view != "off" and now >= self.until:
            if self.view == "test": await self.c.testtone("off")
            self.sleep()
    def changed(self):
        """Nach jeder Änderung, egal von wo. Zeigt Lautstärke, Quelle und Profil kurz an."""
        c = self.c.cfg; now = (round(c["volume"]), c["mute"], c["source"], c["profile"], self.c.now.current()); old, self.seen = self.seen, now
        if old is None or old == now or self.view in ("menu", "edit", "test", "source", "note", "hotspot"): return
        if now[:2] != old[:2]: self.wake("volume", min(3, self.cfg()["timeout"]))
        elif self.cfg()["on_change"] and now[2:4] + (now[4] or old[4],) != old[2:]: self.wake("home", min(6, self.cfg()["timeout"]))

    # --- Menüknopf -------------------------------------------------------
    async def turn(self, n):
        v = self.view
        if v in ("off", "home", "volume", "note", "source", "hotspot"):       # direkt drehen = Quelle wählen
            k = list(SRC)
            if v != "source": self.pick = k.index(self.c.cfg["source"])
            self.pick = (self.pick + n) % len(k); self.pick_at = self.clock() + SETTLE; self.wake("source")
        elif v == "menu":
            m = self.stack[-1]; m["i"] = max(0, min(len(m["items"]) - 1, m["i"] + n)); self.wake("menu")
        elif v == "edit": self.wake("edit"); await self.item().turn(n)
        elif v == "test":
            m = self.stack[-1]; m["i"] = (m["i"] + n) % len(SPK); self.wake("test", 8); await self.c.testtone(SPK[m["i"]][0])
    async def press(self):
        v = self.view
        if v == "source": await self.take_source()
        elif v in ("off", "volume", "note", "hotspot"): self.wake("home")
        elif v == "home": self.enter("Menü", self.root())
        elif v == "edit": self.wake("menu")
        elif v == "test": await self.c.testtone("off"); self.stack.pop(); self.wake("menu")
        elif v == "menu":
            it = self.item(); self.wake("menu")
            if it.open: self.enter(it.text, it.open())
            elif it.turn: self.wake("edit")
            elif it.do: await it.do()
    async def long(self):
        """Lang drücken = eine Ebene zurück, ganz oben = Display aus."""
        if self.view == "test": await self.c.testtone("off"); self.stack.pop(); self.wake("menu")
        elif self.view == "edit": self.wake("menu")
        elif self.view == "menu" and len(self.stack) > 1: self.stack.pop(); self.wake("menu")
        else: self.sleep()

    def item(self): m = self.stack[-1]; return m["items"][m["i"]]
    def enter(self, title, items, i=0): self.stack.append({"title": title, "items": items, "i": i}); self.wake("menu")
    async def take_source(self):
        self.pick_at = None; await self.c.patch({"source": list(SRC)[self.pick]}); self.wake("home", 3)

    # --- Inhalt des Menüs ------------------------------------------------
    def root(self):
        c = self.c; P = self.prof
        def level(chs, get=None):
            async def f(n): await c.patch({"sound": {"gains": {q: max(-24, min(12, P()["gains"][q] + n)) for q in chs}}})
            return dict(value=lambda: signed(P()["gains"][chs[0]]), turn=f, bar=lambda: (P()["gains"][chs[0]] + 24) / 36)
        def choices(names, current, apply):
            def build():
                def one(k, t):
                    async def go(): await apply(k); self.stack.pop(); self.wake("menu")
                    return Item(t, value=lambda: "\u2713" if current() == k else "", do=go)
                return [one(k, t) for k, t in names()]
            return build
        async def test(): self.stack.append({"title": "Testton", "items": [], "i": 0}); self.wake("test", 8); await c.testtone(SPK[0][0])
        def sound(key, lo, hi, step=1, unit=signed):
            async def f(n): await c.patch({"sound": {key: max(lo, min(hi, P()[key] + n * step))}})
            return dict(value=lambda: unit(P()[key]), turn=f, bar=lambda: (P()[key] - lo) / (hi - lo))
        async def loud(): await c.patch({"sound": {"loudness": not P()["loudness"]}})
        async def lips(n): await c.patch({"lipsync": max(0, min(200, c.cfg["lipsync"] + 5 * n))})
        async def bright(n): await c.patch({"display": {"brightness": max(1, min(10, self.cfg()["brightness"] + n))}})
        async def timeout(n): await c.patch({"display": {"timeout": max(3, min(60, self.cfg()["timeout"] + n))}})
        async def onchange(): await c.patch({"display": {"on_change": not self.cfg()["on_change"]}})
        async def pair(): self.request("pair", "Bluetooth offen", "2 Minuten lang am Handy koppeln")
        async def off(): self.request("poweroff", "Fährt herunter", "Nach 15 Sekunden Strom trennen")
        async def spot(on):
            try: await c.net.request("hotspot", on=on); self.stack = []; self.note = ("Hotspot startet" if on else "Hotspot aus", "Zugang erscheint gleich" if on else "Sucht das WLAN"); self.wake("note", 12)
            except ValueError as e: self.stack = []; self.note = ("Geht gerade nicht", str(e)); self.wake("note", 12)
        async def show(): self.stack = []; self.wake("hotspot", 120)
        async def wipe():
            try: await c.net.request("reset"); self.stack = []; self.note = ("Wird zurückgesetzt", "Startet neu, dann kommt der Hotspot"); self.wake("note", 60)
            except ValueError as e: self.stack = []; self.note = ("Geht gerade nicht", str(e)); self.wake("note", 12)
        def wlan():
            n = c.net.state or {}
            on = [Item("Zugang anzeigen", do=show), Item("Hotspot beenden", do=lambda: spot(False))] if n.get("hotspot") else [Item("Hotspot starten", do=lambda: spot(True))]
            return [Item("WLAN", lambda: (c.net.state or {}).get("ssid") or "nicht verbunden"), Item("Hotspot", lambda: (c.net.state or {}).get("hotspot_name", "")), *on]
        async def back(): self.stack.pop(); self.wake("menu")
        async def close(): self.sleep()
        return [
            Item("Klangprofil", lambda: c.cfg["profile"], open=choices(lambda: [(k, k) for k in c.cfg["profiles"]], lambda: c.cfg["profile"], lambda k: c.patch({"profile": k}))),
            Item("Nachtmodus", **sound("night", 0, 3, unit=lambda v: NIGHT[v])),
            Item("Stimmen anheben", **sound("dialog", 0, 9)),
            Item("Klang anpassen", open=lambda: [
                Item("Bass", **sound("bass", -10, 10)), Item("Höhen", **sound("treble", -10, 10)),
                Item("Loudness", lambda: "an" if P()["loudness"] else "aus", do=loud),
                Item("Center", **level(["FC"])), Item("Subwoofer", **level(["LFE"])), Item("Hinten", **level(["RL", "RR"])),
                Item("TV-Ton verzögern", lambda: f"{c.cfg['lipsync']:g} ms", turn=lips, bar=lambda: c.cfg["lipsync"] / 200)]),
            Item("Stereo verteilen", lambda: UPMIX[P()["upmix"]], open=choices(lambda: UPMIX.items(), lambda: P()["upmix"], lambda k: c.patch({"sound": {"upmix": k}}))),
            Item("Boxen testen", do=test),
            Item("Bluetooth koppeln", do=pair),
            Item("Anzeige", open=lambda: [
                Item("Helligkeit", lambda: str(self.cfg()["brightness"]), turn=bright, bar=lambda: self.cfg()["brightness"] / 10),
                Item("Geht aus nach", lambda: f"{self.cfg()['timeout']} s", turn=timeout, bar=lambda: self.cfg()["timeout"] / 60),
                Item("Bei Titelwechsel", lambda: "zeigen" if self.cfg()["on_change"] else "aus lassen", do=onchange)]),
            *([Item("Netzwerk", open=wlan)] if c.net.state else []),
            Item("Info", open=self.info),
            Item("Herunterfahren", open=lambda: [Item("Nein, zurück", do=back), Item("Ja, herunterfahren", do=off)]),
            *([Item("Werkseinstellungen", open=lambda: [Item("Nein, zurück", do=back), Item("Ja, alles löschen", do=wipe)])] if c.net.state else []),
            Item("Menü schließen", do=close)]
    def info(self):
        s = self.c.status
        def temp():
            try: return f"{int(Path('/sys/class/thermal/thermal_zone0/temp').read_text()) / 1000:.0f} °C"
            except (OSError, ValueError): return "?"
        def ip():
            q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try: q.connect(("192.0.2.1", 9)); return q.getsockname()[0]      # sendet nichts, fragt nur die Route ab
            except OSError: return "kein Netz"
            finally: q.close()
        return [Item("Adresse", ip), Item("Ton vom TV", lambda: FMT.get(self.c.status.get("tv_format"), "?")),
                Item("Verzögerung", lambda: f"{self.c.status.get('buffer_ms', 0):.0f} ms"), Item("Prozessor", temp),
                Item("Soundkarte", lambda: "bereit" if self.c.online and self.c.status.get("out_open") else "fehlt")]
    def request(self, what, title, text):
        """Der Dienst hat keine Root-Rechte. systemd wartet auf genau diese zwei Dateinamen."""
        try: (REQUESTS / what).touch(); self.note = (title, text)
        except OSError: self.note = ("Geht gerade nicht", "Dienst nicht eingerichtet")
        self.stack = []; self.wake("note", 12)

    # --- Was ist zu sehen? Einfache Daten, damit nur bei Änderungen gemalt wird
    def scene(self):
        c, s = self.c.cfg, self.c.status; v = self.view
        if v == "off": return ("off",)
        if v == "volume": return ("volume", round(c["volume"]), c["mute"])
        if v == "note": return ("note", *self.note)
        if v == "hotspot":
            h = (self.c.net.state or {}).get("hotspot")
            return ("hotspot", h["ssid"], h["password"], h["address"]) if h else ("note", "Hotspot ist aus", "")
        if v == "source": k = list(SRC); return ("source", SRC[k[self.pick]], self.pick, len(k))
        if v == "test": i = self.stack[-1]["i"]; return ("test", SPK[i][1], SPK[i][0])
        if v == "home":
            if not self.c.online or not s.get("out_open"): return ("note", "Kein Ton möglich", "Soundkarte nicht gefunden")
            src = s.get("source", "tv"); act = s.get("active", True)
            head = SRC.get(src, src) if act else SRC[c["source"]]
            t = self.c.now.current()
            if t: return ("track", t["title"], t["artist"] or t["album"], f"{head}  ·  {c['profile']}", "Stumm" if c["mute"] else str(round(c["volume"])))
            sub = (FMT.get(s.get("tv_format"), "") if src == "tv" else "Stereo") if act else "bereit"
            return ("home", head, sub, c["profile"], round(c["volume"]), c["mute"])
        m = self.stack[-1]
        if v == "edit": it = self.item(); return ("edit", it.text, it.value(), round(it.bar() if it.bar else 0, 3))
        i, n = m["i"], len(m["items"]); top = max(0, min(i - 1, n - 3))
        return ("menu", m["title"], tuple((q.text, q.value(), bool(q.open)) for q in m["items"][top:top + 3]), i - top, top, n)

# --- Zeichnen ---------------------------------------------------------------
_fonts = {}
def font(size, bold=False):
    from PIL import ImageFont
    k = (size, bold)
    if k not in _fonts:
        for p in ([f"/usr/share/fonts/opentype/inter/Inter-{'SemiBold' if bold else 'Medium'}.otf"] +
                  [f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"]):
            if os.path.exists(p): _fonts[k] = ImageFont.truetype(p, size); break
        else: _fonts[k] = ImageFont.load_default(size)
    return _fonts[k]
def fit(d, text, size, width, bold=False):
    """Schrift verkleinern, notfalls kürzen, damit nichts aus dem Bild läuft."""
    while size > 13 and d.textlength(text, font(size, bold)) > width: size -= 1
    f = font(size, bold)
    if d.textlength(text, f) > width:
        while text and d.textlength(text + "…", f) > width: text = text[:-1]
        text += "…"
    return text, f

def overflow(sc):
    """Um wie viele Punkte ein Titel zu breit für das Display ist."""
    return max(0, round(font(24, True).getlength(sc[1])) - 246) if sc[0] == "track" else 0
def scroll(over, t):
    """Langer Titel: kurz stehen, durchlaufen, stehen, zurück. In Zweierschritten, das spart Rechenzeit."""
    if not over: return 0
    run = over / 45; t %= 2 * (run + 1.5)
    x = 0 if t < 1.5 else (t - 1.5) / run * over if t < 1.5 + run else over if t < 3 + run else (1 - (t - 3 - run) / run) * over
    return round(max(0, min(over, x)) / 2) * 2

def render(sc, shift=0):
    from PIL import Image, ImageDraw
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im); kind = sc[0]; dim, mid = 95, 160
    def text(x, y, t, size, width=W, bold=False, fill=255, anchor="ls"):
        t, f = fit(d, t, size, width, bold); d.text((x, y), t, font=f, fill=fill, anchor=anchor)
    def bar(x, y, w, h, v, zero=None):
        d.rounded_rectangle((x, y, x + w, y + h), h // 2, outline=dim)
        if v > 0: d.rounded_rectangle((x, y, x + max(h, round(w * min(1, v))), y + h), h // 2, fill=255)
    if kind == "volume":
        _, v, mute = sc; text(6, 47, "Stumm" if mute else str(v), 32 if mute else 46, 118, True)
        bar(128, 26, 120, 12, 0 if mute else v / 100)
    elif kind == "home":
        _, head, sub, prof, v, mute = sc
        text(6, 30, head, 27, 168, True); text(6, 55, sub, 16, 118, fill=mid); text(250, 55, prof, 16, 118, fill=mid, anchor="rs")
        text(250, 30, "Stumm" if mute else str(v), 18 if mute else 27, 70, True, anchor="rs")
    elif kind == "track":
        _, title, artist, foot, v = sc
        d.text((5 - shift, 24), title, font=font(24, True), fill=255, anchor="ls")
        text(5, 44, artist, 16, 246, fill=200); text(5, 61, foot, 12, 190, fill=mid); text(250, 61, v, 14, 60, True, anchor="rs")
    elif kind == "source":
        _, name, i, n = sc; text(W // 2, 39, name, 32, 190, True, anchor="ms")
        d.polygon([(8, 28), (17, 19), (17, 37)], fill=mid); d.polygon([(247, 28), (238, 19), (238, 37)], fill=mid)
        for k in range(n): x = W // 2 - (n - 1) * 7 + k * 14; r = 3 if k == i else 2; d.ellipse((x - r, 55 - r, x + r, 55 + r), fill=255 if k == i else dim)
    elif kind == "menu":
        _, title, rows, sel, top, n = sc
        for k, (t, val, sub) in enumerate(rows):
            y = 1 + k * 21; on = k == sel; ink = 0 if on else 200
            if on: d.rounded_rectangle((0, y, 247, y + 19), 5, fill=255)
            vw = min(110, d.textlength(val, font(15)))
            if val == "\u2713": d.line([(228, y + 10), (232, y + 14), (240, y + 5)], fill=ink, width=3)
            elif val: text(241, y + 15, val, 15, 110, fill=ink if on else mid, anchor="rs")
            text(7, y + 15, t, 15, 226 - vw, on, ink)
        if n > 3: h = max(8, 62 * 3 // n); y = round((62 - h) * top / (n - 3)); d.rounded_rectangle((252, y, 255, y + h), 2, fill=dim)
    elif kind == "edit":
        _, t, val, v = sc; text(6, 22, t, 18, 140, fill=mid); text(250, 30, val, 27, 110, True, anchor="rs"); bar(6, 43, 243, 12, v)
    elif kind == "test":
        _, name, ch = sc; text(6, 28, name, 25, 180, True); text(6, 53, "Rauschen. Drehen = nächste", 14, 185, fill=mid)
        pos = {"FL": (204, 8), "FC": (225, 5), "FR": (246, 8), "RL": (204, 50), "RR": (246, 50), "LFE": (214, 22)}
        for k, (x, y) in pos.items(): d.rounded_rectangle((x - 6, y - 4, x + 6, y + 6), 3, fill=255 if k == ch else 0, outline=255 if k == ch else dim)
        d.ellipse((222, 30, 229, 37), fill=dim)
    elif kind == "hotspot":
        for y, l, t in ((18, "WLAN", sc[1]), (39, "Passwort", sc[2]), (60, "Adresse", sc[3])): text(5, y, l, 13, 68, fill=mid); text(76, y, t, 18, 174, True)
    elif kind == "note": text(6, 28, sc[1], 23, 244, True); text(6, 52, sc[2], 15, 244, fill=mid)
    return im

# --- Hardware ----------------------------------------------------------------
def open_oled():
    from luma.core.interface.serial import spi
    from luma.oled.device import ssd1322
    return ssd1322(spi(port=0, device=0, gpio_DC=25, gpio_RST=24, bus_speed_hz=8000000), width=W, height=H, mode="RGB",
                   rotate=2 if os.environ.get("PISURROUND_OLED_FLIP") == "1" else 0)

class Large:
    """3,12" OLED, 256x64 in Graustufen."""
    open_oled = staticmethod(open_oled); render = staticmethod(render)
    @staticmethod
    def frame(sc, t): return scroll(overflow(sc), t)
def panel():
    """PISURROUND_OLED=ssd1322 wählt das 3,12"-Display, sonst gilt das kleine."""
    if os.environ.get("PISURROUND_OLED", "").lower() == "ssd1322": return Large
    import oled223; return oled223

class Front:
    def __init__(self, ctl, opener=None):
        self.panel = panel(); self.menu, self.c, self.opener, self.dev = Menu(ctl), ctl, opener or self.panel.open_oled, None; self.lit = None
    def show(self, sc, bright, shift=0):
        if sc[0] == "off":
            if self.lit is not False: self.dev.clear(); self.dev.hide(); self.lit = False
            return
        self.dev.contrast(round(255 * (bright / 10) ** 1.6)); self.dev.display(self.panel.render(sc, shift).convert(self.dev.mode))
        if not self.lit: self.dev.show(); self.lit = True
    async def run(self):
        loop = asyncio.get_running_loop()
        try: self.dev = await loop.run_in_executor(None, self.opener)
        except Exception as e: print("Kein Display:", e)            # Knopf funktioniert auch ohne
        last = None; since = (None, 0)
        try:
            while True:
                await self.menu.tick(); sc = self.menu.scene()
                if sc != since[0]: since = (sc, time.monotonic())
                now = (sc, self.c.cfg["display"]["brightness"], self.panel.frame(sc, time.monotonic() - since[1]) if self.dev and sc[0] != "off" else 0)
                if self.dev and now != last:
                    try: await loop.run_in_executor(None, self.show, *now)
                    except Exception as e: print("Display-Fehler:", e); self.dev = None
                    last = now
                await asyncio.sleep(.03 if self.menu.view != "off" else .06)
        finally:
            if self.dev:
                try: self.dev.clear(); self.dev.hide()
                except Exception: pass
