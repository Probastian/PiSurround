"""Checks decoder, switching, clock matching and DSP with real Dolby/DTS streams made by ffmpeg."""
import json, socket, time, subprocess, os
import numpy as np, pytest
HERE = os.path.dirname(__file__); BIN = os.path.join(HERE, "..", "engine", "pisurround-offline")
FREQ = {"FL": 400, "FR": 600, "FC": 900, "LFE": 60, "RL": 1300, "RR": 1700}
SR = 48000

def sines(sec, amp=.25):
    t = np.arange(int(sec*SR))/SR
    return np.stack([amp*np.sin(2*np.pi*f*t) for f in FREQ.values()], 1).astype("<f4")

@pytest.fixture(scope="session")
def streams(tmp_path_factory):
    d = tmp_path_factory.mktemp("s"); (d/"six.f32").write_bytes(sines(20).tobytes()); out = {}
    for name, enc in {"ac3": ["-c:a", "ac3", "-b:a", "640k"], "dts": ["-c:a", "dca", "-strict", "-2", "-b:a", "1411200"]}.items():
        subprocess.run(["ffmpeg","-y","-v","error","-f","f32le","-ar","48000","-ch_layout","5.1(side)" if name=="dts" else "5.1","-i",d/"six.f32",*enc,"-f","spdif",d/f"{name}.raw"], check=True)
        out[name] = np.fromfile(d/f"{name}.raw", "<i2")
    return out

def run(tmp_path, mode, data, *args):
    i, o = tmp_path/"i.raw", tmp_path/"o.f32"; data.astype("<i2").tofile(i)
    r = subprocess.run([BIN, mode, i, o, *map(str, args)], capture_output=True, text=True, check=True)
    x = np.fromfile(o, "<f4").reshape(-1, 6); stats = dict(p.split("=") for p in r.stderr.strip().splitlines()[-1].split())
    return x, stats, r.stderr

def freq(x):
    s = np.abs(np.fft.rfft(x*np.hanning(len(x)))); return np.argmax(s)*SR/len(x), 20*np.log10(max(np.max(s)*4/len(x), 1e-9))

def pcm(sec, f=440, amp=.3):
    t = np.arange(int(sec*SR))/SR; s = (amp*32767*np.sin(2*np.pi*f*t)).astype("<i2"); return np.repeat(s, 2)

@pytest.mark.parametrize("codec", ["ac3", "dts"])
def test_channels_in_right_place(tmp_path, streams, codec):
    x, st, _ = run(tmp_path, "decode", streams[codec])
    assert int(st["bursts"]) > 500 and int(st["errors"]) == 0
    for c, f in enumerate(FREQ.values()):
        got, lvl = freq(x[SR:3*SR, c]); assert abs(got-f) < 2, (c, got); # ffmpeg's experimental DTS encoder attenuates the LFE itself: 3 dB on x86, 10 dB on ARM. The decoder built for the Pi gives the same levels as the one on x86
        assert abs(lvl-20*np.log10(.25)) < (12 if codec == "dts" and c == 3 else 1), (c, lvl)

def test_pcm_bit_exact(tmp_path):
    p = pcm(2); x, _, _ = run(tmp_path, "decode", p); v = np.round(x[:, 0]*32768).astype(int)
    assert len(v) > 1.7*SR and np.array_equal(v, p[::2][-len(v):])

@pytest.mark.parametrize("codec", ["ac3", "dts"])
def test_bitstream_never_audible(tmp_path, streams, codec):
    """PCM -> Dolby -> PCM, also joining in the middle of a block: no noise bursts."""
    raw = streams[codec]
    for cut in (0, 2*777, 2*1500):
        data = np.concatenate([pcm(1, amp=.1), raw[cut:cut+4*SR*2], pcm(1, amp=.1)])
        x, st, log = run(tmp_path, "decode", data)
        # If the start of the block is missing, up to 2.7 ms may pass before detection; otherwise nothing at all
        loud = int((np.abs(x[:, :2]).max(1) > .32).sum()); assert loud <= (0 if cut == 0 else 128), (cut, loud, log)
        assert int(st["bursts"]) > 100

def test_start_inside_burst(tmp_path, streams):
    x, _, _ = run(tmp_path, "decode", streams["ac3"][2*300:2*SR*4]); assert np.abs(x).max() < .32

@pytest.mark.parametrize("gain", [.7, .25, .1])
def test_corrupted_stream_stays_quiet(tmp_path, streams, gain):
    """The card changes the level: no preamble left to detect. It must stay silent then."""
    x, _, log = run(tmp_path, "decode", (streams["ac3"][:2*SR*6]*gain).astype("<i2"))
    assert "suspect" in log and len(x) < SR*.05, (len(x), log)

