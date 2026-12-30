"""Walks through the whole web interface and draws it as one flow board: phone frames, joined by arrows that start at the element that is tapped.
Usage: python3 tests_ui/flow.py OUTDIR [--lang de|en] [--port 8150]
Writes flow.html (one file, zoom and drag), flow.png (the whole board) and shots/*.png. Also a smoke test: script errors end with code 1,
horizontal scrolling, small targets and raw text keys are warnings. After a redesign, adapt the table TAP: a tap that isn't found is only a warning."""
import argparse, asyncio, base64, html, io, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path
from PIL import Image
from playwright.async_api import async_playwright
R = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser(); ap.add_argument("out", type=Path); ap.add_argument("--lang", default="de", choices=["de", "en"]); ap.add_argument("--port", type=int, default=8150); A = ap.parse_args()
DE = A.lang == "de"; TX = json.loads((R/f"control/lang/{A.lang}.json").read_text()); W, H = 390, 844; TALL = 1900

# Where a finger taps. The first visible match counts. "t:key" finds a control by its text or label in the language file, anything else is CSS; "css >> last" takes the last match.
TAP = {
    "source": ["#src [data-k=tv]"],
    "gear": ["#open", "[href='#settings']", "t:ui.settings"],
    "next": ["t:wizard.next", "t:wizard.skip", "t:wizard.go", "#setup .view > .row:last-child .main", "#setup .main >> last"],
    "speaker": [".edit [data-k=RL]", ".edit .spk:nth-of-type(4)", ".edit .spk >> last"],
    "distance": ["button.dist .chip", ".edit .chip", "button.dist", "[data-dist]"],
    "test": ["t:speakers.test_for", "t:speakers.test", "#setup [data-k=FL]"],
    "eq_all": [".hm-all"], "eq_keep": [".hm-keep"],
    "eq_preset": [".hm-presets [data-k=lively]"],
    "learn": ["t:remote.learn_for", "t:remote.learn", "#setup [data-a=volume_up]"],
    "wifi": [".wl:not([disabled])", "#setup [data-ssid]", "text:Home"],
    "connect": ["dialog[open] .main", "#setup form .main", "t:wifi.connect"],
    "upd_on": ["t:update.enable", "#setup .sw", "#setup [role=switch]"],
    "upd_check": ["t:update.check"],
    "upd_install": ["t:update.install", "#setup .main"],
    "dialog_ok": ["dialog[open] .main", "dialog[open] button >> last"],
    "order_ok": ["t:measure.order_ok", "#setup .sw"],
    "measure": ["t:measure.start", "#setup .main"],
    "bt_forget": ["#setup .bt-dev .ib.bad"],
    "debug_reset": ["t:menu.reset"],
    "near": ["#src .near"],
    "sp_send": ["#setup form .main"],
    "sp_remove": ["#setup .sp-own .ib.bad"],
    "bt_pair": ["t:bluetooth.pair", "#setup .main"],
    "go": ["#go", "t:measure.go", ".main"],
    "apply": ["t:measure.apply", "#setup .main"],
}
L = lambda de, en: de if DE else en
SECTIONS = {"wizard": L("Erster Start", "First start"), "home": L("Startseite", "Home"), "sound": L("Einrichten: Klang", "Settings: sound"), "device": L("Einrichten: Gerät", "Settings: device"), "measure": L("Einmessen", "Measuring")}
STEPS = {"language": L("Sprache", "Language"), "name": L("Name", "Name"), "wifi": L("WLAN", "Wi-Fi"), "card": L("Soundkarte", "Sound card"), "speakers": L("Boxen zuordnen", "Speakers"), "room": L("Raum", "Room"), "measure": L("Einmessen", "Measuring"),
         "levels": L("Lautstärke", "Levels"), "tv": L("Fernseher", "TV"), "remote": L("Fernbedienung", "Remote"), "done": L("Fertig", "Done")}
# section -> rows of frames, from left to right
BOARD = {"wizard": [["w-" + k for k in STEPS]], "home": [["home", "settings"], ["home-held", "home-devices", "home-pairing", "home-near", "home-connecting"]],
         "sound": [["room", "room-selected", "room-far", "speakers", "speakers-playing"], ["sound", "sources", "equalizer", "equalizer-mixed", "equalizer-keep", "equalizer-preset"]],
         "measure": [["calibration", "m-warning", "m-page", "m-playing", "m-result", "m-applied"]],
         "device": [["network", "wifi-password", "wifi-switching", "wifi-wrong"], ["bluetooth", "bluetooth-forget", "bluetooth-open", "bluetooth-debug"], ["spotify", "spotify-confirm", "spotify-loading", "spotify-pick", "spotify-ready", "spotify-remove"], ["updates", "updates-on", "updates-offer", "updates-confirm", "updates-installing"], ["voice", "voice-pair", "voice-confirm", "voice-ready", "voice-listening", "voice-off", "voice-trouble", "home-voice"], ["remote", "remote-learning", "display", "homeassistant", "device"], ["debug", "debug-reset"]]}
