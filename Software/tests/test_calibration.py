"""Measuring with the phone: the engine's real signal, played in an invented room, analysed by the real tool."""
import asyncio, json, os, re, socket, ssl, stat, subprocess, sys, time
from pathlib import Path
import pytest
R = Path(__file__).resolve().parent.parent; sys.path[:0] = [str(R/"control"), str(R/"demo")]; os.environ["PISURROUND_ANALYZE"] = str(R/"engine/pisurround-analyze")
np = pytest.importorskip("numpy")
import synthroom as sr
import calibration as cal
import measuring, i18n
import pisurround_control as pc
from aiohttp.test_utils import TestClient, TestServer
from test_control import engine, until
cal.TOOL = os.environ["PISURROUND_ANALYZE"]

@pytest.fixture(scope="module")
def signal(tmp_path_factory):
    made = {}
    def get(x=150):
        if x not in made: f = tmp_path_factory.mktemp("s")/"m"; subprocess.run([R/"engine/pisurround-offline", "measure", str(x), f], check=True); made[x] = np.fromfile(f, "<f4").reshape(-1, 6)
        return made[x]
    return get
def hear(signal, x=150, room=sr.ROOM, rate=48000, **k):
    y = sr.record(signal(x), room, **{"level": .35, **k})
    if rate != 48000: t = np.arange(int(len(y) * rate / 48000)) * 48000 / rate; y = np.interp(t, np.arange(len(y)), y)
    return cal.judge(asyncio.run(cal.analyze(sr.wav(y, rate), x)), x)
def result(signal, room=sr.ROOM, x=150, **k): return cal.propose([hear(signal, x, room, **k)], x, {"channel": "FL", "distance": sr.distances(room)["FL"]}, room)
def far_off(p, room=sr.ROOM): d = sr.distances(room); return max(abs(p["distances"][c] - d[c]) for c in cal.SATS)

ODD = {"width": 6.0, "depth": 5.0, "listener": [2.4, 3.1], "speakers": {"FL": [.9, .5], "FR": [4.7, .8], "FC": [2.6, .4], "LFE": [5.5, .5], "RL": [.4, 4.2], "RR": [4.9, 4.6]}}
@pytest.mark.parametrize("k", [{}, {"drift_ppm": 100}, {"drift_ppm": -100}, {"noise_db": -50}, {"reflect": .7, "reverb": .35, "rt": .6}, {"hum_db": -40}, {"rate": 44100}, {"room": ODD}, {"room": ODD, "drift_ppm": 60, "noise_db": -55, "reflect": .6}], ids=str)
def test_distances(signal, k):
    p = result(signal, **k); off = far_off(p, k.get("room", sr.ROOM)); print(f"largest error {off*100:.1f} cm"); assert off < .012
@pytest.mark.parametrize("x", [80, 120, 200, 0])
def test_other_crossovers(signal, x): p = result(signal, x=x); assert far_off(p) < .012 and all(p["polarity"][c] == 1 for c in cal.SATS)
def test_levels(signal):
    known = {"FR": -3, "RL": 4, "FC": -1.5, "LFE": 5}; a, b = result(signal), result(signal, gains=known, noise_db=-60)
    for c in cal.SATS: assert abs((b["gains"][c] - b["gains"]["FL"]) - (a["gains"][c] - a["gains"]["FL"]) + known.get(c, 0)) < .31, c
    assert abs((b["gains"]["LFE"] - b["gains"]["FL"]) - (a["gains"]["LFE"] - a["gains"]["FL"]) + 5) < .5 and max(b["gains"][c] for c in cal.SATS) == 0
