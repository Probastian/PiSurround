"""Room distances and measuring with a fake microphone, as a user would do it (Playwright, real service and engine).
Usage: python3 tests_ui/check_room.py [folder for screenshots]"""
import asyncio, json, math, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright
import numpy as np
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R/"demo")); import synthroom as sr
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()); T = Path(tempfile.mkdtemp()); U = "http://localhost:8098"
env = {**os.environ, "PISURROUND_DRY": "1", "PISURROUND_CONFIG": str(T/"c.json"), "PISURROUND_SOCKET": str(T/"e.sock"), "PISURROUND_PORT": "8098", "PISURROUND_TLS_PORT": "8448", "PISURROUND_META_PORT": "5597", "PISURROUND_ANALYZE": str(R/"engine/pisurround-analyze")}
TX = {c: json.loads((R/f"control/lang/{c}.json").read_text()) for c in ("en", "de")}
def S(): return json.load(urllib.request.urlopen(U + "/api/state"))
def post(u, d): urllib.request.urlopen(urllib.request.Request(U + u, json.dumps(d).encode(), {"Content-Type": "application/json"}))
def dist(a, b): r = S()["config"]["room"]; p = {**r["speakers"], "me": r["listener"]}; return math.dist(p[a], p[b])
START = {"width": 4.5, "depth": 4.0, **{k: sr.ROOM[k] for k in ("listener", "speakers")}}
SMALL = "[...document.querySelectorAll('button,a,summary')].filter(e=>e.offsetParent&&(e.offsetHeight<44||e.offsetWidth<44)).map(e=>e.textContent+e.offsetWidth+'x'+e.offsetHeight)"
CLASH = """()=>{const b=[...document.querySelectorAll('.edit .chip,.edit .spk b,.edit .me b')].map(e=>[e.textContent,e.getBoundingClientRect()]),o=[];
for(let i=0;i<b.length;i++)for(let j=i+1;j<b.length;j++){const[p,q]=[b[i][1],b[j][1]];if(!(b[i][0].includes('m')||b[j][0].includes('m')))continue;if(p.left<q.right-1&&q.left<p.right-1&&p.top<q.bottom-1&&q.top<p.bottom-1)o.push(b[i][0]+'/'+b[j][0])}return o}"""