NAMES = {"voice": L("Kein Mikrofon", "No microphone"), "voice-pair": L("Einrichten", "Set up"), "voice-confirm": L("Bestätigen", "Confirm"), "voice-ready": L("Bereit", "Ready"), "voice-listening": L("Hört zu", "Listening"), "voice-off": L("Mikrofon aus", "Microphone off"), "voice-trouble": L("Kein Aktivierungswort", "No wake word"), "home-voice": L("Ton verlässt das Gerät", "Sound leaves the device"), "spotify": "Spotify", "spotify-confirm": L("Bestätigen", "Confirm"), "spotify-loading": L("Lädt", "Loading"), "spotify-pick": L("In der App wählen", "Pick in the app"), "spotify-ready": L("Bereit", "Ready"), "spotify-remove": L("Entfernen", "Remove"), **{"w-" + k: v for k, v in STEPS.items()}, "home": L("Start", "Home"), "settings": L("Einstellungen", "Settings"), "home-held": L("Quelle selbst gewählt", "Source picked by hand"), "home-devices": L("Mehrere Bluetooth-Geräte", "Several Bluetooth devices"), "home-near": L("In der Nähe", "In range"), "home-connecting": L("Verbindet", "Connecting"), "home-pairing": L("Bluetooth gewählt, kein Gerät", "Bluetooth picked, no device"), "room": L("Raum", "Room"), "room-selected": L("Box gewählt", "Speaker selected"), "room-far": L("Zu weit weg", "Too far"),
         "speakers": L("Boxen", "Speakers"), "speakers-playing": L("Testton läuft", "Test tone"), "sound": L("Klang", "Sound"), "sources": L("Quellen", "Sources"), "equalizer": "Equalizer", "equalizer-mixed": L("Verschiedene Kurven", "Different curves"), "equalizer-keep": L("Gemeinsam ziehen", "Moved together"), "equalizer-preset": L("Preset geladen", "Preset loaded"),
         "calibration": L("Beginn", "Start"), "m-warning": L("Hinweis", "Warning"), "m-page": L("Messseite", "Measuring page"), "m-playing": L("Messung läuft", "Playing"), "m-result": L("Ergebnis", "Result"), "m-applied": L("Übernommen", "Applied"),
         "network": L("WLAN", "Wi-Fi"), "wifi-password": L("Passwort", "Password"), "wifi-switching": L("Verbindet", "Switching"), "wifi-wrong": L("Falsches Passwort", "Wrong password"), "bluetooth": "Bluetooth", "bluetooth-forget": L("Vergessen", "Forget"), "bluetooth-open": L("Koppeln offen", "Pairing open"), "bluetooth-debug": L("Debugmodus", "Debug mode"), "updates": L("Updates aus", "Updates off"), "updates-on": L("Updates an", "Updates on"),
         "updates-offer": L("Neue Version", "New version"), "updates-confirm": L("Bestätigen", "Confirm"), "updates-installing": L("Wird installiert", "Installing"), "remote": L("Fernbedienung", "Remote"), "remote-learning": L("Taste lernen", "Learning"),
         "display": "Display", "homeassistant": "Home Assistant", "device": L("Gerät", "Device"), "debug": L("Debugmodus", "Debug mode"), "debug-reset": L("Zurücksetzen", "Reset")}
PAGES = ["room", "speakers", "sound", "sources", "equalizer", "calibration", "network", "bluetooth", "spotify", "voice", "updates", "remote", "display", "homeassistant", "device"]
def cover():
    """A made-up album cover: a moon over the sea."""
    i = Image.new("RGB", (96, 96), "#1c3d5a"); i.paste("#f2d9a0", (56, 16, 76, 36)); i.paste("#d9734e", (0, 60, 96, 96)); b = io.BytesIO(); i.save(b, "PNG"); return b.getvalue()
COVER = cover()
SHOT, EDGE, WARN, ERR = {}, [], [], []            # SHOT: name -> picture, height, taps {to: [x, y, on the screen without scrolling]}, links {hash: point}