@pytest.mark.parametrize("wrong", [("RR",), ("FC",), ("FL",), ("FR", "RL")])
def test_polarity(signal, wrong): p = result(signal, reversed_=wrong, noise_db=-60); assert {c for c in cal.SATS if p["polarity"][c] == -1} == set(wrong)
@pytest.mark.parametrize("k", [{}, {"sub_delay_ms": 3}, {"reversed_": ("LFE",)}, {"sub_delay_ms": 1.5, "reversed_": ("LFE",)}, {"reflect": .7, "reverb": .3}], ids=str)
@pytest.mark.parametrize("x", [80, 120, 150])
def test_subwoofer_adds_up(signal, x, k):
    """With the proposal, subwoofer and front add up at the crossover better than with the drawing alone."""
    j = hear(signal, x, **k); p = cal.propose([j], x, room=sr.ROOM); d = sr.distances(sr.ROOM); by_drawing = p["delays"]["FL"] + (d["FL"] - d["LFE"]) / .343
    plain, now = (cal._sub(j["xover"], p["delays"], p["polarity"], p["gains"], v)[3] for v in (by_drawing, p["delays"]["LFE"])); now *= p["polarity"]["LFE"] or 1
    print(f"{plain:.2f} -> {now:.2f}"); assert now > .4 and now >= plain
def test_booming_is_lowered_and_nothing_raised(signal):
    assert not any(result(signal)["filters"].values())
    f = result(signal, mode=(52, 9, 5))["filters"]; assert len(f["LFE"]) == 1 and abs(f["LFE"][0]["f"] - 52) < 4 and -6 <= f["LFE"][0]["g"] <= -3
    f = result(signal, mode=(210, 8, 5))["filters"]; assert any(abs(b["f"] - 210) < 12 for c in cal.SATS for b in f[c]) and all(-6 <= b["g"] < 0 for v in f.values() for b in v)
    assert not any(result(signal, mode=(60, -12, 4))["filters"].values()), "a dip stays a dip"

@pytest.mark.parametrize("why,k", [("agc", {"agc": True}), ("agc", {"agc": True, "noise_db": -55}), ("clipped", {"clip": .02}), ("clipped", {"clip": .03}), ("noisy", {"noise_db": -22}), ("quiet", {"level": .0005}), ("moved", {"move": (14, .2, .1)}),
    ("moved", {"move": (8, .5, 0)}), ("speaker", {"missing": ("RL",)}), ("speakers", {"missing": ("RL", "RR", "FC")}), ("short", {"tail": -6}), ("silent", {"level": 0, "noise_db": -120}), ("not_found", {"level": 0, "noise_db": -40})], ids=str)
def test_bad_recordings_are_rejected(signal, why, k):
    with pytest.raises(cal.Reject) as e: hear(signal, **k)
    assert e.value.code == "measure.bad." + why, e.value.code
    i18n.use("de"); t = e.value.text(); i18n.use("en"); assert "{" not in t and t != e.value.code
def test_late_start_silent_reference_and_missing_sub(signal):
    for k in ({"lead": -3}, {"missing": ("FL",)}):
        with pytest.raises(cal.Reject): hear(signal, **k)
    p = result(signal, missing=("LFE",)); assert p["gains"]["LFE"] is None and p["sure"]["LFE"]["gain"] == "none" and far_off(p) < .012
def test_swapped_speakers_are_noticed(signal): assert set(result(signal, room=ODD, swap={"FR": "RL", "RL": "FR"})["swapped"]) == {"FR", "RL"} and result(signal, room=ODD)["swapped"] is None
def test_several_places(signal):
    near = {**sr.ROOM, "listener": [2.5, 2.4]}; p = cal.propose([hear(signal), hear(signal, room=near, seed=3)], 150, room=sr.ROOM); one = result(signal)
    assert p["positions"] == 2 and p["delays"] == one["delays"]
def test_files_that_are_no_recordings():
    for d in (b"", b"RIFF" + b"\0" * 100, sr.wav(np.zeros(100))[:30], sr.wav(np.zeros(48000 * 30), 8000)):
        with pytest.raises(cal.Reject): asyncio.run(cal.analyze(d, 150))