async def geometry(b, name, lang, w, h, touch, er):
    t = lambda k, **p: __import__("re").sub(r"\{(\w+)\}", lambda m: str(p[m[1]]), TX[lang][k]); n = lambda v: str(v).replace(".", "," if lang == "de" else ".")
    post("/api/set", {"language": lang, "setup": {"done": True, "step": "done"}, "calibration": None, "room": START})
    cx = await b.new_context(viewport={"width": w, "height": h}, has_touch=touch, is_mobile=touch, device_scale_factor=2 if w < 500 else 1); g = await cx.new_page(); g.on("pageerror", lambda e: er.append(str(e)))
    await g.goto(U + "/#room"); await g.wait_for_timeout(600)
    async def clean(): assert await g.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0; assert not (s := await g.evaluate(SMALL)), s; assert not (s := await g.evaluate(CLASH)), s
    async def shot(k): await g.screenshot(path=OUT/f"room-{name}-{k}.png")
    async def type_(label, v, fits=True):
        await g.locator(f"button.dist[aria-label^='{label}: ']").click(); await g.locator("dialog input").fill(v); await g.locator("dialog .main").click(); await g.wait_for_timeout(350)
        assert await g.locator("dialog").evaluate("d=>d.open") != fits
    sp = lambda k: t("speaker." + k); undo = g.locator("button", has_text=t("room.undo"))
    await clean(); await shot("1-overview"); assert await undo.is_disabled(); chips = await g.locator(".chip").all_inner_texts(); assert t("room.metres", n=n("2.53")) in chips and len(chips) >= 6, chips
    # seat distance: the speaker moves along its direction, nothing else
    r0 = S()["config"]["room"]; await type_(sp("RL"), n("1.5")); r = S()["config"]["room"]; a, b_ = r["speakers"]["RL"], r0["speakers"]["RL"]; l = r["listener"]
    assert abs(dist("RL", "me") - 1.5) < .002 and abs((a[0]-l[0]) * (b_[1]-l[1]) - (a[1]-l[1]) * (b_[0]-l[0])) < .01 and all(r["speakers"][c] == r0["speakers"][c] for c in r["speakers"] if c != "RL")
    await undo.click(); await g.wait_for_timeout(300); assert S()["config"]["room"] == r0 and await undo.is_disabled()
    # pairs: left and right move both
    await type_(t("room.pair", a=sp("FL"), b=sp("FR")), n("3.1")); r = S()["config"]["room"]["speakers"]; assert abs(r["FL"][0] - .7) < .002 and abs(r["FR"][0] - 3.8) < .002
    await type_(t("room.pair", a=sp("FL"), b=sp("RL")), "3"); assert abs(dist("FL", "RL") - 3) < .002 and S()["config"]["room"]["speakers"]["FL"] == r["FL"]
    # too far: said, not cut off; the room can grow
    before = S()["config"]["room"]; await type_(sp("RR"), "4", fits=False); assert t("room.no_fit", max="").split(".")[0] in await g.locator("dialog [role=alert]").inner_text() and S()["config"]["room"] == before; await clean(); await shot("2-too-far")
    await g.locator("dialog button", has_text=t("room.enlarge")).click(); await g.wait_for_timeout(350); assert abs(dist("RR", "me") - 4) < .002 and S()["config"]["room"]["width"] > 4.5
    for bad in ("abc", "-1", "0", "99", ""): await type_(sp("FC"), bad, fits=False); await g.keyboard.press("Escape"); await g.wait_for_timeout(100)
    await undo.click(); await g.wait_for_timeout(300)
    # selecting shows all other distances; exact position
    d = g.locator(".edit .spk").nth(3); await (d.tap() if touch else d.click()); await g.wait_for_timeout(250); assert await d.get_attribute("aria-pressed") == "true" and await g.locator("button.dist").count() == 6; await clean(); await shot("3-selected")
    x = g.locator("label", has_text=t("room.from_left")).locator("input"); await x.fill(n("0.55")); await x.press("Enter"); await g.wait_for_timeout(300); assert S()["config"]["room"]["speakers"]["RL"][0] == .55
    await x.fill("50"); await x.press("Enter"); await g.wait_for_timeout(300); assert S()["config"]["room"]["speakers"]["RL"][0] == .55 and await g.locator("#toast").is_visible()
    # keyboard only
    await d.focus(); await g.keyboard.press("ArrowRight"); await g.keyboard.press("Shift+ArrowRight"); await g.wait_for_timeout(300); assert abs(S()["config"]["room"]["speakers"]["RL"][0] - .66) < .001; await g.keyboard.press("Enter"); await g.wait_for_timeout(150); assert await d.get_attribute("aria-pressed") == "false"
    # live while dragging, snaps into symmetry
    post("/api/set", {"room": START}); await g.wait_for_timeout(1100); q = await d.bounding_box(); box = await g.locator(".edit").bounding_box(); one = box["width"] / 4.5; label = g.locator(f"button.dist[aria-label^='{sp('RL')}: ']"); old = await label.inner_text(); drawn = f"button.dist[aria-label^='{t('room.to', name=t('room.seat'))}: ']"
    if not touch:
        cx_, cy = q["x"] + 22, q["y"] + 22; await g.mouse.move(cx_, cy); await g.mouse.down(); await g.mouse.move(cx_ - .3 * one, cy - .3 * one, steps=5); assert await g.locator(drawn).inner_text() != old, "live"; assert not await g.evaluate(CLASH)
        await g.mouse.move(cx_ + .05 * one, cy + .04 * one, steps=5); await shot("4-snap"); await g.mouse.up(); await g.wait_for_timeout(300); assert S()["config"]["room"]["speakers"]["RL"] == [.8, 3.6]
    post("/api/set", {"room": {"speakers": {"FL": [.6, .5], "RL": [.7, 3.5]}}}); await g.wait_for_timeout(1100); await g.locator("button", has_text=t("room.mirror")).click(); await g.wait_for_timeout(300); assert S()["config"]["room"]["speakers"]["FR"] == [3.9, .5]
    # smaller room asks first
    f = g.locator("label", has_text=t("room.width")).locator("input"); await f.fill("3"); await f.press("Tab"); await g.wait_for_timeout(200); assert await g.locator("dialog").evaluate("d=>d.open"); await g.locator("dialog button").first.click(); assert S()["config"]["room"]["width"] == 4.5
    # labels never lie on top of each other, whatever the room looks like
    rng = np.random.default_rng(1)
    for i in range(12):
        W, D = float(rng.uniform(2, 9)), float(rng.uniform(2, 9)); p = lambda: [float(rng.uniform(0, W)), float(rng.uniform(0, D))]; post("/api/set", {"room": {"width": W, "depth": D, "listener": p(), "speakers": {c: p() for c in sr.CH}}}); await g.wait_for_timeout(1000 if not i else 250); assert not (s := await g.evaluate(CLASH)), (i, s)
    post("/api/set", {"room": START}); await cx.close(); print(name, "ok")

