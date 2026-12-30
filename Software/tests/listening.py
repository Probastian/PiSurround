"""Test material and measurements for the sound profiles: what a profile makes of speech, music and films, as numbers.
python3 tests/listening.py   prints them for every profile (engine built before)."""
import os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "control"))
import pisurround_control as pc
FS, SEC, CH = 48000, 12, pc.CH
FL, FR, FC, LFE, RL, RR = range(6)
ENGINE = Path(__file__).resolve().parent.parent / "engine" / "pisurround-offline"
N = FS * SEC; T = np.arange(N) / FS; F = np.fft.rfftfreq(N, 1 / FS)

def shape(x, h): return np.fft.irfft(np.fft.rfft(x, axis=0) * (h if x.ndim == 1 else h[:, None]), N, axis=0)
def noise(seed, tilt=-.5, lo=30, hi=16000):
    h = np.where(F > 0, np.maximum(F, 1) ** tilt, 0) / np.sqrt((1 + (lo / np.maximum(F, 1)) ** 4) * (1 + (F / hi) ** 4)); return unit(shape(np.random.default_rng(seed).standard_normal(N), h))
def unit(x): return x / np.sqrt(np.mean(x ** 2))
def db(x): return 10 ** (x / 20)
def hits(times, attack, decay):
    e = np.zeros(N)
    for t in times: d = T - t; e = np.maximum(e, np.where(d >= 0, (1 - np.exp(-np.maximum(d, 0) / attack)) * np.exp(-np.maximum(d, 0) / decay), 0))
    return e
def speech():
    """A deep voice: harmonics with formants, four syllables a second, hissing consonants, a pause of one second after every three."""
    f0 = 110 * (1 + .08 * np.sin(2 * np.pi * .7 * T)); ph = 2 * np.pi * np.cumsum(f0) / FS; v = sum(np.sin(k * ph) / k for k in range(1, 40))
    v = shape(v, .25 + sum(a * np.exp(-((F - f) / w) ** 2) for f, w, a in ((130, 60, .8), (500, 200, 1), (1500, 300, .7), (2600, 500, .5))))
    syl = np.clip(np.sin(2 * np.pi * 4 * T), 0, 1) ** .7 * (.7 + .3 * np.sin(2 * np.pi * .9 * T)); s = noise(3, 0, 4000, 9000) * np.clip(-np.sin(2 * np.pi * 4 * T), 0, 1) ** 4
    return unit((unit(v) * syl + .12 * s) * (T % 4 < 3))
def tv(level=-25):
    """A film in stereo: voice in the middle, quiet ambience, three loud effects. Level of the voice in dBFS."""
    boom = hits((3.2, 7.1, 10.5), .004, .5); amb = [noise(k, -.5) * db(-22) for k in (10, 11)]; fx = [unit(noise(k, -1, 25) + .5 * noise(12, -1, 25)) * boom * db(9) for k in (13, 14)]
    x = np.zeros((N, 6)); x[:, FL], x[:, FR] = speech() * db(-3) + amb[0] + fx[0], speech() * db(-3) + amb[1] + fx[1]; return np.clip(x * db(level), -1, 1).astype("f4"), 0
def film(level=-27):
    """The same in 5.1: voice in the center, effects from everywhere and in the bass channel."""
    boom = hits((3.2, 7.1, 10.5), .004, .5); x = np.stack([noise(20 + c, -.5) * db(-20) + noise(30 + c, -.8, 25) * boom * db(12) for c in range(6)], 1); x[:, FC] += speech()
    x[:, LFE] = unit(noise(40, -1, 25, 90)) * boom * db(12); x[:, (RL, RR)] *= db(-3); return np.clip(x * db(level), -1, 1).astype("f4"), 1
def music(level=-14):
    """Pop: kick, bass, chords spread in stereo, voice in the middle, cymbals. As loud as streaming services play."""
    kick = hits(np.arange(0, SEC, .5), .002, .12) * np.sin(2 * np.pi * 55 * T); bass = sum(np.sin(2 * np.pi * k * 82 * T + k) / k ** 1.5 for k in (1, 2, 3, 4)) * hits(np.arange(.25, SEC, .5), .01, .3)
    pad = [sum(np.sin(2 * np.pi * f * k * T + p * k * f) / k for f in (220, 277, 330, 440) for k in (1, 2, 3, 4, 5)) for p in (.013, .031)]; hat = [noise(k, 0, 3000) * hits(np.arange(.25, SEC, .25), .001, .04) for k in (50, 51)]
    m = unit(kick) * .6 + unit(bass) * .5 + speech() * .6; return stereo(*(m + unit(pad[i]) * .55 + unit(hat[i]) * .3 for i in (0, 1)), level)
