"""Controls on the device: OLED and menu knob. Default is the 2.23" display (128x32, see oled223.py), alternatively 3.12" (256x64, SSD1322).

Ground rule: the display is off. It only turns on when somebody uses something, and turns off again afterwards.
Menu holds all the logic without hardware, render() paints an image, Front talks to the display."""
import asyncio, os, socket, time
from pathlib import Path
from i18n import CODES, Err, names, profile, t, use
from sources import STEPS, labels

W, H = 256, 64
UPMIX = ("stereo", "matrix", "all")
FMT = ("none", "checking", "pcm", "dolby_digital", "dts", "unsupported", "suspect")
SPK = ("FL", "FC", "FR", "RR", "RL", "LFE")
SETTLE = .8          # how long after the last turn the chosen source is applied
REQUESTS = Path(os.environ.get("PISURROUND_REQUESTS", "/run/pisurround-control"))

def signed(v): return "0 dB" if not v else f"{v:+g} dB".replace("-", "\u2212")

class Item:
    """Menu line. id = fixed name, value() = text on the right, open = submenu, turn = change value, do = run right away."""
    def __init__(self, id, value=None, open=None, turn=None, do=None, bar=None, text=None):
        self.id, self.text = id, text or t(id)
        self.value, self.open, self.turn, self.do, self.bar = value or (lambda: ""), open, turn, do, bar