@pytest.mark.parametrize("ppm", [-300, 0, 300])
@pytest.mark.parametrize("kind", ["pcm", "ac3"])
def test_clock_drift(tmp_path, streams, kind, ppm):
    data = np.tile(pcm(1, 1000), 180) if kind == "pcm" else np.tile(streams["ac3"][:2*1536*600], 9)
    x, st, _ = run(tmp_path, "full", data, ppm)
    assert int(st["underruns"]) == 0 and int(st["drops"]) == 0, st
    assert abs(float(st["ratio_ppm"])+ppm) < 140, st  # the block rate makes the reading drift slowly around the target (inaudible)

def test_real_audio_is_not_muted(tmp_path):
    """Loud, bright material (pink noise, uncorrelated) must not trip the guard."""
    rng = np.random.default_rng(1); f = np.fft.rfftfreq(SR*20, 1/SR); f[0] = 1
    ch = [np.fft.irfft(np.fft.rfft(rng.standard_normal(SR*20))/np.sqrt(f)) for _ in "LR"]
    p = np.stack([c/np.abs(c).max() for c in ch], 1); p = np.clip(p*3, -1, 1)
    x, _, log = run(tmp_path, "decode", (p*32767).astype("<i2").ravel()); assert len(x) > 19.7*SR and "suspect" not in log, log

def test_latency(tmp_path, streams):
    # PCM: click after 1 s
    p = pcm(2, amp=.001); p[2*SR:2*SR+2] = 20000
    x, _, _ = run(tmp_path, "full", p, 0, 0); ms = (np.argmax(np.abs(x[:, 0]))-SR)/48
    print("PCM internal", ms); assert ms < 9
    # Dolby: start of the burst until sound
    six = np.zeros((SR*2, 6), "<f4"); k = 1536*20; six[k:k+200] = .5
    (tmp_path/"c.f32").write_bytes(six.tobytes())
    subprocess.run(["ffmpeg","-y","-v","error","-f","f32le","-ar","48000","-ch_layout","5.1","-i",tmp_path/"c.f32","-c:a","ac3","-b:a","640k","-f","spdif",tmp_path/"c.raw"], check=True)
    x, _, _ = run(tmp_path, "full", np.fromfile(tmp_path/"c.raw", "<i2")); e = np.argmax(np.abs(x[:, 0]) > .2)
    ms = (e-k)/48; print("Dolby including block building", ms); assert ms < 45

def test_tv_input_that_keeps_failing(tmp_path):
    """Seen with a CM6206 on a real Pi: ten errors a second on the TV input. The reason is in the status, and the engine slows down instead of hammering the card."""
    (tmp_path/"f.c").write_text('#define _GNU_SOURCE\n#include <dlfcn.h>\n#include <string.h>\n#include <errno.h>\n#include <unistd.h>\n#include <alsa/asoundlib.h>\nsnd_pcm_sframes_t snd_pcm_readi(snd_pcm_t *h, void *b, snd_pcm_uframes_t n) {\n static snd_pcm_sframes_t (*real)(snd_pcm_t *, void *, snd_pcm_uframes_t); if (!real) real = dlsym(RTLD_NEXT, "snd_pcm_readi");\n if (!strcmp(snd_pcm_name(h), "tin")) { usleep(5000); return -EPIPE; } return real(h, b, n); }\n')
    subprocess.run(["gcc", "-shared", "-fPIC", "-o", tmp_path/"f.so", tmp_path/"f.c", "-ldl", "-lasound"], check=True); (tmp_path/"asound.conf").write_text("</usr/share/alsa/alsa.conf>\npcm.tin { type null }\n"); s = str(tmp_path/"e.sock")
    p = subprocess.Popen([os.path.join(HERE, "../engine/pisurroundd"), "-i", "tin", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", s], stderr=subprocess.PIPE, text=True, env={**os.environ, "PISURROUND_DRY": "1", "ALSA_CONFIG_PATH": str(tmp_path/"asound.conf"), "LD_PRELOAD": str(tmp_path/"f.so")})
    def status():
        c = socket.socket(socket.AF_UNIX); c.settimeout(5); c.connect(s); c.sendall(b"status\n"); a = json.loads(c.makefile().readline()); c.close(); return a
    try:
        for _ in range(100):
            if os.path.exists(s): break
            time.sleep(.05)
        time.sleep(1); a = status(); time.sleep(2); b = status()
        assert a["tv_error"] and a["tv_xruns"] >= 20 and a["tv_lost"] == b["tv_lost"] == 0 and 1 <= b["tv_xruns"] - a["tv_xruns"] <= 6 and b["out_open"]
    finally: p.terminate(); err = p.communicate(timeout=5)[1]
    assert err.count("Input tin:") == 1

@pytest.mark.parametrize("amp,peak", [(.1, .398), (.9, .95)])
def test_volume_above_0_db_never_clips(tmp_path, amp, peak):
    """+12 dB makes quiet sound four times as large, and the limiter holds everything else below full scale."""
    x, _, _ = run(tmp_path, "full", pcm(3, amp=amp), 0, 0, 12); a = np.abs(x[SR:]); assert a[:, 0].max() == pytest.approx(peak, rel=.02) and a.max() <= .951