JS_FIND = r"""([c,tx])=>{const d=document.querySelector('dialog[open]'),root=d||document,vis=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&(!e.checkVisibility||e.checkVisibility({visibilityProperty:true}))};
for(const q of c){let l=[];const last=q.endsWith(' >> last'),s=q.replace(' >> last','');
if(/^(t|text):/.test(s)){const t=s[0]==='t'&&s[1]===':'?tx[s.slice(2)]:s.slice(5);if(!t)continue;const re=new RegExp('^\\s*'+t.split(/\{\w+\}/).map(x=>x.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('.+')+(s[1]===':'?'\\s*$':''));
l=[...root.querySelectorAll('button,a,summary,label,[role=button],[role=switch]')].filter(e=>re.test(e.getAttribute('aria-label')||'')||re.test(e.title||'')||re.test(e.textContent))}
else l=[...document.querySelectorAll(s)].filter(e=>!d||d.contains(e));
l=l.filter(vis);if(l.length)return last?l[l.length-1]:l[0]}return null}"""
JS_POINT = "e=>{const r=(e.matches('label')&&e.querySelector(':scope>i')||e).getBoundingClientRect(),w=e.getBoundingClientRect(),q=r.width>8?r:w,wide=q.width>90&&e.tagName!=='LABEL';return[(wide?q.right-Math.min(24,q.width*.15):q.width>50&&q.width===q.height?q.right-6:q.left+q.width/2)+scrollX,q.top+q.height/2+scrollY,e.contains(document.elementFromPoint(q.left+q.width/2,q.top+q.height/2))]}"
JS_CHECK = r"""areas=>{const s=[...document.querySelectorAll('button,a,summary')].filter(e=>e.offsetParent&&(e.offsetHeight<44||e.offsetWidth<44)).map(e=>(e.getAttribute('aria-label')||e.textContent).trim().slice(0,40)+' '+e.offsetWidth+'x'+e.offsetHeight);
const k=document.body.innerText.match(new RegExp('(^|\\s)(?:'+areas.join('|')+')\\.[a-z_]+[a-z_.]*(?=\\s|$)'));return{wide:document.documentElement.scrollWidth-innerWidth,small:s,key:k&&k[0].trim()}}"""
JS_LINKS = r"""()=>{const l=[...document.querySelectorAll('#setup a[href^="#"]')].filter(e=>e.offsetParent&&e.hash.length>1).map(e=>[e.hash.slice(1),e.getBoundingClientRect()]);
/* tiles side by side: a height of its own for each, so that the arrows don't run on top of each other */
return Object.fromEntries(l.map(([k,r])=>{const row=l.filter(([,q])=>Math.abs(q.top-r.top)<4),i=row.filter(([,q])=>q.left<r.left).length,last=i===row.length-1;return[k,[r.right-Math.min(26,r.width/2)+scrollX,r.top+r.height*(last?.5:.1+.14*i)+scrollY]]}))}"""
# in a picture that is taller than the screen, the bar at the bottom belongs at the bottom
JS_BARS = "d=>{for(const e of document.querySelectorAll('body *')){if(getComputedStyle(e).position==='fixed'&&(e.dataset.flowBar||e.getBoundingClientRect().bottom>innerHeight-90&&e.offsetHeight<200)){e.dataset.flowBar=1;e.style.translate=d?`0 ${d}px`:''}}}"
def warn(t):
    if t not in WARN: WARN.append(t)

class Phone:
    """One simulated phone and the service it talks to."""
    def __init__(s, browser, port, playing=False): s.b, s.u, s.n, s.playing = browser, f"http://localhost:{port}", 0, playing; s.devices = []; s.held = "tv"; s.over = {}
    async def start(s, init=None):
        cx = await s.b.new_context(locale="de-DE" if DE else "en-GB", viewport={"width": W, "height": H}, device_scale_factor=2, has_touch=True, is_mobile=True, color_scheme="light", ignore_https_errors=True, reduced_motion="reduce")
        s.p = p = await cx.new_page(); p.set_default_timeout(5000)
        if init: await p.add_init_script(init)
        p.on("pageerror", lambda e: ERR.append(str(e))); p.on("console", lambda c: ERR.append(c.text) if c.type == "error" and "400" not in c.text else None)
        if s.playing: await p.route("**/api/cover/*", lambda r: r.fulfill(body=COVER, content_type="image/png"))
        if s.playing: await p.route_web_socket("**/ws", s.music)
        return s
    def music(s, ws):
        """The home page with something playing: only what the page gets to see is changed."""
        def on(m):
            d = json.loads(m)
            if "status" in d:
                if "config" in d: d.update(s.over)
                elif "mic" in s.over: d["mic"] = s.over["mic"]
                t = d["status"]; v = t.get("volume_db", -20)
                t.update(online=True, active=True, out_open=True, source="spotify", peaks={"FL": v-7, "FC": v-15, "FR": v-9, "RL": v-22, "RR": v-20, "LFE": v-11}); d["track"] = {"title": "Northern Light", "artist": "Example Band", "album": "", "cover": "0" * 32}
                if t.get("held"): t.update(source=s.held, active=False, return_in=240); d["track"] = None
                elif "config" in d: d["config"]["source"] = "spotify"
                if "config" in d:
                    if t.get("held"): s.held = t["source"] = d["config"]["source"]
                    d["sources"] = [{**x, "active": x["id"] == "spotify"} for x in d["sources"] if not s.devices or x["kind"] != "bluetooth"] + s.devices
            ws.send(json.dumps(d))
        srv = ws.connect_to_server(); srv.on_message(on); ws.on_message(lambda m: srv.send(m))
    def state(s): return json.load(urllib.request.urlopen(s.u + "/api/state", timeout=5))
    def post(s, u, d):
        try: urllib.request.urlopen(urllib.request.Request(s.u + u, json.dumps(d).encode(), {"Content-Type": "application/json"}), timeout=10).read()
        except OSError as e: warn(f"{u} {json.dumps(d)[:80]}: {e}")
    async def until(s, f, sec=5, every=.1):
        end = time.monotonic() + sec
        while time.monotonic() < end:
            try:
                if f(s.state()): return True
            except (OSError, KeyError, TypeError): pass
            await asyncio.sleep(every)
        return False
    async def open(s, page):
        s.n += 1; await s.p.goto(f"{s.u}/?{s.n}#{page}")
        try: await s.p.wait_for_selector("#setup h2" if page else "#name", state="visible")
        except Exception: warn(f"#{page}: the page didn't appear")
        await asyncio.sleep(.35)
    async def find(s, key, at=""):
        e = (await s.p.evaluate_handle(JS_FIND, [TAP[key], TX])).as_element()
        if not e: warn(f"{at}: no element for TAP[{key!r}]")
        return e
    async def tap(s, key, at=""):
        """Real tap. False if there is nothing to tap; the caller then sets the state through the API."""
        e = await s.find(key, at)
        if not e: return False
        try: await e.tap(timeout=2500)
        except Exception:
            try: await e.dispatch_event("click")
            except Exception as x: warn(f"{at}: tap {key!r} failed: {str(x).splitlines()[0]}"); return False
        await asyncio.sleep(.25); return True
    async def shot(s, name, taps=None, after=None, quick=False):
        """taps: {next frame: key in TAP}. after: frame that leads here by itself, without a tap."""
        p = s.p; await p.evaluate("scrollTo(0,0)"); T = {}
        if not quick: await asyncio.sleep(.15)
        for to, key in (taps or {}).items():
            e = await s.find(key, name); T[to] = await e.evaluate(JS_POINT) if e else None; EDGE.append((name, to, False))
        if after: EDGE.append((after, name, True))
        links = {} if quick else await p.evaluate(JS_LINKS); ys = [q[1] for q in T.values() if q and not q[2]] + ([q[1] for q in links.values()] if name == "settings" else [])
        full = await p.evaluate("document.documentElement.scrollHeight"); h = int(min(TALL, max(H, min(full, max(ys, default=0) + 130))))
        if h > H: await p.evaluate(JS_BARS, h - H)
        raw = await p.screenshot(full_page=h > H, clip={"x": 0, "y": 0, "width": W, "height": h}); (A.out/"shots"/f"{name}.png").write_bytes(raw)
        if h > H: await p.evaluate(JS_BARS, 0)
        SHOT[name] = {"png": raw, "h": h, "taps": T, "links": links}; c = await p.evaluate(JS_CHECK, sorted({k.split(".")[0] for k in TX}))
        if c["wide"] > 0: warn(f"{name}: scrolls sideways by {c['wide']} px")
        if c["key"]: warn(f"{name}: text without translation: {c['key']}")
        for x in c["small"]: warn(f"target below 44 px: {x} (first seen in {name})") if not any(w.startswith(f"target below 44 px: {x} (") for w in WARN) else None

