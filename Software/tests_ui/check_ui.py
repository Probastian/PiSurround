"""Uses the web interface with real touches (Playwright) against the real control service and engine, in every language.
Usage: python3 tests_ui/check_ui.py [folder for screenshots] [--small]"""
import asyncio, json, os, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright
R = Path(__file__).resolve().parent.parent; OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()); T = Path(tempfile.mkdtemp())
env = {**os.environ, "PISURROUND_DRY": "1", "PISURROUND_CONFIG": str(T/"c.json"), "PISURROUND_SOCKET": str(T/"e.sock"), "PISURROUND_PORT": "8099", "PISURROUND_NET_SOCKET": str(T/"net.sock"), "PISURROUND_META_PORT": "5599", "PISURROUND_TLS_PORT": "8449", "PISURROUND_UPDATE_SOCKET": str(T/"update.sock"), "PISURROUND_ANALYZE": str(R/"engine/pisurround-analyze")}
U = "http://localhost:8099"
def S(): return json.load(urllib.request.urlopen(U+"/api/state"))
VIEWS = ("settings", "room", "calibration", "speakers", "sound", "sources", "equalizer", "remote", "display", "homeassistant", "device", "network", "updates")
SMALL = "[...document.querySelectorAll('button,a,summary')].filter(e=>e.offsetParent&&(e.offsetHeight<44||e.offsetWidth<44)).map(e=>e.textContent+e.offsetWidth+'x'+e.offsetHeight)"
TX = {c: json.loads((R/f"control/lang/{c}.json").read_text()) for c in ("en", "de")}
def post(u, d): urllib.request.urlopen(urllib.request.Request(U+u, json.dumps(d).encode(), {"Content-Type": "application/json"}))
async def run(b, name, lang, w, hh, dark, touch, er, wizard=True):
    def t(k, **p): return re.sub(r"\{(\w+)\}", lambda m: str(p[m[1]]), TX[lang][k])
    cx = await b.new_context(locale={"en": "en-GB", "de": "de-DE"}[lang], viewport={"width": w, "height": hh}, color_scheme="dark" if dark else "light", has_touch=touch, is_mobile=touch, device_scale_factor=2 if w < 500 else 1); pg = await cx.new_page()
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
    if wizard:                                                  # first start: the wizard comes up by itself
        post("/api/set", {"language": "de" if lang == "en" else "en", "setup": {"done": False, "step": "language"}, "map": [0, 1, 2, 3, 4, 5]}); await pg.reload(); await pg.wait_for_timeout(600); shots = []
        async def step(title):
            await pg.wait_for_function("t=>document.querySelector('#setup h2')?.textContent===t", arg=title); await pg.wait_for_timeout(350); await small(title); shots.append(title); await pg.screenshot(path=OUT/f"{name}-wizard-{len(shots)}.png", full_page=True)
        nxt = "#setup .view > .row:last-child .main"
        await step(t("wizard.language.title")); other = "de" if lang == "en" else "en"; assert S()["config"]["language"] == other          # the browser's language is only a suggestion
        await tap(f"#setup [data-k={other}]"); await pg.wait_for_function("t=>document.querySelector('#setup h2').textContent===t", arg=TX[other]["wizard.language.title"]); assert S()["config"]["language"] == other
        await tap(f"#setup [data-k={lang}]"); await pg.wait_for_timeout(300); assert S()["config"]["language"] == lang and await pg.evaluate("document.documentElement.lang") == lang; await tap(nxt)
        await step(t("wizard.name.title")); await pg.locator(f"label:has-text('{t('device.name')}') input").fill("Living room"); assert t("wizard.name.country") in await pg.locator("#setup").inner_text() and ("Österreich" if lang == "de" else "Austria") in await pg.locator("#setup select").first.inner_text(); await tap(nxt)
        await step(t("wizard.wifi.title")); assert S()["config"]["name"] == "Living room"; assert await pg.locator(nxt).inner_text() == t("wizard.skip")
        assert await pg.locator(".wl:has-text('Office')").is_disabled(); await tap(".wl:has-text('Home')"); await pg.locator("input[type=password]").fill("wrong-password"); await small("wifi form"); await pg.screenshot(path=OUT/f"{name}-wifi.png", full_page=True); await tap("#setup form .main")
        assert t("wifi.switching") in await pg.locator("#setup .note").inner_text(); await small("switching"); await pg.screenshot(path=OUT/f"{name}-switching.png", full_page=True); await pg.wait_for_selector("text=" + t("wifi.error.password", ssid="Home")); await small("error"); await pg.screenshot(path=OUT/f"{name}-wrong.png", full_page=True)
        await tap(".wl:has-text('Home')"); await pg.locator("input[type=password]").fill("secret123"); await tap("#setup form .main"); await pg.wait_for_selector("text=" + t("wifi.connected", ssid="Home", ip="")[:20]); assert "secret" not in json.dumps(S()); await pg.wait_for_timeout(400); assert await pg.locator(nxt).inner_text() == t("wizard.next")
        await pg.reload(); await pg.wait_for_timeout(500); await step(t("wizard.wifi.title")); await tap(nxt)            # after switching networks it continues at the same step
        await step(t("wizard.card.title")); await tap(nxt); await step(t("wizard.speakers.title"))
        await tap("text=" + t("wizard.speakers.play")); assert S()["test"] == "FL"; await tap("[data-k=FL]"); assert S()["test"] == "FC"; await tap(".six [data-k=LFE]"); assert S()["config"]["map"] == [0, 1, 3, 2, 4, 5] and S()["status"]["map"] == [0, 1, 3, 2, 4, 5]
        await pg.wait_for_timeout(300); await small("swapped"); await pg.screenshot(path=OUT/f"{name}-swapped.png", full_page=True)
        for k in ("FC", "FR", "RL", "RR", "LFE"): assert S()["test"] == k; await tap(f".six [data-k={k}]")
        assert S()["test"] is None; await tap(nxt); await step(t("wizard.room.title")); await tap(nxt); await step(t("wizard.measure.title")); assert await pg.locator(nxt).inner_text() == t("wizard.skip"); await tap(nxt); await step(t("wizard.levels.title")); await tap(f"[aria-label='{t('speakers.test_for', name='Center')}']"); assert S()["test"] == "FC"; await tap(nxt)
        await step(t("wizard.tv.title")); assert S()["test"] is None; await tap(nxt); await step(t("wizard.remote.title")); await tap(nxt); await step(t("wizard.done.title")); await tap(nxt)
        assert S()["config"]["setup"]["done"] and await pg.evaluate("location.hash") == ""; post("/api/set", {"map": [0, 1, 2, 3, 4, 5]}); await pg.reload(); await pg.wait_for_timeout(500); assert await pg.evaluate("location.hash") == ""
        post("/api/net", {"op": "forget"}); await pg.wait_for_timeout(2600)
    await tap("#src >> text=TV"); await tap("#prof >> text=Gaming"); c = S()["config"]; assert (c["source"], c["profile"]) == ("tv", "gaming"), c
    post("/api/set", {"volume": 25, "mute": False}); await pg.wait_for_timeout(1000); v = 25; f = await pg.locator("#fader").bounding_box(); x, y = f["x"]+f["width"]*.95, f["y"]+20
    await (pg.touchscreen.tap(x, y) if touch else pg.mouse.click(x, y)); await pg.wait_for_timeout(300); assert S()["config"]["volume"] == v, "a tap must not make it loud"
    await drag(f["x"]+30, f["y"]+28, f["x"]+30+f["width"]*.25, f["y"]+28); n = S()["config"]["volume"]; assert v+10 < n < v+28, (v, n)
    await tap("#down"); assert S()["config"]["volume"] == n-2
    await tap("#mute"); assert S()["config"]["mute"]; await tap("#mute"); assert not S()["config"]["mute"]
    print(name, "home page has to scroll by", await pg.evaluate("document.documentElement.scrollHeight-innerHeight"), "px"); assert not (s := await pg.evaluate(SMALL)), s
    # all in one call, otherwise the live connection repaints in between
    r = await pg.evaluate("""()=>{const e=document.documentElement,h=e.scrollHeight,k=st;st={...st,track:{title:'A very long title that will never fit into one line (Remastered)',artist:'Example band',album:''},status:{...st.status,out_open:true,active:true,source:'spotify'}};st.online=true;now();
        const r=[e.scrollWidth-innerWidth,e.scrollHeight-h,$('now').textContent];st=k;now();return r}"""); assert r[0] <= 0 and r[1] <= 2 and "Example band · Spotify" in r[2], r
    await pg.screenshot(path=OUT/f"{name}-home.png")
    if w < 900: await tap("#open")
    for k in VIEWS:
        await pg.evaluate(f"location.hash='#{k}'"); await pg.wait_for_timeout(300)
        assert await pg.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0, k; assert not (s := await pg.evaluate(SMALL)), (k, s)
        if k == "room":
            post("/api/set", {"room": {"speakers": {"FL": [1.0, .4]}}}); await pg.wait_for_timeout(1100)
            d = pg.locator(".edit .spk").first; await d.scroll_into_view_if_needed(); q = await d.bounding_box(); old = S()["config"]["room"]["speakers"]["FL"]; y0 = await pg.evaluate("scrollY")
            await drag(q["x"]+22, q["y"]+22, q["x"]+62, q["y"]+82); n = S()["config"]["room"]["speakers"]["FL"]; assert n[0] > old[0] and n[1] > old[1], (old, n); assert await pg.evaluate("scrollY") == y0
            if name.startswith("s360"):
                r = await pg.locator(".edit").bounding_box(); await drag(r["x"]+r["width"]*.5, r["y"]+r["height"]*.4, r["x"]+r["width"]*.5, r["y"]-60); assert await pg.evaluate("scrollY") > y0, "page must scroll over the room"; assert S()["config"]["room"]["speakers"]["FL"] == n
            await d.focus(); await pg.keyboard.press("ArrowRight"); await pg.wait_for_timeout(300); assert S()["config"]["room"]["speakers"]["FL"][0] > n[0]
        if k == "speakers": g = S()["config"]["profiles"]["gaming"]["gains"]["FL"]; await tap(f"[aria-label='{t('speakers.test_for', name=t('speaker.FL'))}']"); assert S()["test"] == "FL"; await tap(f"[aria-label='{t('speakers.louder', name=t('speaker.FL'))}']"); assert S()["config"]["profiles"]["gaming"]["gains"]["FL"] == g+.5
        if k == "equalizer" and name.startswith("s360"): post("/api/set", {"sound": {"eq": {c: [] for c in ("FL", "FR", "FC", "RL", "RR")}}}); await pg.wait_for_timeout(1100); await tap("text=" + t("eq.add")); assert len(S()["config"]["profiles"]["gaming"]["eq"]["FL"]) == 1
        if k == "equalizer" and name.startswith("s360"):
            await tap("text=" + t("eq.low")); await tap("text=" + t("eq.compare_on")); assert S()["compare"]; await tap("text=" + t("eq.compare_off")); assert not S()["compare"]
            await tap("text=" + t("eq.copy")); await tap("dialog >> button.main"); q = S()["config"]["profiles"]["gaming"]["eq"]; assert q["RR"] == q["FL"] and q["FL"][0]["t"] == 1 and not q["LFE"], q
        if k == "sound": await tap(f"#setup [aria-label='{t('sound.night')}'] [data-k='2']"); assert S()["config"]["profiles"]["gaming"]["night"] == 2
        if k == "sound" and name.startswith("s360"):
            await tap("text=" + t("sound.save_as")); await pg.locator("dialog input").fill("Evening"); await pg.screenshot(path=OUT/"dialog.png"); await tap("dialog >> button.main"); assert S()["config"]["profile"] == "Evening"
            await tap("text=" + t("sound.delete")); await tap("dialog >> button.bad"); assert "Evening" not in S()["config"]["profiles"]; await tap("#setup .chips >> text=Gaming")
        if k == "homeassistant" and name == "s390":
            await tap("summary"); await pg.locator(f"label:has-text('{t('ha.broker')}') input").fill("http://x"); await tap("text=" + t("ha.mqtt_save")); assert t("error.mqtt_host") in await pg.locator("#toast").inner_text() and not S()["config"]["mqtt"]["host"]
        if k == "remote": await tap(f"[aria-label='{t('remote.learn_for', action=t('action.volume_up'))}']"); assert S()["learn"] == "volume_up"
        await pg.screenshot(path=OUT/f"{name}-{k}.png", full_page=k != "settings")
        if k == "remote": await tap(f"[aria-label='{t('remote.cancel_for', action=t('action.volume_up'))}']")
        if k == "speakers": await tap(f"[aria-label='{t('speakers.stop_for', name=t('speaker.FL'))}']")
        if k == "updates":
            assert t("update.enable_text") in await pg.locator("#setup").inner_text() and not S()["update"]["enabled"]; await tap("text=" + t("update.enable")); await pg.wait_for_selector(f"button:text-is('{t('update.check')}')"); assert S()["update"]["enabled"]
            await tap(f"button:text-is('{t('update.check')}')"); await pg.wait_for_selector("text=" + t("update.available", version="9.9.0")); await tap("summary"); await small("offer"); await pg.screenshot(path=OUT/f"{name}-updates-offer.png", full_page=True)
            x = await pg.evaluate("()=>{const k=st;st={...st,update:{...st.update,confirm:{what:'auto',code:'482'}}};view.update();const r=document.querySelector('#setup .note').textContent;st=k;view.update();return r}"); assert x == t("update.confirm", code="482")
            await tap("text=" + t("update.install", version="9.9.0")); await tap("dialog >> button.main"); await pg.wait_for_selector("text=" + t("update.done", version="9.9.0")); post("/api/update", {"op": "enable", "on": False}); await pg.wait_for_timeout(300); await small("updates off")
        if k == "device":                                       # switching the language keeps the view
            other = "de" if lang == "en" else "en"; await pg.locator("#setup select").select_option(other); await pg.wait_for_function("t=>document.querySelector('#setup h2').textContent===t", arg=TX[other]["device.title"]); assert await pg.locator("#prof button").first.inner_text() == TX[other]["profile.movie"]
            await pg.locator("#setup select").select_option(lang); await pg.wait_for_function("t=>document.querySelector('#setup h2').textContent===t", arg=t("device.title")); assert S()["config"]["language"] == lang
    left = await pg.evaluate("document.body.innerText.match(/\\b(ui|home|wizard|room|measure|sound|speakers|device|network|wifi)\\.[a-z_.]+/)"); assert not left, left
    await cx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); er = []
        await run(b, "s320", "de", 320, 568, 1, True, er) if "--small" in sys.argv else None
        for a in (("s360", "de", 360, 740, 0, True), ("s390", "en", 390, 844, 1, True), ("s360en", "en", 360, 740, 0, True), ("tablet", "de", 820, 1180, 0, True), ("desktop", "en", 1280, 860, 0, False), ("desktop-de", "de", 1280, 860, 0, False)): await run(b, *a, er); print(a[0], "ok")
        er = [e for e in er if "400" not in e]; print("script errors:", er); assert not er; await b.close()
ps = [subprocess.Popen(["python3", R/"tests_ui/fake_net.py", T]), subprocess.Popen(["python3", R/"tests_ui/fake_update.py", T]), subprocess.Popen([R/"engine/pisurroundd", "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", T/"e.sock"], env=env, stderr=subprocess.DEVNULL), subprocess.Popen(["python3", R/"control/pisurround_control.py"], env=env, stdout=subprocess.DEVNULL)]
try: time.sleep(2); asyncio.run(main()); print("All good, screenshots in", OUT)
finally: [q.terminate() for q in ps]