class Menu:
    def __init__(self, ctl, clock=time.monotonic):
        self.c, self.clock = ctl, clock
        self.view = "off"; self.until = 0; self.stack = []; self.pick = None; self.pick_at = None; self.note = ("", ""); self.seen = None

    # --- State -----------------------------------------------------------
    def cfg(self): return self.c.cfg["display"]
    def wake(self, view, seconds=None): self.view = view; self.until = self.clock() + (seconds or self.cfg()["timeout"])
    def sleep(self): self.view = "off"; self.stack = []; self.pick_at = None
    def prof(self): return self.c.cfg["profiles"][self.c.cfg["profile"]]

    def net_changed(self, old, new):
        """The hotspot announces itself, otherwise nobody would know where to go. The result of joining a Wi-Fi is shown briefly too."""
        old = old or {}; new = new or {}; h = new.get("hotspot")
        if h and not old.get("hotspot"): self.stack = []; self.wake("hotspot", 600)
        elif not h and self.view == "hotspot": self.sleep()
        if new.get("busy") and not old.get("busy"): self.stack = []; self.note = (t("note.connecting"), new["busy"]); self.wake("note", 40)
        elif new.get("mode") == "station" and new.get("ip") and old.get("busy"): self.stack = []; self.note = ("pisurround.local", f"{new['ssid']}  ·  {new['ip']}"); self.wake("note", 120)
    def ask(self, title, text, seconds):
        """A question from the web interface that only somebody at the device can answer: press = yes, everything else = no."""
        self.stack = []; self.pick_at = None; self.note = (title, text); self.wake("confirm", seconds)
    def voice(self, state):
        """What the voice assistant is doing. Never covers something somebody is using."""
        if state in ("listening", "thinking", "speaking", "trouble"):
            if self.view in ("off", "home", "volume", "voice"): self.note = (t("voice." + state), "Home Assistant"); self.wake("voice", 60 if state != "trouble" else None)
        elif self.view == "voice": self.sleep()
    async def tick(self):
        """Call regularly: applies the source choice and turns the display off."""
        now = self.clock()
        if self.view != "confirm" and self.c.update.question: await self.c.update.answer(False)
        if self.pick_at and now >= self.pick_at: await self.take_source()
        if self.view != "off" and now >= self.until:
            if self.view == "test": await self.c.testtone("off")
            self.sleep()
    def changed(self):
        """After every change, wherever it came from. Briefly shows volume, source and profile."""
        c = self.c.cfg; now = (round(c["volume"]), c["mute"], c["source"], c["profile"], (t := self.c.now.current()) and {**t, "cover": None}); old, self.seen = self.seen, now
        if old is None or old == now or self.view in ("menu", "edit", "test", "source", "note", "hotspot", "confirm", "voice"): return
        if now[:2] != old[:2]: self.wake("volume", min(3, self.cfg()["timeout"]))
        elif self.cfg()["on_change"] and now[2:4] + (now[4] or old[4],) != old[2:]: self.wake("home", min(6, self.cfg()["timeout"]))

    # --- Menu knob -------------------------------------------------------
    async def turn(self, n):
        v = self.view
        if v == "confirm": self.sleep(); await self.c.update.answer(False)
        elif v in ("off", "home", "volume", "note", "source", "hotspot", "voice"):       # turning right away = pick a source
            k = [s["id"] for s in self.c.sources()]
            if v != "source" or self.pick not in k: self.pick = self.c.cfg["source"]
            self.pick = k[(k.index(self.pick) + n) % len(k) if self.pick in k else 0]; self.pick_at = self.clock() + SETTLE; self.wake("source")
        elif v == "menu":
            m = self.stack[-1]; m["i"] = max(0, min(len(m["items"]) - 1, m["i"] + n)); self.wake("menu")
        elif v == "edit": self.wake("edit"); await self.item().turn(n)
        elif v == "test":
            m = self.stack[-1]; m["i"] = (m["i"] + n) % len(SPK); self.wake("test", 8); await self.c.testtone(SPK[m["i"]])
    async def press(self):
        v = self.view
        if v == "confirm":
            if await self.c.update.answer(True) is not False and self.view == "confirm": self.note = (t("update.confirmed"), ""); self.wake("note", 4)
        elif v == "source": await self.take_source()
        elif v in ("off", "volume", "note", "hotspot", "voice"): self.wake("home")
        elif v == "home": self.enter(t("menu.title"), self.root())
        elif v == "edit": self.wake("menu")
        elif v == "test": await self.c.testtone("off"); self.stack.pop(); self.wake("menu")
        elif v == "menu":
            it = self.item(); self.wake("menu")
            if it.open: self.enter(it.text, it.open())
            elif it.turn: self.wake("edit")
            elif it.do: await it.do()
    async def long(self):
        """Long press = one level back, at the top = display off."""
        if self.view == "test": await self.c.testtone("off"); self.stack.pop(); self.wake("menu")
        elif self.view == "edit": self.wake("menu")
        elif self.view == "menu" and len(self.stack) > 1: self.stack.pop(); self.wake("menu")
        else: self.sleep()

    def item(self): m = self.stack[-1]; return m["items"][m["i"]]
    def enter(self, title, items, i=0): self.stack.append({"title": title, "items": items, "i": i}); self.wake("menu")
    async def take_source(self):
        self.pick_at = None
        if any(s["id"] == self.pick for s in self.c.sources()): await self.c.patch({"source": self.pick})       # a Bluetooth device may be gone by now
        if self.pick != "bluetooth" or not self.c.bt.invite(): self.wake("home", 3)
    def source(self, id): return labels(self.c.sources(), lambda k: t("source." + k)).get(id, "")

    # --- What's in the menu ----------------------------------------------
    def root(self):
        c = self.c; P = self.prof
        def level(chs, get=None):
            async def f(n): await c.patch({"sound": {"gains": {q: max(-24, min(12, P()["gains"][q] + n)) for q in chs}}})
            return dict(value=lambda: signed(P()["gains"][chs[0]]), turn=f, bar=lambda: (P()["gains"][chs[0]] + 24) / 36)
        def choices(options, current, apply):
            def build():
                def one(k, name):
                    async def go(): await apply(k); self.stack.pop(); self.wake("menu")
                    return Item(k, text=name, value=lambda: "\u2713" if current() == k else "", do=go)
                return [one(k, name) for k, name in options()]
            return build
        async def test(): self.stack.append({"title": t("oled.test"), "items": [], "i": 0}); self.wake("test", 8); await c.testtone(SPK[0])
        def sound(key, lo, hi, step=1, unit=signed):
            async def f(n): await c.patch({"sound": {key: max(lo, min(hi, P()[key] + n * step))}})
            return dict(value=lambda: unit(P()[key]), turn=f, bar=lambda: (P()[key] - lo) / (hi - lo))
        async def loud(): await c.patch({"sound": {"loudness": not P()["loudness"]}})
        async def lips(n): await c.patch({"lipsync": max(0, min(200, c.cfg["lipsync"] + 5 * n))})
        async def auto(): await c.patch({"auto_source": not c.cfg["auto_source"]})
        async def resume(): await c.patch({"auto_source": True}); self.stack.pop(); self.wake("menu")
        async def wait(n):
            now = c.cfg["auto_return"]; l = [x for x in STEPS if (x > now if n > 0 else x < now)]
            if l: await c.patch({"auto_return": l[min(n, len(l)) - 1] if n > 0 else l[max(n, -len(l))]})
        async def bright(n): await c.patch({"display": {"brightness": max(1, min(10, self.cfg()["brightness"] + n))}})
        async def timeout(n): await c.patch({"display": {"timeout": max(3, min(60, self.cfg()["timeout"] + n))}})
        async def onchange(): await c.patch({"display": {"on_change": not self.cfg()["on_change"]}})
        async def pair(): self.request("pair")
        async def off(): self.request("poweroff")
        async def spot(on):
            try: await c.net.request("hotspot", on=on); self.stack = []; k = "note.hotspot_on" if on else "note.hotspot_off"; self.note = (t(k), t(k + "_text")); self.wake("note", 12)
            except ValueError as e: self.stack = []; self.note = (t("note.not_now"), e.text() if isinstance(e, Err) else str(e)); self.wake("note", 12)
        async def show(): self.stack = []; self.wake("hotspot", 120)
        async def wipe():
            try: await c.net.request("reset"); self.stack = []; self.note = (t("note.reset"), t("note.reset_text")); self.wake("note", 60)
            except ValueError as e: self.stack = []; self.note = (t("note.not_now"), e.text() if isinstance(e, Err) else str(e)); self.wake("note", 12)
        def wifi():
            n = c.net.state or {}
            on = [Item("menu.show_access", do=show), Item("menu.hotspot_stop", do=lambda: spot(False))] if n.get("hotspot") else [Item("menu.hotspot_start", do=lambda: spot(True))]
            return [Item("menu.wifi", lambda: (c.net.state or {}).get("ssid") or t("menu.not_connected")), Item("menu.hotspot", lambda: (c.net.state or {}).get("hotspot_name", "")), *on]
        async def back(): self.stack.pop(); self.wake("menu")
        async def close(): self.sleep()
        async def listen(): await c.voice.switch(not c.voice.cfg["on"])         # whoever stands here doesn't have to confirm anything
        async def speak(k):
            """The whole menu is rebuilt in the new language, at the same place."""
            await c.patch({"language": k}); i = self.stack[0]["i"]; self.stack = [{"title": t("menu.title"), "items": self.root(), "i": i}] * 2
        return [
            Item("menu.profile", lambda: profile(c.cfg["profile"]), open=choices(lambda: [(k, profile(k)) for k in c.cfg["profiles"]], lambda: c.cfg["profile"], lambda k: c.patch({"profile": k}))),
            Item("menu.night", **sound("night", 0, 3, unit=lambda v: t(f"menu.night.{v}"))),
            Item("menu.dialog", **sound("dialog", 0, 9)),
            Item("menu.sound", open=lambda: [
                Item("sound.bass", **sound("bass", -10, 10)), Item("sound.treble", **sound("treble", -10, 10)),
                Item("menu.loudness", lambda: t("menu.on" if P()["loudness"] else "menu.off"), do=loud),
                Item("speaker.FC", **level(["FC"])), Item("speaker.LFE", **level(["LFE"])), Item("menu.rear", **level(["RL", "RR"])),
                Item("menu.lipsync", lambda: f"{c.cfg['lipsync']:g} ms", turn=lips, bar=lambda: c.cfg["lipsync"] / 200)]),
            Item("menu.upmix", lambda: t("upmix." + P()["upmix"]), open=choices(lambda: [(k, t("upmix." + k)) for k in UPMIX], lambda: P()["upmix"], lambda k: c.patch({"sound": {"upmix": k}}))),
            Item("menu.sources", lambda: t("oled.auto") if c.cfg["auto_source"] else "", open=lambda: [
                *([Item("sources.resume", do=resume)] if c.select.held else []),
                Item("sources.auto", lambda: t("menu.on" if c.cfg["auto_source"] else "menu.off"), do=auto),
                Item("sources.return", lambda: f"{c.cfg['auto_return']} min", turn=wait, bar=lambda: sum(x <= c.cfg["auto_return"] for x in STEPS) / len(STEPS))]),
            Item("menu.test", do=test),
            Item("menu.pair", do=pair),
            *([Item("voice.title", lambda: t("menu.on" if c.voice.cfg["on"] else "menu.off"), do=listen)] if c.voice.cfg["key"] else []),
            Item("menu.display", open=lambda: [
                Item("display.brightness", lambda: str(self.cfg()["brightness"]), turn=bright, bar=lambda: self.cfg()["brightness"] / 10),
                Item("display.timeout", lambda: f"{self.cfg()['timeout']} s", turn=timeout, bar=lambda: self.cfg()["timeout"] / 60),
                Item("menu.on_change", lambda: t("menu.on_change_yes" if self.cfg()["on_change"] else "menu.on_change_no"), do=onchange)]),
            Item("menu.language", lambda: names()[c.cfg["language"]], open=choices(lambda: names().items(), lambda: c.cfg["language"], speak)),
            *([Item("menu.network", open=wifi)] if c.net.state else []),
            *([Item("menu.update", self.update_state, open=self.updates)] if c.update.state and c.update.state["available"] else []),
            Item("menu.info", open=self.info),
            Item("menu.poweroff", open=lambda: [Item("menu.no", do=back), Item("menu.poweroff_yes", do=off)]),
            *([Item("menu.reset", open=lambda: [Item("menu.no", do=back), Item("menu.reset_yes", do=wipe)])] if c.net.state else []),
            Item("menu.close", do=close)]
    def update_state(self):
        s = self.c.update.state or {}; o = s.get("offer")
        return f"{s['percent']} %" if s.get("phase") == "installing" else t("update.phase.restarting") if s.get("phase") in ("ready", "restarting") else o["version"] if o else ""
    def updates(self):
        """Whoever stands here doesn't have to confirm anything."""
        u = self.c.update; s = u.state or {}; o = s.get("offer")
        def do(op, **a):
            async def f():
                try: await u.request(op, timeout=120, **a); self.stack.pop(); self.enter(t("menu.update"), self.updates())
                except ValueError as e: self.stack = []; self.note = (t("note.not_now"), e.text() if isinstance(e, Err) else str(e)); self.wake("note", 12)
            return f
        async def install(): u.later(u.install(o["version"])); self.stack = []; self.note = (t("update.installing"), t("update.installing_text")); self.wake("note", 12)
        async def back(): self.stack.pop(); self.wake("menu")
        return [Item("menu.version", lambda: u.public()["version"].split("+")[0]),
                Item("menu.update_on", lambda: t("menu.on" if s.get("enabled") else "menu.off"), do=do("set", enabled=not s.get("enabled"))),
                *([Item("menu.update_auto", lambda: t("menu.on" if s.get("auto") else "menu.off"), do=do("set", auto=not s.get("auto"))),
                   Item("menu.update_check", do=do("check"))] if s.get("enabled") else []),
                *([Item("menu.update_install", lambda: o["version"], open=lambda: [Item("menu.no", do=back), Item("menu.update_yes", do=install)])] if o else [])]
    def info(self):
        s = self.c.status
        def temp():
            try: return f"{int(Path('/sys/class/thermal/thermal_zone0/temp').read_text()) / 1000:.0f} °C"
            except (OSError, ValueError): return "?"
        def ip():
            q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try: q.connect(("192.0.2.1", 9)); return q.getsockname()[0]      # sends nothing, only asks for the route
            except OSError: return t("menu.no_network")
            finally: q.close()
        return [Item("menu.address", ip), Item("menu.tv_sound", lambda: self.format() or "?"),
                Item("menu.latency", lambda: f"{self.c.status.get('buffer_ms', 0):.0f} ms"), Item("menu.cpu", temp),
                Item("menu.card", lambda: t("menu.card_ok" if self.c.online and self.c.status.get("out_open") else "menu.card_missing"))]
    def format(self): f = self.c.status.get("tv_format"); return t("oled.format." + f) if f in FMT else ""
    def request(self, what):
        """The service has no root rights. systemd waits for exactly these two file names."""
        try: (REQUESTS / what).touch(); self.note = (t("note." + what), t(f"note.{what}_text"))
        except OSError: self.note = (t("note.not_now"), t("note.no_service"))
        self.stack = []; self.wake("note", 12)

    # --- What is on screen? Plain data, so we only paint when something changed
    def scene(self):
        c, s = self.c.cfg, self.c.select.status(); v = self.view
        if v == "off": return ("mic", int(self.clock() // 60) % 6) if self.c.voice.sending else ("off",)
        if v == "volume": return ("volume", round(c["volume"]), c["mute"])
        if v in ("note", "confirm", "voice"): return ("note", *self.note)
        if v == "hotspot":
            h = (self.c.net.state or {}).get("hotspot")
            return ("hotspot", h["ssid"], h["password"], h["address"]) if h else ("note", t("note.hotspot_none"), "")
        if v == "source": k = [s["id"] for s in self.c.sources()]; return ("source", self.source(self.pick), k.index(self.pick) if self.pick in k else -1, len(k))
        if v == "test": i = self.stack[-1]["i"]; return ("test", t("speaker." + SPK[i]), SPK[i])
        if v == "home":
            if not self.c.online or not s.get("out_open"): return ("note", t("note.no_sound"), t("note.no_card"))
            src = s.get("source", "tv"); act = s.get("active", True)
            head = self.source(src if act else c["source"]); prof = profile(c["profile"])
            song = self.c.now.current()
            if song: return ("track", song["title"], song["artist"] or song["album"], f"{head}  ·  {prof}", t("oled.mute") if c["mute"] else str(round(c["volume"])))
            sub = (self.format() if src == "tv" else t("oled.stereo")) if act else t("oled.ready")
            return ("home", head, sub, prof, round(c["volume"]), c["mute"])
        m = self.stack[-1]
        if v == "edit": it = self.item(); return ("edit", it.text, it.value(), round(it.bar() if it.bar else 0, 3))
        i, n = m["i"], len(m["items"]); top = max(0, min(i - 1, n - 3))
        return ("menu", m["title"], tuple((q.text, q.value(), bool(q.open)) for q in m["items"][top:top + 3]), i - top, top, n)

# --- Drawing ---------------------------------------------------------------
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
    """Shrink the font, cut the text if need be, so nothing runs out of the picture."""
    while size > 13 and d.textlength(text, font(size, bold)) > width: size -= 1
    f = font(size, bold)
    if d.textlength(text, f) > width:
        while text and d.textlength(text + "…", f) > width: text = text[:-1]
        text += "…"
    return text, f

def overflow(sc):
    """By how many pixels a title is too wide for the display."""
    return max(0, round(font(24, True).getlength(sc[1])) - 246) if sc[0] == "track" else 0
def scroll(over, t):
    """Long title: pause, scroll through, pause, scroll back. In steps of two, that saves CPU time."""
    if not over: return 0
    run = over / 45; t %= 2 * (run + 1.5)
    x = 0 if t < 1.5 else (t - 1.5) / run * over if t < 1.5 + run else over if t < 3 + run else (1 - (t - 3 - run) / run) * over
    return round(max(0, min(over, x)) / 2) * 2

def render(sc, shift=0):
    from PIL import Image, ImageDraw
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im); kind = sc[0]; dim, mid = 95, 160
    def text(x, y, s, size, width=W, bold=False, fill=255, anchor="ls"):
        s, f = fit(d, s, size, width, bold); d.text((x, y), s, font=f, fill=fill, anchor=anchor)
    def bar(x, y, w, h, v, zero=None):
        d.rounded_rectangle((x, y, x + w, y + h), h // 2, outline=dim)
        if v > 0: d.rounded_rectangle((x, y, x + max(h, round(w * min(1, v))), y + h), h // 2, fill=255)
    if kind == "volume":
        _, v, mute = sc; text(6, 47, t("oled.mute") if mute else str(v), 32 if mute else 46, 118, True)
        bar(128, 26, 120, 12, 0 if mute else v / 100)
    elif kind == "home":
        _, head, sub, prof, v, mute = sc
        text(6, 30, head, 27, 168, True); text(6, 55, sub, 16, 118, fill=mid); text(250, 55, prof, 16, 118, fill=mid, anchor="rs")
        text(250, 30, t("oled.mute") if mute else str(v), 18 if mute else 27, 70, True, anchor="rs")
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
        for k, (label, val, sub) in enumerate(rows):
            y = 1 + k * 21; on = k == sel; ink = 0 if on else 200
            if on: d.rounded_rectangle((0, y, 247, y + 19), 5, fill=255)
            vw = min(110, d.textlength(val, font(15)))
            if val == "\u2713": d.line([(228, y + 10), (232, y + 14), (240, y + 5)], fill=ink, width=3)
            elif val: text(241, y + 15, val, 15, 110, fill=ink if on else mid, anchor="rs")
            text(7, y + 15, label, 15, 226 - vw, on, ink)
        if n > 3: h = max(8, 62 * 3 // n); y = round((62 - h) * top / (n - 3)); d.rounded_rectangle((252, y, 255, y + h), 2, fill=dim)
    elif kind == "edit":
        _, label, val, v = sc; text(6, 22, label, 18, 140, fill=mid); text(250, 30, val, 27, 110, True, anchor="rs"); bar(6, 43, 243, 12, v)
    elif kind == "test":
        _, name, ch = sc; text(6, 28, name, 25, 180, True); text(6, 53, t("oled.test_hint"), 14, 185, fill=mid)
        pos = {"FL": (204, 8), "FC": (225, 5), "FR": (246, 8), "RL": (204, 50), "RR": (246, 50), "LFE": (214, 22)}
        for k, (x, y) in pos.items(): d.rounded_rectangle((x - 6, y - 4, x + 6, y + 6), 3, fill=255 if k == ch else 0, outline=255 if k == ch else dim)
        d.ellipse((222, 30, 229, 37), fill=dim)
    elif kind == "hotspot":
        for y, l, s in ((18, "wifi", sc[1]), (39, "password", sc[2]), (60, "address", sc[3])): text(5, y, t("oled." + l), 13, 68, fill=mid); text(76, y, s, 18, 174, True)
    elif kind == "note": text(6, 28, sc[1], 23, 244, True); text(6, 52, sc[2], 15, 244, fill=mid)
    return im

def badge(im, sc):
    """A small microphone on top of whatever is shown: sound is leaving the device. On an empty display it moves every minute, so that nothing burns in."""
    from PIL import ImageDraw
    w, h = im.size; x = w - 11 - (sc[1] * (w // 6 - 2) if sc[0] == "mic" else 0); y = h - 15; d = ImageDraw.Draw(im); on = 1 if im.mode == "1" else 255
    d.rectangle((x - 2, y - 2, x + 11, y + 15), fill=0); d.rounded_rectangle((x + 2, y, x + 6, y + 7), 2, fill=on); d.arc((x, y + 1, x + 8, y + 10), 0, 180, fill=on); d.line((x + 4, y + 10, x + 4, y + 13), fill=on); d.line((x + 2, y + 13, x + 6, y + 13), fill=on)
    return im

# --- Hardware ----------------------------------------------------------------
def open_oled():
    from luma.core.interface.serial import spi
    from luma.oled.device import ssd1322
    return ssd1322(spi(port=0, device=0, gpio_DC=25, gpio_RST=24, bus_speed_hz=8000000), width=W, height=H, mode="RGB",
                   rotate=2 if os.environ.get("PISURROUND_OLED_FLIP") == "1" else 0)

class Large:
    """3.12" OLED, 256x64 greyscale."""
    open_oled = staticmethod(open_oled); render = staticmethod(render)
    @staticmethod
    def frame(sc, t): return scroll(overflow(sc), t)
def panel():
    """PISURROUND_OLED=ssd1322 selects the 3.12" display, otherwise it's the small one."""
    if os.environ.get("PISURROUND_OLED", "").lower() == "ssd1322": return Large
    import oled223; return oled223

class Front:
    def __init__(self, ctl, opener=None):
        self.panel = panel(); self.menu, self.c, self.opener, self.dev = Menu(ctl), ctl, opener or self.panel.open_oled, None; self.lit = None
    def show(self, sc, bright, shift=0, mic=False):
        if sc[0] == "off":
            if self.lit is not False: self.dev.clear(); self.dev.hide(); self.lit = False
            return
        self.dev.contrast(round(255 * (bright / 10) ** 1.6)); im = self.panel.render(sc, shift); self.dev.display((badge(im, sc) if mic else im).convert(self.dev.mode))
        if not self.lit: self.dev.show(); self.lit = True
    async def run(self):
        loop = asyncio.get_running_loop()
        try: self.dev = await loop.run_in_executor(None, self.opener)
        except Exception as e: print("No display:", e)            # the knob works without one
        last = None; since = (None, 0)
        try:
            while True:
                await self.menu.tick(); sc = self.menu.scene()
                if sc != since[0]: since = (sc, time.monotonic())
                now = (sc, self.c.cfg["language"], self.c.cfg["display"]["brightness"], self.panel.frame(sc, time.monotonic() - since[1]) if self.dev and sc[0] != "off" else 0,
                       self.c.voice.sending and sc[0] != "off" and (sc[0] == "mic" or int(time.monotonic()) % 2 == 0))         # blinks over other screens, so that nothing stays hidden
                if self.dev and now != last:
                    try: await loop.run_in_executor(None, self.show, now[0], *now[2:])
                    except Exception as e: print("Display error:", e); self.dev = None
                    last = now
                await asyncio.sleep(.03 if self.menu.view != "off" else .06)
        finally:
            if self.dev:
                try: self.dev.clear(); self.dev.hide()
                except Exception: pass