async def main_flow(s):
    keys = list(STEPS)
    for i, k in enumerate(keys):
        s.post("/api/set", {"setup": {"done": False, "step": k}}); await s.open("wizard"); await s.shot("w-" + k, {"w-" + keys[i+1] if i + 1 < len(keys) else "home": "next"})
    s.post("/api/set", {"setup": {"done": True, "step": "done"}, "volume": 34, "sound": {"eq": {"FL": [{"f": 60, "g": 4, "q": 1, "t": 0}, {"f": 400, "g": -5, "q": 1, "t": 0}, {"f": 4000, "g": 3, "q": 1, "t": 0}]}}})
    await s.open(""); await s.shot("home", {"settings": "gear", "home-held": "source"}); await s.tap("source", "home")
    if not await s.until(lambda m: m["status"]["held"], 1): warn("home: the tap didn't hold the source"); s.post("/api/set", {"source": "tv"})
    await asyncio.sleep(.3); await s.shot("home-held"); s.post("/api/set", {"auto_source": True})
    s.devices = [{"id": f"bt_aabbccdd00{i}", "kind": "bluetooth", "name": n, "active": False} for i, n in ((11, "Phone"), (22, "Phone"), (33, "A tablet with a rather long name"))]; await s.open(""); await s.shot("home-devices"); s.devices = []
    await s.open("settings"); await s.shot("settings")
    # --- sound
    await s.open("room"); await s.shot("room", {"room-selected": "speaker"}); await s.tap("speaker", "room"); await s.shot("room-selected", {"room-far": "distance"})
    if await s.tap("distance", "room-selected"):
        i = s.p.locator("dialog[open] input").first
        try: await i.fill("5,5" if DE else "5.5"); await i.press("Enter"); await asyncio.sleep(.3)
        except Exception: warn("room-far: no field for the distance")
    await s.shot("room-far")
    await s.open("speakers"); await s.shot("speakers", {"speakers-playing": "test"}); await s.tap("test", "speakers")
    if not await s.until(lambda m: m["test"], .6): warn("speakers: the tap started no test tone"); s.post("/api/test", {"channel": "FL"})
    await asyncio.sleep(.5); await s.shot("speakers-playing"); s.post("/api/test", {"channel": "off"})
    for k in ("sound", "sources"): await s.open(k); await s.shot(k)
    await s.open("equalizer"); await s.shot("equalizer", {"equalizer-mixed": "eq_all"}); await s.tap("eq_all", "equalizer"); await s.shot("equalizer-mixed", {"equalizer-keep": "eq_keep"}); await s.tap("eq_keep", "equalizer-mixed"); await s.shot("equalizer-keep", {"equalizer-preset": "eq_preset"})
    await s.tap("eq_preset", "equalizer-keep"); await s.tap("dialog_ok", "equalizer-keep")
    if not await s.until(lambda m: m["config"]["profiles"][m["config"]["profile"]]["eq"]["LFE"], 2): warn("equalizer-preset: the tap loaded nothing")
    s.post("/api/set", {"save_eq": "Evening 2"}); await asyncio.sleep(.3); await s.shot("equalizer-preset")
    # --- device
    await s.open("network"); await asyncio.sleep(.5); await s.shot("network", {"wifi-password": "wifi"}); await s.tap("wifi", "network"); pw = s.p.locator("input[type=password]:visible").first
    try: await pw.fill("wrong-password")
    except Exception: warn("wifi-password: no password field")
    await s.shot("wifi-password", {"wifi-switching": "connect"})
    try: await pw.press("Enter")
    except Exception: s.post("/api/net", {"op": "wifi", "ssid": "Home", "password": "wrong-password"})
    await asyncio.sleep(.12); await s.shot("wifi-switching", quick=True)
    if not await s.until(lambda m: m["net"]["error"], 15): warn("wifi-wrong: no error from the network helper")
    await asyncio.sleep(.3); await s.shot("wifi-wrong", after="wifi-switching")
    # three phones, two of them playing: only one is heard
    if not await s.until(lambda m: m["bluetooth"] and len(m["bluetooth"]["devices"]) == 3, 6): warn("bluetooth: no simulated devices")
    await s.until(lambda m: sum(x["kind"] == "bluetooth" for x in m["sources"]) > 1, 6); s.post("/api/set", {"source": next(x["id"] for x in s.state()["sources"] if x["kind"] == "bluetooth" and x["active"])})
    if not await s.until(lambda m: any(d["state"] == "playing" for d in m["bluetooth"]["devices"]), 6): warn("bluetooth: nothing is heard")
    await s.open("bluetooth"); await s.shot("bluetooth", {"bluetooth-forget": "bt_forget"}); await s.tap("bt_forget", "bluetooth"); await s.shot("bluetooth-forget"); s.post("/api/set", {"auto_source": True})
    # Spotify: the question on the display is made up, because there is no display here
    if not await s.until(lambda m: m["spotify"], 5): warn("spotify: no simulated loader")
    await s.open("spotify"); await s.shot("spotify", {"spotify-confirm": "sp_send"}); s.over = {"spotify": {**s.state()["spotify"], "confirm": "427"}}; await s.open("spotify"); await s.shot("spotify-confirm"); s.over = {}
    await s.open("spotify"); await s.p.locator("input[type=password]:visible").first.fill("example-key-1234"); await s.tap("sp_send", "spotify")
    if not await s.until(lambda m: m["spotify"]["phase"] == "loading" and m["spotify"]["percent"] >= 20, 3, .03): warn("spotify-loading: the tap loaded nothing")
    await s.shot("spotify-loading", quick=True, after="spotify-confirm")
    if not await s.until(lambda m: m["spotify"]["up"], 12): warn("spotify-pick: the player didn't start")
    await asyncio.sleep(.2); await s.shot("spotify-pick", after="spotify-loading")
    if not await s.until(lambda m: m["spotify"]["linked"], 6): warn("spotify-ready: nobody logged in")
    await asyncio.sleep(.2); await s.shot("spotify-ready", {"spotify-remove": "sp_remove"}, after="spotify-pick"); await s.tap("sp_remove", "spotify-ready"); await s.shot("spotify-remove"); await s.p.keyboard.press("Escape")
    # Voice: microphone and Home Assistant are made up
    await s.open("voice"); await s.shot("voice"); mics = [{"id": "Microphone", "name": "USB Microphone"}, {"id": "Webcam", "name": "HD Webcam"}]; V = {"mics": mics, "mic": "Microphone", "on": True, "paired": True, "connected": True, "peer": "192.168.1.20", "state": "idle", "confirm": None}
    for k, v, m, after in (("pair", {"paired": False, "on": False, "connected": False, "state": "off"}, None, "voice"), ("confirm", {"paired": False, "on": False, "connected": False, "confirm": "427"}, None, "voice-pair"), ("ready", {}, {"level": 3, "sending": False}, "voice-confirm"), ("listening", {"state": "listening"}, {"level": 7, "sending": True}, "voice-ready"), ("off", {"on": False, "state": "off"}, None, None), ("trouble", {"state": "trouble"}, None, None)):
        s.over = {"voice": {**V, **v}, "mic": m or {"level": 0, "sending": False}}; await s.open("voice"); await s.shot("voice-" + k, after=after)
    s.over = {"voice": V, "mic": {"level": 7, "sending": True}}; await s.open(""); await s.shot("home-voice"); s.over = {}
    s.post("/api/update", {"op": "enable", "on": False}); await s.open("updates"); await s.shot("updates", {"updates-on": "upd_on"}); await s.tap("upd_on", "updates")
    if not await s.until(lambda m: m["update"]["enabled"], 1): warn("updates: the tap didn't switch updates on"); s.post("/api/update", {"op": "enable", "on": True})
    await asyncio.sleep(.2); await s.shot("updates-on", {"updates-offer": "upd_check"}); await s.tap("upd_check", "updates-on")
    if not await s.until(lambda m: m["update"]["offer"], 2): s.post("/api/update", {"op": "check"}); await s.until(lambda m: m["update"]["offer"], 3)
    await asyncio.sleep(.3); await s.shot("updates-offer", {"updates-confirm": "upd_install"}); await s.tap("upd_install", "updates-offer"); await s.shot("updates-confirm", {"updates-installing": "dialog_ok"}); await s.tap("dialog_ok", "updates-confirm")
    busy = lambda m: m["update"]["phase"] == "installing" and m["update"]["percent"] >= 20
    if not await s.until(busy, 1.5, .03): warn("updates-installing: the tap started no update"); s.post("/api/update", {"op": "install", "version": "9.9.0"}); await s.until(busy, 2, .03)
    await s.shot("updates-installing", quick=True)
    await s.open("remote"); await s.shot("remote", {"remote-learning": "learn"}); await s.tap("learn", "remote")
    if not await s.until(lambda m: m["learn"], .6): warn("remote: the tap started no learning"); s.post("/api/learn", {"action": "volume_up"}); await asyncio.sleep(.3)
    await s.shot("remote-learning"); s.post("/api/learn", {"action": None})
    for k in ("display", "homeassistant"): await s.open(k); await s.shot(k)
    s.post("/api/set", {"max_db": 12}); await asyncio.sleep(.3); await s.open("device"); await s.shot("device"); s.post("/api/set", {"max_db": -10})
    for d in s.state()["bluetooth"]["devices"]:
        if d["state"] != "off": s.post("/api/bluetooth", {"op": "disconnect", "id": d["id"]})
    if not await s.until(lambda m: any(x["id"] == "bluetooth" for x in m["sources"]), 5): warn("home-pairing: the devices are still there")
    s.post("/api/set", {"source": "bluetooth"}); await s.open(""); await s.shot("home-pairing")
    if not await s.until(lambda m: any(d["state"] == "near" for d in m["bluetooth"]["devices"]), 20): warn("home-near: nobody is in range")
    s.post("/api/set", {"auto_source": True}); await asyncio.sleep(.4); await s.shot("home-near", {"home-connecting": "near"}); await s.tap("near", "home-near"); await s.shot("home-connecting", quick=True)