async def measuring(b, name, lang, w, h, er):
    """http page -> warning explained -> https page with microphone -> result -> apply."""
    t = lambda k, **p: __import__("re").sub(r"\{(\w+)\}", lambda m: str(p[m[1]]), TX[lang][k])
    post("/api/set", {"language": lang, "setup": {"done": True, "step": "done"}, "calibration": None, "room": START}); post("/api/measure/discard", {})
    cx = await b.new_context(viewport={"width": w, "height": h}, has_touch=w < 500, is_mobile=w < 500, device_scale_factor=2 if w < 500 else 1, ignore_https_errors=True); g = await cx.new_page(); g.on("pageerror", lambda e: er.append(str(e)))
    await g.add_init_script("if(location.protocol==='http:')Object.defineProperty(window,'isSecureContext',{value:false})")      # localhost would be allowed, the device isn't
    async def shot(k, full=False):
        if full: await g.set_viewport_size({"width": w, "height": 2300}); await g.wait_for_timeout(250)
        await g.screenshot(path=OUT/f"room-{name}-{k}.png"); assert await g.evaluate("document.documentElement.scrollWidth-innerWidth") <= 0; assert not (s := await g.evaluate(SMALL)), s
        if full: await g.set_viewport_size({"width": w, "height": h}); await g.wait_for_timeout(150)
    await g.goto(U + "/#calibration"); await g.wait_for_timeout(500); await shot("5-start"); start = g.locator("button", has_text=t("measure.start")); assert await start.is_disabled()
    await g.locator("label", has_text=t("measure.order_ok")).click(); await start.click(); await g.wait_for_timeout(200); await shot("6-warning"); await g.locator("dialog .main").click(); await g.wait_for_url("https://**"); await g.wait_for_timeout(500); await shot("7-page")
    await g.locator("#go").click(); await g.wait_for_timeout(1500); await g.locator("#stop").click(); await g.wait_for_selector("#msg:not([hidden])"); assert t("measure.error.stopped") in await g.locator("#msg").inner_text(); await g.wait_for_timeout(500); assert S()["measure"]["state"] == "idle"
    await g.reload(); await g.wait_for_timeout(500); await g.locator("#go").click(); await g.wait_for_timeout(10000); await shot("8-playing"); await g.wait_for_function("document.querySelector('#msg').textContent", timeout=60000); await g.wait_for_timeout(200)
    assert await g.locator("#msg").inner_text() == t("measure.worked"), await g.locator("#msg").inner_text(); await shot("9-done"); m = S(); assert m["config"]["calibration"] is None and m["measure"]["proposal"]["polarity"]["RL"] == -1
    await g.locator("#after a").click(); await g.wait_for_function("location.protocol==='http:'"); await g.wait_for_timeout(700); await g.locator("form input").fill("2,53"); await g.locator("form .btn").click(); await g.wait_for_timeout(400); await shot("10-proposal", True)
    p = S()["measure"]["proposal"]["distances"]; assert all(abs(p[c] - sr.distances(sr.ROOM)[c]) < .02 for c in p), p
    await g.locator("button.main", has_text=t("measure.apply")).click(); await g.wait_for_timeout(500); await shot("11-applied"); s = S(); assert s["alignment"]["RL"]["polarity"] == -1 and s["config"]["room"]["speakers"] == START["speakers"]
    await g.locator("button", has_text=t("measure.compare_on")).click(); await g.wait_for_timeout(300); assert S()["bypass"]; await g.locator("button", has_text=t("measure.compare_off")).click(); await g.wait_for_timeout(300); assert not S()["bypass"]
    await g.goto(U + "/#room"); await g.wait_for_timeout(500); await shot("12-measured"); await g.locator("button", has_text=t("room.use_drawing")).click(); await g.wait_for_timeout(300); assert not S()["alignment"]["FL"]["measured"]
    # the other way: a file from the recorder app
    await g.goto(U + "/#calibration"); await g.wait_for_timeout(400); await g.locator("summary").click(); await g.locator("input[type=file]").set_input_files(T/"phone.m4a"); await g.wait_for_function("t=>[...document.querySelectorAll('#setup h3')].some(e=>e.textContent===t)", arg=t("measure.proposal"), timeout=30000)
    p = S()["measure"]["proposal"]; assert abs(p["later"]["FL"] - .77) < .03 and p["polarity"]["RL"] == -1, p
    left = await g.evaluate("document.body.innerText.match(/\\b(ui|room|measure|speaker)\\.[a-z_.]+/)"); assert not left, left
    await cx.close(); print(name, "ok")

