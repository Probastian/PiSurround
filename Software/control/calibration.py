"""Measuring the room with a phone: judges what pisurround-analyze found in a recording and turns it into settings.
Plain Python on purpose, the device has no numpy. The recording itself is never written to the card.

One microphone position only shows differences: who arrives later, who is louder. That is all the delays need.
Distances in metres need one distance that somebody measured. Phone microphones are not calibrated, so there is no
"flat" target curve; only narrow peaks are lowered, never raised."""
import asyncio, cmath, json, math, os, struct, time
from i18n import Err, t

CH = ["FL", "FR", "FC", "LFE", "RL", "RR"]                       # order in the engine
SATS = ["FL", "FR", "FC", "RL", "RR"]
SOUND = 343.0
NCORR = 4                                                        # filters per speaker, as in dsp.h
LEVELS = (-50, -16)                                              # allowed loudness of the measuring signal, dB below full scale
MAX_POSITIONS = 5
MAX_UPLOAD = 9_000_000                                           # 75 s, 16 bit mono, plus reserve
TOOL = os.environ.get("PISURROUND_ANALYZE", "pisurround-analyze")

class Reject(Err):
    """A recording that can't be used. The text says what to do about it."""
    def text(self): return t(self.code, **{**self.p, **({"name": t("speaker." + self.p["name"])} if "name" in self.p else {})})
def reject(why, **p): return Reject(f"measure.bad.{why}", **p)