async def measure_flow(s):
    """On a service of its own, because the measuring sound takes most of a minute. The demo invents the recording."""
    p = s.p; s.post("/api/set", {"setup": {"done": True, "step": "done"}}); await s.until(lambda m: m["bluetooth"], 6); await s.open("bluetooth"); await s.shot("bluetooth-debug", {"bluetooth-open": "bt_pair"}); await s.tap("bt_pair", "bluetooth-debug")
    if not await s.until(lambda m: m["bluetooth"]["open"], 4): warn("bluetooth-open: pairing didn't open")
    await asyncio.sleep(.2); await s.shot("bluetooth-open"); await s.open("debug"); await s.shot("debug", {"debug-reset": "debug_reset"}); await s.tap("debug_reset", "debug"); await s.shot("debug-reset"); await p.keyboard.press("Escape"); await s.open("calibration"); e = await s.find("measure", "calibration")
    if e and not await e.is_enabled(): await s.tap("order_ok", "calibration")
    await s.shot("calibration", {"m-warning": "measure"}); await s.tap("measure", "calibration"); await s.shot("m-warning", {"m-page": "dialog_ok"})
    if p.url.startswith("http:"): await s.tap("dialog_ok", "m-warning")
    try: await p.wait_for_url(re.compile(r"^https://|/measure"), timeout=15000); await p.wait_for_selector("#go", state="visible")
    except Exception: warn("m-page: the measuring page didn't open"); await p.goto(s.u + "/measure")
    await p.add_style_tag(content="#sim{display:none!important}"); await asyncio.sleep(.4); await s.shot("m-page", {"m-playing": "go"})
    if not await p.evaluate("()=>{const b=document.getElementById('sim');if(b)b.click();return!!b}"): warn("m-page: no #sim button for the demo")
    if not await s.until(lambda m: m["measure"]["channel"] == "FR", 25): warn("m-playing: the measuring sound didn't start")
    await s.shot("m-playing", quick=True); await s.until(lambda m: m["measure"]["proposal"], 80, .4) or warn("m-result: no result")
    await s.open("calibration"); await s.shot("m-result", {"m-applied": "apply"}, after="m-playing"); await s.tap("apply", "m-result")
    if not await s.until(lambda m: m["config"]["calibration"], 2): warn("m-result: the tap didn't apply the result"); s.post("/api/measure/apply", {})
    await asyncio.sleep(.4); await s.shot("m-applied")

