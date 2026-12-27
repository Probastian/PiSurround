"""Bedient die Weboberfläche mit echten Berührungen (Playwright) gegen echte Steuerung und Engine.
Aufruf: python3 tests_ui/check_ui.py [Ordner für Bildschirmfotos]"""
import asyncio, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright
R = Path(__file__).resolve().parent.parent; OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()); T = Path(tempfile.mkdtemp())
env = {**os.environ, "PISURROUND_DRY": "1", "PISURROUND_CONFIG": str(T/"c.json"), "PISURROUND_SOCKET": str(T/"e.sock"), "PISURROUND_PORT": "8099", "PISURROUND_NET_SOCKET": str(T/"net.sock"), "PISURROUND_META_PORT": "5599"}
U = "http://localhost:8099"
def S(): return json.load(urllib.request.urlopen(U+"/api/state"))
VIEWS = ("einrichten", "raum", "boxen", "klang", "quellen", "equalizer", "fernbedienung", "anzeige", "homeassistant", "geraet", "netzwerk")
SMALL = "[...document.querySelectorAll('button,a,summary')].filter(e=>e.offsetParent&&(e.offsetHeight<44||e.offsetWidth<44)).map(e=>e.textContent+e.offsetWidth+'x'+e.offsetHeight)"
def post(u, d): urllib.request.urlopen(urllib.request.Request(U+u, json.dumps(d).encode(), {"Content-Type": "application/json"}))
async def run(b, name, w, hh, dark, touch, er, wizard=True):
    cx = await b.new_context(viewport={"width": w, "height": hh}, color_scheme="dark" if dark else "light", has_touch=touch, is_mobile=touch, device_scale_factor=2 if w < 500 else 1); pg = await cx.new_page()
    pg.on("pageerror", lambda e: er.append(str(e))); pg.on("console", lambda c: er.append(c.text) if c.type == "error" else None)
    await pg.goto(U); await pg.wait_for_timeout(600); cdp = await cx.new_cdp_session(pg)
    async def small(k): assert await pg.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0, k; assert not (s := await pg.evaluate(SMALL)), (k, s)
    async def tap(s): l = pg.locator(s).first; await (l.tap() if touch else l.click()); await pg.wait_for_timeout(300)
    async def drag(x, y, x2, y2, n=8):
        if touch:
            await cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            for i in range(1, n+1): await cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x+(x2-x)*i/n, "y": y+(y2-y)*i/n}]}); await pg.wait_for_timeout(16)
            await cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        else: await pg.mouse.move(x, y); await pg.mouse.down(); await pg.mouse.move(x2, y2, steps=n); await pg.mouse.up()
        await pg.wait_for_timeout(400)
    if wizard:                                                  # erster Start: der Assistent kommt von selbst
        post("/api/set", {"setup": {"done": False, "step": "name"}, "map": [0, 1, 2, 3, 4, 5]}); await pg.reload(); await pg.wait_for_timeout(600); shots = []
        async def step(title):
            await pg.wait_for_function("t=>document.querySelector('#setup h2')?.textContent===t", arg=title); await pg.wait_for_timeout(350); await small(title); shots.append(title); await pg.screenshot(path=OUT/f"{name}-assistent-{len(shots)}.png", full_page=True)
        nxt = "#setup .view > .row:last-child .main"
        await step("Name und Land"); await pg.locator("label:has-text('Name der Anlage') input").fill("Wohnzimmer"); await tap(nxt)
        await step("WLAN"); assert S()["config"]["name"] == "Wohnzimmer"; assert await pg.locator(nxt).inner_text() == "Überspringen"
        assert await pg.locator(".wl:has-text('Neubau')").is_disabled(); await tap(".wl:has-text('Zuhause')"); await pg.locator("input[type=password]").fill("falsches-passwort"); await small("WLAN-Formular"); await pg.screenshot(path=OUT/f"{name}-wlan.png", full_page=True); await tap("text=Verbinden")
        assert "wechselt jetzt" in await pg.locator("#setup .note").inner_text(); await small("Wechsel"); await pg.screenshot(path=OUT/f"{name}-wechsel.png", full_page=True); await pg.wait_for_selector("text=Das Passwort für „Zuhause“ stimmt nicht"); await small("Fehler"); await pg.screenshot(path=OUT/f"{name}-falsch.png", full_page=True)
        await tap(".wl:has-text('Zuhause')"); await pg.locator("input[type=password]").fill("geheim123"); await tap("text=Verbinden"); await pg.wait_for_selector("text=Verbunden mit „Zuhause“"); assert "geheim" not in json.dumps(S()); await pg.wait_for_timeout(400); assert await pg.locator(nxt).inner_text() == "Weiter"
        await pg.reload(); await pg.wait_for_timeout(500); await step("WLAN"); await tap(nxt)            # nach dem Netzwechsel geht es am selben Schritt weiter
        await step("Soundkarte"); await tap(nxt); await step("Welche Box ist welche?")
        await tap("text=Testton abspielen"); assert S()["test"] == "FL"; await tap("[data-k=FL]"); assert S()["test"] == "FC"; await tap(".six [data-k=LFE]"); assert S()["config"]["map"] == [0, 1, 3, 2, 4, 5] and S()["status"]["map"] == [0, 1, 3, 2, 4, 5]
        await pg.wait_for_timeout(300); await small("Getauscht"); await pg.screenshot(path=OUT/f"{name}-getauscht.png", full_page=True)
        for k in ("FC", "FR", "RL", "RR", "LFE"): assert S()["test"] == k; await tap(f".six [data-k={k}]")
        assert S()["test"] is None; await tap(nxt); await step("Raum und Sitzplatz"); await tap(nxt); await step("Alle gleich laut"); await tap("[aria-label='Testton: Center']"); assert S()["test"] == "FC"; await tap(nxt)
        await step("Ton vom Fernseher"); assert S()["test"] is None; await tap(nxt); await step("Fernbedienung"); await tap(nxt); await step("Fertig"); await tap(nxt)
        assert S()["config"]["setup"]["done"] and await pg.evaluate("location.hash") == ""; post("/api/set", {"map": [0, 1, 2, 3, 4, 5]}); await pg.reload(); await pg.wait_for_timeout(500); assert await pg.evaluate("location.hash") == ""
        post("/api/net", {"op": "forget"}); await pg.wait_for_timeout(2600)
    await tap("#src >> text=TV"); await tap("#prof >> text=Gaming"); c = S()["config"]; assert (c["source"], c["profile"]) == ("tv", "Gaming"), c
    post("/api/set", {"volume": 25, "mute": False}); await pg.wait_for_timeout(1000); v = 25; f = await pg.locator("#fader").bounding_box(); x, y = f["x"]+f["width"]*.95, f["y"]+20
    await (pg.touchscreen.tap(x, y) if touch else pg.mouse.click(x, y)); await pg.wait_for_timeout(300); assert S()["config"]["volume"] == v, "Antippen darf nicht laut machen"
    await drag(f["x"]+30, f["y"]+28, f["x"]+30+f["width"]*.25, f["y"]+28); n = S()["config"]["volume"]; assert v+10 < n < v+28, (v, n)
    await tap("#down"); assert S()["config"]["volume"] == n-2
    await tap("#mute"); assert S()["config"]["mute"]; await tap("#mute"); assert not S()["config"]["mute"]
    print(name, "Startseite muss scrollen um", await pg.evaluate("document.documentElement.scrollHeight-innerHeight"), "px"); assert not (s := await pg.evaluate(SMALL)), s
    # Alles in einem Aufruf, sonst zeichnet die laufende Verbindung dazwischen neu
    r = await pg.evaluate("""()=>{const e=document.documentElement,h=e.scrollHeight,k=st;st={...st,track:{title:'Ein sehr langer Titel, der nie in eine Zeile passt (Remastered)',artist:'Beispielband',album:''},status:{...st.status,out_open:true,active:true,source:'spotify'}};st.online=true;now();
        const r=[e.scrollWidth-innerWidth,e.scrollHeight-h,$('now').textContent];st=k;now();return r}"""); assert r[0] <= 0 and r[1] <= 2 and "Beispielband · Spotify" in r[2], r
    await pg.screenshot(path=OUT/f"{name}-home.png")
    if w < 900: await tap("#open")
    for k in VIEWS:
        await pg.evaluate(f"location.hash='#{k}'"); await pg.wait_for_timeout(300)
        assert await pg.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0, k; assert not (s := await pg.evaluate(SMALL)), (k, s)
        if k == "raum":
            d = pg.locator(".edit .spk").first; await d.scroll_into_view_if_needed(); q = await d.bounding_box(); old = S()["config"]["room"]["speakers"]["FL"]; y0 = await pg.evaluate("scrollY")
            await drag(q["x"]+22, q["y"]+22, q["x"]+62, q["y"]+82); n = S()["config"]["room"]["speakers"]["FL"]; assert n[0] > old[0] and n[1] > old[1], (old, n); assert await pg.evaluate("scrollY") == y0
            if name == "s360":
                r = await pg.locator(".edit").bounding_box(); await drag(r["x"]+r["width"]*.5, r["y"]+r["height"]*.4, r["x"]+r["width"]*.5, r["y"]-60); assert await pg.evaluate("scrollY") > y0, "Seite muss über dem Raum scrollen"; assert S()["config"]["room"]["speakers"]["FL"] == n
            await d.focus(); await pg.keyboard.press("ArrowRight"); await pg.wait_for_timeout(300); assert S()["config"]["room"]["speakers"]["FL"][0] > n[0]
        if k == "boxen": g = S()["config"]["profiles"]["Gaming"]["gains"]["FL"]; await tap("[aria-label='Testton: Vorn links']"); assert S()["test"] == "FL"; await tap("[aria-label='Vorn links lauter']"); assert S()["config"]["profiles"]["Gaming"]["gains"]["FL"] == g+.5
        if k == "equalizer" and name == "s360": await tap("text=Band hinzufügen"); assert len(S()["config"]["profiles"]["Gaming"]["eq"]["FL"]) == 1
        if k == "equalizer" and name == "s360":
            await tap("text=alles darunter"); await tap("text=Zum Vergleich"); assert S()["compare"]; await tap("text=Klangänderung wieder an"); assert not S()["compare"]
            await tap("text=Auf alle Boxen"); await tap("dialog >> button.main"); q = S()["config"]["profiles"]["Gaming"]["eq"]; assert q["RR"] == q["FL"] and q["FL"][0]["t"] == 1 and not q["LFE"], q
        if k == "klang": await tap("#setup >> text=Mittel"); assert S()["config"]["profiles"]["Gaming"]["night"] == 2
        if k == "klang" and name == "s360":
            await tap("text=Als neues Profil"); await pg.locator("dialog input").fill("Abend"); await pg.screenshot(path=OUT/"dialog.png"); await tap("dialog >> text=Speichern"); assert S()["config"]["profile"] == "Abend"
            await tap("text=Profil löschen"); await tap("dialog >> button >> text=Löschen"); assert "Abend" not in S()["config"]["profiles"]; await tap("#setup .chips >> text=Gaming")
        if k == "homeassistant" and name == "s390":
            await tap("summary"); await pg.locator("label:has-text('Adresse des Brokers') input").fill("http://x"); await tap("text=MQTT speichern"); assert "ohne http" in await pg.locator("#toast").inner_text() and not S()["config"]["mqtt"]["host"]
        if k == "fernbedienung": await tap("[aria-label='Anlernen: Lauter']"); assert S()["learn"] == "volume_up"
        await pg.screenshot(path=OUT/f"{name}-{k}.png", full_page=k != "einrichten")
        if k == "fernbedienung": await tap("[aria-label='Abbrechen: Lauter']")
        if k == "boxen": await tap("[aria-label='Stopp: Vorn links']")
    await cx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); er = []
        await run(b, "s320", 320, 568, 1, True, er) if "--klein" in sys.argv else None
        for a in (("s360", 360, 740, 0, True), ("s390", 390, 844, 1, True), ("tablet", 820, 1180, 0, True), ("desktop", 1280, 860, 0, False)): await run(b, *a, er)
        er = [e for e in er if "400" not in e]; print("Skriptfehler:", er); assert not er; await b.close()
ps = [subprocess.Popen(["python3", R/"tests_ui/fake_net.py", T]), subprocess.Popen([R/"engine/pisurroundd", "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", T/"e.sock"], env=env, stderr=subprocess.DEVNULL), subprocess.Popen(["python3", R/"control/pisurround_control.py"], env=env, stdout=subprocess.DEVNULL)]
try: time.sleep(2); asyncio.run(main()); print("Alles in Ordnung, Bilder in", OUT)
finally: [q.terminate() for q in ps]