def pink(level=-20): c = noise(60); return stereo(noise(61) + c, noise(62) + c, level)
def stereo(l, r, level):
    """`level` is the RMS of both channels together, like loudness figures are."""
    x = np.zeros((N, 6)); x[:, FL], x[:, FR] = l, r; x *= db(level) / np.sqrt(np.mean((x ** 2).sum(1))); return np.clip(x, -1, 1).astype("f4"), 0
MATERIAL = {"tv": tv, "film": film, "music": music, "pink": pink}

def render(profile, material, volume=-30, engine=ENGINE):
    """What a profile (dict) sends to the speakers: samples x 6, and per 128 samples the gains of night mode, of its bass and of the limiter."""
    x, multi = material; c = {**pc.DEFAULT, "profile": "x", "profiles": {"x": profile}, "room": {**pc.DEFAULT["room"], "level_compensation": False}, "volume": 100, "max_db": volume}
    with tempfile.TemporaryDirectory() as d:
        i, o, t = (os.path.join(d, k) for k in "iot"); x.tofile(i); subprocess.run([engine, "render", i, o, str(multi), t], input="\n".join(commands(c)), text=True, check=True)
        return np.fromfile(o, "f4").reshape(-1, 6), np.fromfile(t, "f4").reshape(-1, 3)
def commands(cfg):
    class C: compare = bypass = False; select = type("S", (), {"command": staticmethod(lambda start: "tv")})
    C.cfg = cfg; return pc.Control.commands(C)

W = F ** 3 * 12194 ** 2 / ((F ** 2 + 20.6 ** 2) * np.sqrt(F ** 2 + 158.5 ** 2) * (F ** 2 + 12194 ** 2)) * db(.17)       # hearing at living room volume: B-weighting, deep bass counts less
def loudness(y, only=range(6)):
    """All speakers together in blocks of 0.4 s, without the quiet ones."""
    p = (shape(y[:, list(only)].astype(float), W) ** 2).sum(1)[:N // 19200 * 19200].reshape(-1, 19200).mean(1) + 1e-15; p = p[p > p.mean() / 10]; return 10 * np.log10(p.mean())
def level(y, *ch): return 10 * np.log10((y[:, list(ch)].astype(float) ** 2).sum(1).mean() + 1e-15)
def band(y, lo, hi):
    p = (np.abs(np.fft.rfft(y.astype(float), axis=0)) ** 2).sum(1); return 10 * np.log10(p[(F >= lo) & (F < hi)].sum() / N / N * 2 + 1e-15)
def spread(y):
    """Loud passages against quiet ones, short term: 95th minus 25th percentile of 0.4 s blocks, in dB."""
    p = 10 * np.log10((shape(y.astype(float), W) ** 2).sum(1).reshape(-1, 19200).mean(1) + 1e-15); return np.percentile(p, 95) - np.percentile(p, 25)
def report(profiles, engine=ENGINE, volume=-30):
    for m, f in MATERIAL.items():
        x = f(); print(f"\n{m:6} at {volume} dB   loud  front  rear centre | <80  80-150 150-500 .5-2k 2-6k >6k | spread  night min/max  move dB/s  bass  limiter")
        for k, p in profiles.items():
            y, t = render(p, x, volume, engine); y = y / db(volume); b = [band(y, *r) for r in ((20, 80), (80, 150), (150, 500), (500, 2000), (2000, 6000), (6000, 16000))]; g = t[200:, 0]
            print(f"  {k:18} {loudness(y):6.1f} {level(y, FL, FR):6.1f} {level(y, RL, RR):6.1f} {level(y, FC):6.1f} |", *(f"{v:6.1f}" for v in b), f"| {spread(y):5.1f}  {g.min():6.1f} {g.max():5.1f} {np.abs(np.diff(g)).sum() / (len(g) * 128 / FS):8.1f} {t[:, 1].min():8.1f} {t[:, 2].min():6.1f}")
if __name__ == "__main__": report(pc.DEFAULT["profiles"], volume=float(sys.argv[1]) if len(sys.argv) > 1 else -30)