# --- the board
def compose():
    GX, PAD, LANE, GUT = 110, 50, 16, 300; pos, box, lane = {}, {}, {}
    for a in [k for r in BOARD.values() for x in r for k in x]:
        if a not in SHOT: warn(f"{a}: no picture")
    for d in PAGES:                                     # from the settings; if the link has moved, from the page that has it now
        src = next((n for n in ["settings", *PAGES] if n != d and d in SHOT.get(n, {}).get("links", {})), None)
        if not src: warn(f"no link to #{d} found")
        src = src or "settings"
        if (src, d, False) not in EDGE: EDGE.append((src, d, False))
        if src in SHOT: SHOT[src]["taps"].setdefault(d, SHOT[src]["links"].get(d))
    if "wizard" in SHOT.get("settings", {}).get("links", {}): SHOT["settings"]["taps"]["w-language"] = SHOT["settings"]["links"]["wizard"]; EDGE.append(("settings", "w-language", False))
    E = [e for e in EDGE if e[0] in SHOT and e[1] in SHOT]; row = {k: (s, i, j) for s, rs in BOARD.items() for i, r in enumerate(rs) for j, k in enumerate(r)}
    near = lambda a, b: row[a][:2] == row[b][:2] and row[b][2] == row[a][2] + 1
    far = [e for e in E if not near(e[0], e[1])]; room = lambda s, i: 78 + LANE * max(1, sum(row[b][:2] == (s, i) for _, b, _ in far))
    def place(s, x, y):
        y += 70; top = y; w = 0
        for i, r in enumerate(BOARD[s]):
            y += room(s, i); r = [k for k in r if k in SHOT]
            for k in r: pos[k] = (x + PAD + row[k][2] * (W + GX), y, W, SHOT[k]["h"])
            w = max([w] + [row[k][2] * (W + GX) + W for k in r]); y += max([SHOT[k]["h"] for k in r], default=0) + (PAD if i == len(BOARD[s]) - 1 else 26)
        box[s] = (x, top, w + 2 * PAD, y - top); return x + w + 2 * PAD, y
    M = 70; _, y0 = place("wizard", M, 0); right = sum(row[b][0] == "device" and row[a][0] != "device" for a, b, _ in far); bus = y0 + 44; y1 = bus + LANE * (right + 2) + 20
    xh, yh = place("home", M, y1); xm = xh + GUT; x2, y2 = place("sound", xm, y1); x3, y2 = place("measure", xm, y2 + 30); mid = max(x2, x3); g2 = mid + 40; x4, y4 = place("device", g2 + LANE * right + 50, y1)
    dy = max(0, (max(y2, y4) - yh) / 2 - 300)                                       # home in front of the middle of what it leads to
    for k in [k for r in BOARD["home"] for k in r]:
        if k in pos: x, y, w, h = pos[k]; pos[k] = (x, y + dy, w, h)
    x, y, w, h = box["home"]; box["home"] = (x, y + dy, w, h); BW, BH = int(max(x4, box["wizard"][0] + box["wizard"][2]) + M), int(max(y2, y4, yh + dy) + M)
    def start(a, b):
        x, y, w, h = pos[a]; q = SHOT[a]["taps"].get(b); return (x + min(w, max(0, q[0])), y + min(h, max(0, q[1])), True) if q else (x + w, y + min(h, H) * .5, False)
    drop = lambda b: pos[b][0] + W * .78
    for s, rs in BOARD.items():                                                     # farthest target: uppermost lane, so that no arrow crosses the way down of another
        for i, _ in enumerate(rs):
            for n, e in enumerate(sorted([e for e in far if row[e[1]][:2] == (s, i)], key=lambda e: -pos[e[1]][0])): lane[e] = pos[e[1]][1] - room(s, i) + 26 + n * LANE
    def up(e): return row[e[1]][0] in ("device", "wizard") or lane[e] < start(*e[:2])[1]
    out = [e for e in far if e[0] == "settings"]; order = sorted([e for e in out if up(e)], key=lambda e: start(*e[:2])[1]) + sorted([e for e in out if not up(e)], key=lambda e: -start(*e[:2])[1]); gut = {e: xh + 34 + i * LANE for i, e in enumerate(order)}
    dev = sorted([e for e in far if row[e[1]][0] == "device" and row[e[0]][0] != "device"], key=lambda e: -row[e[1]][1]); busy = {e: (bus + LANE * (len(dev) + 1 - i), g2 + LANE * i) for i, e in enumerate(dev)}
    def line(pts, r=26):
        pts = [p for i, p in enumerate(pts) if not i or p != pts[i-1]]; d = f"M{pts[0][0]:.0f} {pts[0][1]:.0f}"
        for a, p, b in zip(pts, pts[1:], pts[2:]):
            f = lambda q: (lambda l: (p[0] + (q[0] - p[0]) / l * min(r, l / 2), p[1] + (q[1] - p[1]) / l * min(r, l / 2)))(max(1, abs(q[0] - p[0]) + abs(q[1] - p[1])))
            u, v = f(a), f(b); d += f"L{u[0]:.0f} {u[1]:.0f}Q{p[0]:.0f} {p[1]:.0f} {v[0]:.0f} {v[1]:.0f}"
        return d + f"L{pts[-1][0]:.0f} {pts[-1][1]:.0f}"
    svg = []
    for e in E:
        a, b, auto = e; sx, sy, hit = start(a, b); x, y, w, h = pos[b]
        if near(a, b): ex, ey, ang = x - 5, y + min(h, H) * .5, 0; edge = pos[a][0] + W; c = max(70, (ex - edge) * .7); d = f"M{sx:.0f} {sy:.0f}C{max(edge, sx + 40) + c * .5:.0f} {sy:.0f} {ex - 18 - c:.0f} {ey:.0f} {ex - 16:.0f} {ey:.0f}"
        elif row[a][0] == "wizard": ex, ey, ang = drop(b), y - 5, 90; d = line([(sx, sy), (sx, bus), (ex, bus), (ex, ey - 16)])
        elif row[b][0] == "wizard": ex, ey, ang = x + W * .5, y + h + 5, -90; vx = gut.get(e, pos[a][0] + W + 30); d = line([(sx, sy), (vx, sy), (vx, bus + LANE), (ex, bus + LANE), (ex, ey + 16)])
        else:
            ex, ey, ang = drop(b), y - 5, 90; vx = gut.get(e, pos[a][0] + W + 30); up_, gx = busy.get(e, (None, None)); via = [(vx, up_), (gx, up_), (gx, lane[e])] if up_ else [(vx, lane[e])]; d = line([(sx, sy), (vx, sy), *via, (ex, lane[e]), (ex, ey - 16)])
        svg.append(f'<g data-a="{a}" data-b="{b}"{" class=auto" if auto else ""}><path class="w" d="{d}"/><path class="head" d="M0 0L-20 -11V11Z" transform="translate({ex:.0f} {ey:.0f}) rotate({ang})"/>' + (f'<circle class="hot" cx="{sx:.0f}" cy="{sy:.0f}" r="10"/>' if hit else "") + "</g>")
    fr = []
    for k, (x, y, w, h) in pos.items():
        im = io.BytesIO(); Image.open(io.BytesIO(SHOT[k]["png"])).convert("RGB").save(im, "WEBP", quality=82, method=3)
        fr.append(f'<figure class="fr" id="{k}" style="left:{x:.0f}px;top:{y:.0f}px;height:{h}px"><figcaption>{html.escape(NAMES[k])}</figcaption><img alt="{html.escape(NAMES[k])}" draggable="false" src="data:image/webp;base64,{base64.b64encode(im.getvalue()).decode()}"></figure>')
    css = lambda b: "left:{:.0f}px;top:{:.0f}px;width:{:.0f}px;height:{:.0f}px".format(*b)
    v = dict(LANG=A.lang, TITLE=L("Ablauf der Oberfläche", "Interface flow"), W=BW, H=BH, FIT=L("Alles", "Fit"), OUT=L("Kleiner", "Zoom out"), IN=L("Größer", "Zoom in"), WIRES="".join(svg), FRAMES="".join(fr),
        SECTIONS="".join(f'<section class="sec" style="{css(box[s])}"><h2>{n}</h2></section>' for s, n in SECTIONS.items()), JUMPS="".join(f'<button data-box="{",".join(str(round(v)) for v in (box[s][0], box[s][1] - 70, box[s][2], box[s][3] + 70))}">{n}</button>' for s, n in SECTIONS.items()))
    (A.out/"flow.html").write_text(re.sub(r"@(\w+)@", lambda m: str(v[m[1]]), (R/"tests_ui/flow.html").read_text())); return BW, BH

