"""An invented living room for the demo and the tests: speakers, walls, reverb, a phone as microphone. Needs numpy (the device doesn't have it).
  record(signal, room, ...) -> what the phone would have recorded, 48 kHz, mono"""
import numpy as np
FS, C = 48000, 343.0
CH = ["FL", "FR", "FC", "LFE", "RL", "RR"]
ROOM = {"width": 4.5, "depth": 4.0, "listener": [2.25, 2.6], "speakers": {"FL": [1.0, .4], "FR": [3.5, .4], "FC": [2.25, .35], "LFE": [.5, .4], "RL": [.8, 3.6], "RR": [3.7, 3.6]}}

def distances(room): return {c: float(np.hypot(x - room["listener"][0], y - room["listener"][1])) for c, (x, y) in room["speakers"].items()}

def _response(f, kind):
    """Small speaker, center with another crossover, or subwoofer. Minimum phase filters, as real ones roughly are."""
    s = 2j * np.pi * np.maximum(f, 1e-3)
    def hp(fc, q=.75): w = 2 * np.pi * fc; return s * s / (s * s + s * w / q + w * w)
    def lp(fc, q=.7): w = 2 * np.pi * fc; return w * w / (s * s + s * w / q + w * w)
    def bell(fc, g, q): w = 2 * np.pi * fc; a = 10 ** (g / 40); return (s * s + s * w * a / q + w * w) / (s * s + s * w / a / q + w * w)
    if kind == "sub": return hp(32) * lp(300)
    if kind == "center": return hp(95) * lp(17000) * bell(1500, 2, 1) * bell(5000, -2, 1.5)
    return hp(85) * lp(18000) * bell(900, 1.5, 1.2) * bell(3500, -2, 1)

def record(signal, room=ROOM, *, gains=None, reversed_=(), missing=(), sub_delay_ms=0.0, reflect=.45, rt=.35, reverb=.12, drift_ppm=0.0, noise_db=-75.0, level=1.0,
           agc=False, clip=None, lead=1.3, tail=.8, move=None, hum_db=None, mode=None, phone=True, seed=1, swap=None):
    """signal: samples x 6 channels as the engine plays them. noise_db: rms of the room noise relative to full scale.
    agc: the phone regulates its level. clip: overload at this level. move: (seconds, dx, dy) somebody shifts the phone. mode: (Hz, dB, Q) a room resonance."""
    rng = np.random.default_rng(seed); n = 1 << int(np.ceil(np.log2(len(signal) + 2 * FS))); m = 1 << 17; f = np.fft.rfftfreq(m, 1 / FS); gains = gains or {}
    w, d = room["width"], room["depth"]; height, ear = 2.5, 1.1
    tails = {c: rng.standard_normal(int(FS * rt * 1.5)) * np.exp(-6.9 * np.arange(int(FS * rt * 1.5)) / FS / rt) for c in CH}
    dry = [np.fft.rfft(signal[:, i], n) for i in range(6)]
    def heard(lx, ly):
        out = 0
        for i, c in enumerate(CH):
            if c in missing: continue
            src = swap.get(c, c) if swap else c
            x, y = room["speakers"][src]; sub = src == "LFE"
            direct = np.hypot(x - lx, y - ly); h = np.zeros(len(f), complex)
            for ix in (-1, 0, 1):
                for iy in (-1, 0, 1):
                    for iz in (-1, 0, 1):
                        order = abs(ix) + abs(iy) + abs(iz)
                        if order > 2: continue
                        px = {0: x, -1: -x, 1: 2 * w - x}[ix]; py = {0: y, -1: -y, 1: 2 * d - y}[iy]; pz = {0: ear, -1: -ear, 1: 2 * height - ear}[iz]
                        r = np.sqrt((px - lx) ** 2 + (py - ly) ** 2 + (pz - ear) ** 2) if order else direct
                        # carpets and curtains swallow the high notes
                        h += reflect ** order / max(r, .2) * np.exp(-2j * np.pi * f * r / C) / (1 + order * f / 9000)
            t = np.fft.rfft(tails[src], m); t *= reverb / np.sqrt(np.sum(tails[src] ** 2)) / (1 + f / 4000)
            h += t * np.exp(-2j * np.pi * f * (direct / C + .012))
            if sub: h *= np.exp(-2j * np.pi * f * sub_delay_ms / 1000)
            kind = "sub" if sub else "center" if src == "FC" else "satellite"
            h *= _response(f, kind) * 10 ** (gains.get(src, 0) / 20) * (-1 if src in reversed_ else 1)
            if mode: s = 1j * f / mode[0]; a = 10 ** (mode[1] / 40); h *= (1 + s * s + s * a / mode[2]) / (1 + s * s + s / a / mode[2])
            if phone: s = 1j * np.maximum(f, 1e-3) / 60; h *= s / (1 + s) / (1 + 1j * f / 15000)          # weak bass, dull top
            out = out + dry[i] * np.fft.rfft(np.fft.irfft(h, m), n)
        return np.fft.irfft(out, n)[:len(signal) + int(tail * FS)]
    lx, ly = room["listener"]; y = heard(lx, ly)
    if move: k = int(move[0] * FS); y[k:] = heard(lx + move[1], ly + move[2])[k:]
    y = np.concatenate([np.zeros(int(max(lead, 0) * FS)), y])[int(max(-lead, 0) * FS):] * level
    if drift_ppm:                                    # the phone's clock runs a little faster or slower
        t = np.arange(int(len(y) * (1 + drift_ppm * 1e-6)) - 4) / (1 + drift_ppm * 1e-6); i = np.clip(t.astype(int), 1, len(y) - 3); u = t - i
        y = y[i-1] * (-u * (u-1) * (u-2) / 6) + y[i] * ((u+1) * (u-1) * (u-2) / 2) + y[i+1] * (-(u+1) * u * (u-2) / 2) + y[i+2] * ((u+1) * u * (u-1) / 6)
    y = y + rng.standard_normal(len(y)) * 10 ** (noise_db / 20)
    if hum_db is not None: y += np.sin(2 * np.pi * 50 * np.arange(len(y)) / FS) * 10 ** (hum_db / 20)
    if agc:                                          # fast down, slow up, like the one in phones
        g, out, target = 1.0, np.empty_like(y), 10 ** (-20 / 20); B = 480
        for k in range(0, len(y), B):
            r = np.sqrt(np.mean(y[k:k+B] ** 2)) + 1e-9; want = min(30.0, target / r); g += (want - g) * (.3 if want < g else .01); out[k:k+B] = y[k:k+B] * g
        y = out
    if clip: y = np.clip(y, -clip, clip)
    return np.clip(y, -1, 1).astype("<f4")

def wav(y, rate=FS):
    import struct
    d = (np.asarray(y) * 32767).astype("<i2").tobytes()
    return b"RIFF" + struct.pack("<I4s4sIHHIIHH4sI", 36 + len(d), b"WAVE", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16, b"data", len(d)) + d