async def main():
    subprocess.run([R/"engine/pisurround-offline", "measure", "150", T/"m"], check=True); y = sr.record(np.fromfile(T/"m", "<f4").reshape(-1, 6), lead=2.5, tail=3, level=.35, drift_ppm=40, noise_db=-62, gains={"LFE": 4}, reversed_=("RL",), mode=(52, 9, 5)); (T/"mic.wav").write_bytes(sr.wav(y))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", T/"mic.wav", "-c:a", "aac", "-b:a", "64k", T/"phone.m4a"], check=True); er = []
    async with async_playwright() as p:
        FAKE = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", f"--use-file-for-fake-audio-capture={T/'mic.wav'}"]; b = await p.chromium.launch(args=FAKE)
        for a in () if "--measure" in sys.argv else (("phone-de", "de", 360, 740, True), ("phone-en", "en", 390, 844, True), ("desktop-de", "de", 1280, 900, False), ("desktop-en", "en", 1280, 900, False)): await geometry(b, *a, er)
        await b.close()
        for a in (("phone-de", "de", 360, 740), ("desktop-en", "en", 1280, 900)):          # a new browser each: the fake microphone stutters when it is opened again and again
            b = await p.chromium.launch(args=FAKE); await measuring(b, *a, er); await b.close()
    assert not er, er
ps = [subprocess.Popen([R/"engine/pisurroundd", "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", T/"e.sock"], env=env, stderr=subprocess.DEVNULL), subprocess.Popen(["python3", R/"control/pisurround_control.py"], env=env, stdout=subprocess.DEVNULL)]
try: time.sleep(2); asyncio.run(main()); print("All good, screenshots in", OUT)
finally: [q.terminate() for q in ps]