async def main():
    t0 = time.monotonic(); (A.out/"shots").mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        b = await pw.chromium.launch(); one = await Phone(b, A.port, playing=True).start(); two = await Phone(b, A.port + 10).start("if(location.protocol==='http:')Object.defineProperty(window,'isSecureContext',{value:false})")     # localhost could use the microphone directly, the real device can't
        for s in (one, two):
            if not await s.until(lambda m: m["config"], 20): sys.exit(f"{s.u} does not answer")
            s.post("/api/set", {"language": A.lang})
        await one.until(lambda m: m["net"] and m["update"], 5) or warn("no simulated Wi-Fi or updates")
        for f, r in zip(("main", "measuring"), await asyncio.gather(main_flow(one), measure_flow(two), return_exceptions=True)):
            if isinstance(r, Exception): ERR.append(f"{f} flow stopped: {type(r).__name__}: {str(r).splitlines()[0]}")
        w, h = compose(); f = min(2, 8900 / w); c = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=f); p = await c.new_page(); p.on("pageerror", lambda e: ERR.append("board: " + str(e)))
        await p.goto((A.out/"flow.html").resolve().as_uri() + "#still"); await p.evaluate("Promise.all([...document.images].map(i=>i.decode()))"); await p.screenshot(path=A.out/"flow.png", timeout=90000); await b.close()
    for x in WARN: print("warning:", x)
    for x in dict.fromkeys(ERR): print("ERROR:", x)
    print(f"{len(SHOT)} frames, {len(EDGE)} arrows, {len(WARN)} warnings, {len(set(ERR))} errors, {time.monotonic() - t0:.0f} s: {A.out/'flow.html'}, {A.out/'flow.png'} ({w * f:.0f}x{h * f:.0f})"); return 1 if ERR else 0

ps = [subprocess.Popen([sys.executable, R/"tests_ui/serve.py", str(n), *(["debug"] if n != A.port else [])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for n in (A.port, A.port + 10)]
try: code = asyncio.run(main())
finally: [q.terminate() for q in ps]; [q.wait() for q in ps]
sys.exit(code)