def test_signal_protects_ears_and_speakers(signal):
    for x in (0, 80, 150):
        s = signal(x); lead = s[:int(1.99 * 48000)]; assert not lead.any() and abs(s).max() <= 10 ** (-12 / 20) + 1e-4
        for i, c in enumerate(["FL", "FR", "FC", "RL", "RR"]):
            p = np.abs(np.fft.rfft(s[int((2 + 2.8 * i) * 48000):int((4.8 + 2.8 * i) * 48000), pc.CH.index(c)])) ** 2; f = np.fft.rfftfreq(int((4.8 + 2.8 * i) * 48000) - int((2 + 2.8 * i) * 48000), 1 / 48000)
            assert p[f < 60].sum() < 1e-3 * p.sum(), (x, c)
        others = np.sort(np.abs(s), axis=1)[:, -2]; assert not others.any(), "one speaker at a time"

def test_engine_stops_when_the_connection_breaks(engine):
    async def go():
        a, b = pc.Engine(engine[0]), pc.Engine(engine[0])
        async def state(): return (await b.send("measure"))[0]
        async def sounding(): r = await state(); return r["channel"] and r
        async def silent(): return not (await state())["running"]
        for bad in ("measure start 0", "measure start -5", "measure start nan", "measure x", "corr FL 0 1 60 3 2", "corr FL 9 1 60 -3 2"): assert not (await a.send(bad))[0]["ok"], bad
        assert (await a.send("corr LFE 0 1 52 -6 3", "corroff 1", "corroff 0"))[2]["ok"]
        r = (await a.send("measure start -40"))[0]; assert r["ok"] and r["running"] and not (await b.send("measure start -40"))[0]["ok"]
        r = await until(sounding, 10); assert r and r["running"] and r["channel"] == "FL"
        a.w.close(); assert await until(silent, 2)
        await b.send("measure start -40"); await b.send("measure stop"); assert await until(silent, 2)
    asyncio.run(go())