def samples(data):
    """WAV with 16 bit mono -> (rate, samples as bytes). The web page converts everything else before it sends."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE": raise reject("file")
    pos, rate = 12, None
    while pos + 8 <= len(data):
        name, n = data[pos:pos+4], struct.unpack("<I", data[pos+4:pos+8])[0]; body = pos + 8
        if name == b"fmt " and n >= 16:
            form, ch, rate, _, _, bits = struct.unpack("<HHIIHH", data[body:body+16])
            if form != 1 or ch != 1 or bits != 16: raise reject("file")
        elif name == b"data":
            if not rate: raise reject("file")
            return rate, data[body:min(body + n, len(data)) & ~1]
        pos = body + n + (n & 1)
    raise reject("file")

async def analyze(data, xover):
    """Runs the measuring tool as a process of its own with low priority, so music and control never wait for it."""
    rate, pcm = samples(data)
    if not 44000 <= rate <= 48100: raise reject("rate")
    p = await asyncio.create_subprocess_exec("nice", "-n", "10", TOOL, str(rate), str(xover), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    try: out, _ = await asyncio.wait_for(p.communicate(pcm), 90)
    except asyncio.TimeoutError: raise reject("failed")
    finally:
        if p.returncode is None: p.kill(); await p.wait()
    if p.returncode: raise reject("failed")
    return json.loads(out)

def _mean(v): return sum(v) / len(v)
def _median(v): v = sorted(v); n = len(v); return (v[n//2] + v[(n-1)//2]) / 2
def _freq(b): return 25 * 2 ** ((b + .5) / 8)                    # center of a band, as in analyze.c
def _level(bands, lo, hi):
    v = [x for b, x in enumerate(bands) if x is not None and lo <= _freq(b) <= hi]
    return _mean(v) if v else None

def _uncross(bands, xover, sub):
    """The crossover filter is known, so it is taken out: what is left are speaker, room and microphone."""
    if not xover: return bands
    return [None if x is None or sub and _freq(b) > xover * 1.5 else x + 20 * math.log10(1 + ((_freq(b) / xover) if sub else (xover / _freq(b))) ** 4) for b, x in enumerate(bands)]

def judge(raw, xover, processed=False):
    """Raises Reject if the recording is unusable, otherwise returns the values of this position.
    processed: the phone says that it processes the sound although it was asked not to."""
    if e := raw.get("error"): raise reject({"rate": "rate", "short": "short", "silent": "silent"}.get(e, "not_found"))
    slots = raw["slots"]; first, last = slots[0], slots[6]; names = dict(enumerate(CH))
    def weak(s): return s["snr_db"] < 14 or s["room_snr_db"] < 7
    if weak(first): raise reject("quiet" if first["level_db"] < -50 else "noisy")
    silent = [names[s["ch"]] for s in slots[1:5] if weak(s)]
    if len(silent) > 1: raise reject("speakers")
    if silent: raise reject("speaker", name=silent[0])
    if last["room_snr_db"] < 5: raise reject("noisy")
    if raw["flat"] > 40 or max(s["overtones_db"] if s["room_snr_db"] > 15 else -99 for s in slots[:5]) > -20: raise reject("clipped")
    # The last sweep is played 6 dB quieter, which is already taken out here. A phone that regulates its level hides that.
    louder = _level(last["bands"], 500, 6000) - _level(first["bands"], 500, 6000); limit = .93 if last["snr_db"] > 30 else .8
    if abs(raw["drift_ppm"]) > 400 or raw["similar"] < limit - .2: raise reject("moved")
    if abs(louder) > 1.2: raise reject("agc")
    if raw["similar"] < limit: raise reject("moved")
    at = {names[s["ch"]]: s["at_ms"] for s in slots[:5]}
    if max(at.values()) - min(at.values()) > 40: raise reject("not_found")
    return {"at": at, "bands": {names[s["ch"]]: _uncross(s["bands"], xover, s["ch"] == 3) for s in slots[:6]}, "snr": {names[s["ch"]]: s.get("snr_db", s["room_snr_db"]) for s in slots[:6]},
            "sign": {names[s["ch"]]: (s["same"], s["reversed"]) for s in slots[:5]}, "xover": {names[s["ch"]]: s["xover"] for s in slots[:6] if "xover" in s},
            "drift": raw["drift_ppm"], "noise": raw["noise_db"], "level": first["level_db"], "processed": bool(processed)}

def _polarity(sign):
    """+1, -1 or None (can't tell) per speaker. All are compared with front left; if most others are reversed, front left is the odd one."""
    v = {}
    for c in SATS[1:]:
        same, rev = sign[c]; v[c] = 0 if max(same, rev) < .6 or abs(same - rev) < .15 else 1 if same > rev else -1
    v["FL"] = 1; sure = [c for c in SATS if v[c]]
    if len(sure) >= 4 and sum(v[c] for c in sure) < 0: v = {c: -x for c, x in v.items()}
    elif len(sure) < 3 or sum(v.values()) == 0: return {c: None for c in SATS}
    return {c: x or None for c, x in v.items()}

def _sub(x, delays, sign, gains, expected):
    """Delay and polarity of the subwoofer at which it adds up best with the front speakers around the crossover.
    x: complex response per speaker around the crossover. delays: what the front speakers will wait, ms.
    expected: delay according to the drawing. Low notes repeat every few milliseconds, so of several good fits the nearest one is meant.
    -> (delay, polarity, how well they add up 0..1, the same for the expected delay, how sure the polarity is)"""
    f = [p[0] for p in x["LFE"]]; sub = [complex(p[1], p[2]) for p in x["LFE"]]
    front = [sum(complex(x[c][i][1], x[c][i][2]) * 10 ** (gains[c] / 20) * (sign[c] or 1) * cmath.exp(-2j * math.pi * q * delays[c] / 1000) for c in ("FL", "FR")) for i, q in enumerate(f)]
    ns, nf = (math.sqrt(sum(abs(v) ** 2 for v in q)) or 1 for q in (sub, front))
    # what counts is where both are about equally loud, there they can cancel each other out
    cross = [a * b.conjugate() / (abs(a) * abs(b) + 1e-20) * min(abs(a) / nf, abs(b) / ns) for a, b in zip(front, sub)]; total = sum(abs(c) for c in cross) or 1
    def fit(d): return sum((c * cmath.exp(2j * math.pi * q * d / 1000)).real for q, c in zip(f, cross)) / total
    reach = 1000 / _median(f); grid = [expected + reach * i / 60 for i in range(-60, 61)]; v = [fit(d) for d in grid]
    def score(i, pol): return pol * v[i] - .35 * abs(grid[i] - expected) / reach
    def best(pol): return max(range(len(grid)), key=lambda i: score(i, pol))
    p, n = best(1), best(-1); margin = score(n, -1) - score(p, 1); pol = -1 if margin > .12 else 1; i = p if pol > 0 else n
    d = max((grid[i] + reach * j / 600 for j in range(-10, 11)), key=lambda d: pol * fit(d))
    return d, pol, pol * fit(d), fit(expected), abs(margin)

def _peaks(bands, lo, hi, n):
    """Narrow peaks between lo and hi as cuts. Compared with the surroundings, so the microphone's own curve doesn't matter much."""
    v = list(bands); out = []
    usual = _median([x for b, x in enumerate(v) if x is not None and lo * .8 <= _freq(b) <= hi * 1.3] or [0])       # the edge of a dip is no peak
    def near(b, a, z): return [v[j] for j in range(max(0, b - z), min(len(v), b + z + 1)) if v[j] is not None and abs(j - b) >= a]
    for _ in range(n):
        best = None
        for b, x in enumerate(v):
            if x is None or not lo <= _freq(b) <= hi or any(abs(math.log2(_freq(b) / o["f"])) < .4 for o in out): continue
            below, above = ([v[j] for j in r if 0 <= j < len(v) and v[j] is not None] for r in (range(b - 10, b - 3), range(b + 4, b + 11)))
            if len(below) < 3 or len(above) < 3: continue             # at the edge nobody knows what is a peak
            base = (_mean(below) + _mean(above)) / 2; over = _mean(near(b, 0, 1)) - max(base, _mean(below), _mean(above), usual)
            if best is None or over > best[0]: best = over, b, base
        if not best or best[0] < 4: break
        over, b, base = best; top = max(near(b, 0, 1)); l = r = b
        while l > 0 and v[l-1] is not None and v[l-1] > (top + base) / 2: l -= 1
        while r < len(v) - 1 and v[r+1] is not None and v[r+1] > (top + base) / 2: r += 1
        width = (r - l + 1) / 8; q = max(1.4, min(8.0, 2 ** (width / 2) / (2 ** width - 1))); g = -min(6.0, round((top - base) * .7 * 2) / 2)
        w = {j: 10 ** ((v[j] - top) / 5) for j in range(l, r + 1)}; f = 25 * 2 ** ((sum(j * x for j, x in w.items()) / sum(w.values()) + .5) / 8); out.append({"f": round(f, 1), "g": g, "q": round(q, 2)})
        for j, x in enumerate(v):                                # take out what the filter does and look again
            if x is not None: e = _freq(j) / f; v[j] = x + g / (1 + (q * (e - 1 / e)) ** 2)
    return out

def _compare_drawing(at, room):
    """Does the drawing fit? -> (largest difference in m, pair of speakers that is probably swapped or None)"""
    if not room: return 0, None
    lx, ly = room["listener"]; d = {c: math.hypot(room["speakers"][c][0] - lx, room["speakers"][c][1] - ly) for c in SATS}; m = {c: t * SOUND / 1000 for c, t in at.items()}
    def off(d): o = _median([m[c] - d[c] for c in SATS]); return max(abs(m[c] - d[c] - o) for c in SATS)
    now = off(d); best = min(((off({**d, a: d[b], b: d[a]}), a, b) for i, a in enumerate(SATS) for b in SATS[i+1:]))
    return round(now, 2), [best[1], best[2]] if now > .5 and best[0] < now * .4 else None

def propose(places, xover, reference=None, room=None):
    """places: results of judge(), the first one is the seat. room: the drawing. reference: {"channel", "distance"} with one distance somebody measured."""
    seat = places[0]; at = seat["at"]; late = max(at.values()); delays = {c: late - t for c, t in at.items()}
    polarity = _polarity(seat["sign"]); lo = max(400, xover * 2); sure = {c: {} for c in CH}
    level = {c: 10 * math.log10(_mean([10 ** (_level(p["bands"][c], lo, 6000) / 10) for p in places])) for c in SATS}
    quiet = min(level.values()); gains = {c: max(-12.0, quiet - v) for c, v in level.items()}
    agc = any(p["processed"] for p in places)
    for c in SATS:
        s = seat["snr"][c]; sure[c] = {"delay": "good" if s > 26 else "fair", "gain": "fair" if agc or s < 26 or level[c] - quiet > 9 else "good", "polarity": "good" if polarity[c] else "none"}
    # Without a clear result for the subwoofer, the drawing decides about its delay
    expected = delays["FL"]
    if room: far = {c: math.hypot(room["speakers"][c][0] - room["listener"][0], room["speakers"][c][1] - room["listener"][1]) for c in ("FL", "LFE")}; expected += (far["FL"] - far["LFE"]) / SOUND * 1000
    sub = {"delay": expected, "gain": None, "polarity": None}; sure["LFE"] = {"delay": "none", "gain": "none", "polarity": "none"}
    heard = seat["snr"]["LFE"] > 12
    if heard and xover > 0 and "LFE" in seat["xover"]:
        d, pol, fit, plain, margin = _sub(seat["xover"], delays, polarity, gains, expected)
        if fit > .3 and fit > plain + .05: sub.update(delay=d, polarity=pol); sure["LFE"].update(delay="fair", polarity="fair" if pol < 0 or margin > .12 and fit > .5 else "none")
        elif plain > .3: sure["LFE"]["delay"] = "fair"
        below = [_level(p["bands"]["LFE"], xover / 2, xover) for p in places]; above = [_mean([_level(p["bands"][c], xover, xover * 2.5) + gains[c] for c in ("FL", "FR")]) for p in places]
        sub["gain"] = max(-12.0, min(6.0, _mean(above) - _mean(below))); sure["LFE"]["gain"] = "fair"
    # Delays start at 0 for whoever arrives last; if that is the subwoofer, all others wait for it
    shift = -min(0, sub["delay"]); sub["delay"] += shift; delays = {c: v + shift for c, v in delays.items()}
    filters = {c: [] for c in CH}
    def smooth(c): return [None if any(p["bands"][c][b] is None for p in places) else 10 * math.log10(_mean([10 ** (p["bands"][c][b] / 10) for p in places])) for b in range(len(seat["bands"][c]))]
    for c in SATS: filters[c] = _peaks(smooth(c), max(90, xover), 300, 2)
    if heard: filters["LFE"] = _peaks(smooth("LFE"), 35, min(200, xover * 1.1 if xover else 200), 3)
    r = {"delays": {**{c: round(v, 2) for c, v in delays.items()}, "LFE": round(sub["delay"], 2)},
         "gains": {**{c: round(v, 1) for c, v in gains.items()}, "LFE": None if sub["gain"] is None else round(sub["gain"], 1)},
         "polarity": {**polarity, "LFE": sub["polarity"]}, "filters": filters, "sure": sure, "crossover": xover, "positions": len(places),
         "later": {c: round((t - min(at.values())) * SOUND / 1000, 2) for c, t in at.items()}, "distances": None, "reference": None}
    r["drawing"], r["swapped"] = _compare_drawing(at, room)
    if reference:
        c, m = reference["channel"], reference["distance"]; d = {k: m + (t - at[c]) * SOUND / 1000 for k, t in at.items()}
        if min(d.values()) < .2: raise Err("measure.error.reference")
        r["distances"] = {k: round(v, 2) for k, v in d.items()}; r["reference"] = {"channel": c, "distance": m}
    return r

def check(c):
    """The stored result, also when it comes from an edited file."""
    def n(v, lo, hi): return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi
    if not isinstance(c, dict) or not all(isinstance(c.get(k), bool) for k in ("on", "filters_on")): return False
    if any(not isinstance(c.get(k), dict) or set(c[k]) != set(CH) for k in ("delays", "gains", "polarity", "filters")): return False
    return all(n(c["delays"][k], 0, 99) for k in CH) and all(c["gains"][k] is None or n(c["gains"][k], -12, 6) for k in CH) \
        and all(c["polarity"][k] in (None, 1, -1) and not isinstance(c["polarity"][k], bool) for k in CH) \
        and all(isinstance(c["filters"][k], list) and len(c["filters"][k]) <= NCORR and all(set(b) == {"f", "g", "q"} and n(b["f"], 20, 1000) and n(b["g"], -12, 0) and n(b["q"], .3, 12) for b in c["filters"][k]) for k in CH) \
        and all(c["gains"][k] is not None for k in SATS)