def test_web(engine, tmp_path, signal, monkeypatch):
    async def go():
        with socket.socket() as s: s.bind(("", 0)); monkeypatch.setattr(measuring, "PORT", s.getsockname()[1])
        c = pc.Control(tmp_path/"c.json", engine[0]); m = c.measuring; before = json.dumps(c.cfg["room"]); drawn = pc.tuned(c.cfg)
        async with TestClient(TestServer(pc.make_app(c))) as cl:
            async def post(u, d=None, **k): r = await cl.post("/api/measure" + u, **(k or {"json": d or {}})); return r.status, (await r.json() if r.content_type == "application/json" else None)
            wav = {"headers": {"Content-Type": "audio/wav"}}
            assert (await post("/recording", data=sr.wav(np.zeros(2000)), **wav))[1]["code"] == "measure.bad.not_found"                     # nothing was played yet
            assert (await post("/recording", data=b"x", headers={"Content-Type": "text/plain"}))[0] == 415 and (await post("/recording", data=b"x", headers={"Content-Type": "audio/wav", "Origin": "http://evil.example"}))[0] == 403
            assert (await post("/apply"))[1]["code"] == "measure.error.nothing"
            for bad in (0, -10, "x", None, True): assert (await post("/play", {"level": bad}))[0] == 400, bad
            # the phone disappears in the middle: silence
            r = await cl.post("/api/measure/play", json={"level": -40}); await r.content.readline(); assert m.playing and (await post("/play", {"level": -40}))[1]["code"] == "measure.error.busy"
            assert (await cl.post("/api/test", json={"channel": "FL"})).status == 400
            r.close(); await asyncio.sleep(1); assert not m.playing and not (await c.engine.send("measure"))[0]["running"]
            r = await cl.post("/api/measure/play", json={"level": -40}); await r.content.readline(); await post("/stop"); assert b"measure.error.stopped" in await r.read()
            r = await cl.post("/api/measure/play", json={"level": -40}); assert json.loads((await r.read()).split(b"\n")[-2]) == {"done": True}
            assert (await post("/recording", data=sr.wav(sr.record(signal(), agc=True, level=.35)), **wav))[1]["code"] == "measure.bad.agc" and m.public()["problem"]["code"] == "measure.bad.agc"
            good = sr.wav(sr.record(signal(), level=.35, reversed_=("RR",), mode=(52, 9, 5))); t = time.monotonic(); job = asyncio.create_task(post("/recording", data=good, **wav)); await asyncio.sleep(.1)
            t0 = time.monotonic(); assert (await cl.get("/api/state")).status == 200 and time.monotonic() - t0 < .15; assert (await job)[0] == 200; print(f"analysis {time.monotonic()-t:.2f} s")
            p = m.public()["proposal"]; assert p["distances"] is None and p["polarity"]["RR"] == -1 and c.cfg["calibration"] is None and pc.tuned(c.cfg) == drawn
            assert (await post("/reference", {"channel": "FL", "distance": .3}))[0] == 400 and (await post("/reference", {"channel": "FL", "distance": 2.53}))[0] == 200
            assert (await post("/apply"))[0] == 200; a = pc.tuned(c.cfg); assert a["RR"]["polarity"] == -1 and a["LFE"]["filters"] and abs(a["RL"]["distance"] - 1.76) < .02 and json.dumps(c.cfg["room"]) == before
            assert all(x["ok"] for x in await c.engine.send(*c.commands())) and "corroff 0" in c.commands() and "polarity RR -1" in c.commands()
            await c.set_compare(True, "room"); assert "corroff 1" in c.commands() and "polarity RR 1" in c.commands() and "eqoff 0" in c.commands() and "polarity RR -1" in c.commands(start=True); await c.set_compare(False)
            await c.patch({"calibration": {"on": False}}); assert {k: v["delay"] for k, v in pc.tuned(c.cfg).items()} == {k: v["delay"] for k, v in drawn.items()}; await c.patch({"calibration": {"on": True}})
            for bad in ({"on": 1}, {"x": True}, 5, {"delays": {}}):
                with pytest.raises((ValueError, TypeError)): await c.patch({"calibration": bad})
            c.write(); d = pc.Control(tmp_path/"c.json", engine[0]); assert d.cfg["calibration"] == c.cfg["calibration"]
            f = json.loads((tmp_path/"c.json").read_text()); f["calibration"]["delays"]["FL"] = "x"; (tmp_path/"d.json").write_text(json.dumps(f)); assert pc.Control(tmp_path/"d.json", engine[0]).cfg["calibration"] is None
            # https page: only while measuring, only measuring
            s, a = await post("/open", {"wizard": False}); assert s == 200 and re.fullmatch(r"https://127\.0\.0\.1:\d+/", a["url"])
            tls = tmp_path/"tls"; assert stat.S_IMODE((tls/"key.pem").stat().st_mode) == 0o600 and stat.S_IMODE(tls.stat().st_mode) == 0o700
            x = subprocess.run(["openssl", "x509", "-in", tls/"cert.pem", "-noout", "-text"], capture_output=True, text=True).stdout; assert "CA:FALSE" in x and "TLS Web Server Authentication" in x and "DNS:pisurround.local" in x
            for path, want in (("", 200), ("measure.js", 200), ("api/measure", 200), ("lang/de.json", 200), ("api/state", 404), ("api/set", 404), ("ws", 404), ("room.js", 404)):
                assert (await cl.session.get(a["url"] + path, ssl=False)).status == want, path
            assert (await cl.session.post(a["url"] + "api/measure/apply", json={}, ssl=False)).status == 404
            await post("/undo"); assert c.cfg["calibration"] is None and pc.tuned(c.cfg) == drawn; await m.close()
            with pytest.raises(OSError): await cl.session.get(a["url"], ssl=False)
            assert not [f for f in tmp_path.rglob("*") if f.is_file() and f.stat().st_size > 100_000], "the recording must not be stored"
    asyncio.run(go())
