"""The running engine: how fast it switches, sound over the sockets, announcements and chimes. The sound card is replaced: a file per input turns a tone on, and the output is recorded."""
import json, os, signal, socket, subprocess, time
from pathlib import Path
import numpy as np, pytest
S = Path(__file__).resolve().parent.parent; SR = 48000; FL, FR, FC, LFE = range(4)
CARD = r'''
#define _GNU_SOURCE
#include <alsa/asoundlib.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <math.h>
#include <unistd.h>
static char *at(const char *n, char *b) { snprintf(b, 256, "%s/%s", getenv("CARD"), n); return b; }
snd_pcm_sframes_t snd_pcm_readi(snd_pcm_t *h, void *b, snd_pcm_uframes_t n) {
    static __thread double t; char p[256]; float f = 0, a = 0; FILE *x = fopen(at(snd_pcm_name(h), p), "r"); if (x) { if (fscanf(x, "%f %f", &f, &a) != 2) a = 0; fclose(x); }
    for (unsigned i = 0; i < n; i++, t++) ((short *)b)[2*i] = ((short *)b)[2*i+1] = 32767 * a * sin(2 * M_PI * f * t / 48000);
    return n; }
snd_pcm_sframes_t snd_pcm_writei(snd_pcm_t *h, const void *b, snd_pcm_uframes_t n) {
    static int fd; char p[256]; (void)h; if (!fd) fd = open(at("out", p), O_CREAT | O_WRONLY | O_TRUNC, 0600); if (write(fd, b, n * 12) < 0) {} return n; }
'''
@pytest.fixture(scope="session")
def card(tmp_path_factory):
    d = tmp_path_factory.mktemp("card"); (d/"card.c").write_text(CARD); subprocess.run(["gcc", "-shared", "-fPIC", "-w", "-o", d/"card.so", d/"card.c", "-ldl", "-lasound", "-lm"], check=True)
    (d/"asound.conf").write_text("</usr/share/alsa/alsa.conf>\n" + "".join(f"pcm.{n} {{ type null }}\n" for n in ("tv", "airplay", "spotify", "bluetooth"))); return d

class Box:
    def __init__(self, card, d, plain=True):
        self.d = d; self.run = d/"r"; self.run.mkdir(exist_ok=True); (d/"start").write_text("chimes 0\n" if plain else ""); self.launch(card); self.card = card
        if plain: self.say("maxvolume 0", "volume 0", "upmix stereo", "crossover 0", "subsonic 0", "chimes 0"); time.sleep(.1)
    def launch(self, card):
        self.p = subprocess.Popen([S/"engine/pisurroundd", *"-i tv -a airplay -s spotify -b bluetooth -o null -f".split(), self.d/"start", "-S", self.run/"e.sock"], stderr=subprocess.DEVNULL,
                                  env={**os.environ, "PISURROUND_DRY": "1", "ALSA_CONFIG_PATH": str(card/"asound.conf"), "LD_PRELOAD": str(card/"card.so"), "CARD": str(self.d)})
        for _ in range(200):
            try: self.c = self.to("e.sock"); break
            except OSError: time.sleep(.02)
        self.f = self.c.makefile("r")
    def to(self, n): c = socket.socket(socket.AF_UNIX); c.settimeout(5); c.connect(str(self.run/n)); return c
    def ask(self, line): self.c.sendall(line.encode() + b"\n"); return json.loads(self.f.readline())
    def say(self, *lines):
        for l in lines: a = self.ask(l); assert a["ok"], (l, a)
    def play(self, n, f=0, a=.1): t = self.d/"tmp"; t.write_text(f"{f} {a}"); os.replace(t, self.d/n)
    def stop(self, n): (self.d/n).unlink()
    def source(self): return self.ask("status")["source"]
    def pos(self): return (self.d/"out").stat().st_size // 12
    def out(self, since=0): x = np.fromfile(self.d/"out", "<i2"); return x[:len(x) // 6 * 6].reshape(-1, 6)[since:] / 32767
    def when(self, f, since, ch=FL):
        """Seconds until the tone f dominates the output. None = never."""
        x = self.out(since)[:, ch]; n = 480
        for i in range(0, len(x) - n, 48):
            s = np.abs(np.fft.rfft(x[i:i+n] * np.hanning(n)))
            if s.max() > 1 and abs(np.argmax(s) * SR / n - f) < 150: return (i + n / 2) / SR
    def until(self, src, limit):
        t = time.monotonic()
        while self.source() != src: assert time.monotonic() - t < limit, (src, self.ask("status")); time.sleep(.01)
        return time.monotonic() - t
@pytest.fixture
def box(card, tmp_path):
    all_ = []
    def make(**k): all_.append(Box(card, tmp_path, **k)); return all_[-1]
    yield make
    for b in all_:
        if b.p.poll() is None: b.p.terminate(); b.p.wait(5)
def pcm(sec, f, a=.3): t = np.arange(int(sec * SR)) / SR; return np.repeat((a * 32767 * np.sin(2 * np.pi * f * t)).astype("<i2"), 2).tobytes()

# --- Switching -------------------------------------------------------------
def test_a_new_start_is_heard_at_once(box):
    """Measured at the output, from the moment the signal arrives. The best of three, because other programs may get in the way here."""
    b = box(); b.play("tv", 1000); b.until("tv", 3); time.sleep(.6); took = []
    for i in range(3):
        for n, f in (("airplay", 3000), ("spotify", 5000)): p = b.pos(); b.play(n, f); time.sleep(.4); took.append(b.when(f, p)); assert b.source() == n
        b.stop("airplay"); b.stop("spotify"); b.until("tv", 3); time.sleep(1.6)
    p = b.pos(); time.sleep(1); print("Speed", (b.pos() - p) / SR); print("Switching takes", [f"{1000 * t:.0f} ms" for t in took]); assert min(took) < .1 and max(took) < .25
def test_a_hold_only_protects_from_what_was_playing_already(box):
    b = box(); b.play("tv", 1000); b.play("airplay", 2000); time.sleep(.6); b.say("source spotify hold 7"); time.sleep(.5); s = b.ask("status"); assert s["source"] == "spotify" and not s["auto"] and s["broke"] == 0 and set(s["playing"]) == {"tv", "airplay"}
    b.play("spotify", 3000); time.sleep(.3); assert not b.ask("status")["auto"]                       # what is held may start, of course
    p = b.pos(); b.play("bluetooth", 5000); time.sleep(.4); s = b.ask("status"); assert (s["source"], s["auto"], s["broke"]) == ("bluetooth", True, 7) and b.when(5000, p) < .25
    b.stop("bluetooth"); b.until("spotify", 3)                                                          # back to what was picked, not to what started last
    b.say("source tv"); time.sleep(2); b.play("bluetooth", 5000); time.sleep(.4); s = b.ask("status"); assert (s["source"], s["auto"], s["broke"]) == ("tv", False, 7)      # automatic is off: fixed
    for bad in ("source tv hold", "source tv hold 0", "source auto hold 3", "source tv keep 3", "source x hold 3"): assert not b.ask(bad)["ok"], bad
def test_clicks_are_no_start(box):
    b = box(); b.play("tv", 1000); b.until("tv", 3); time.sleep(.3)
    for _ in range(12): b.play("airplay", 3000, .5); time.sleep(.012); b.stop("airplay"); time.sleep(.08)
    s = b.ask("status"); assert s["source"] == "tv" and s["playing"] == ["tv"]
def test_gaps_and_ends(box):
    b = box(); b.play("tv", 1000); time.sleep(.5); b.play("spotify", 3000); b.until("spotify", 1); time.sleep(.2)
    b.stop("spotify"); t = time.monotonic()
    while time.monotonic() - t < 1.4: assert b.source() == "spotify"; time.sleep(.05)                   # between two tracks
    b.play("spotify", 3000); time.sleep(.5); assert b.source() == "spotify"; b.stop("spotify"); assert 1.5 < b.until("tv", 3) < 2.4
    b.play("spotify", 3000); b.until("spotify", .5)                                                     # right after that: a new start
    b.stop("tv"); time.sleep(2); b.play("tv", 1000); time.sleep(.4); assert b.source() == "spotify"       # a quiet moment in a film
    b.play("airplay", 4000); b.until("airplay", .5); b.stop("spotify"); time.sleep(1.9); b.play("spotify", 3000); b.until("spotify", .5)      # pause and play in the background

# --- Sockets ---------------------------------------------------------------
def test_media_is_a_source_with_backpressure(box):
    b = box(); assert oct((b.run/"media.sock").stat().st_mode)[-3:] == oct((b.run/"e.sock").stat().st_mode)[-3:] == "660"
    b.play("tv", 1000); b.until("tv", 3); time.sleep(.3); c = b.to("media.sock"); c.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192); p = b.pos(); t = time.monotonic(); c.sendall(pcm(1.5, 3000)); took = time.monotonic() - t
    assert 1.0 < took < 1.7, took; assert b.source() == "media" and b.when(3000, p) < .25; s = b.ask("status"); assert s["underruns"] == 0 and 100 < s["buffer_ms"] < 260
    c.close(); b.until("tv", 3.5)
def test_media_clients_that_misbehave(box):
    b = box(); c = b.to("media.sock"); x = pcm(.5, 3000)
    for i in range(0, 3000, 7): c.sendall(x[i:i+7])                                                     # never a whole number of frames
    c.sendall(x[3003:]); b.until("media", 1); time.sleep(.4); assert abs(np.abs(b.out()[:, FL]).max() - .3) < .02
    time.sleep(.6); d = b.to("media.sock"); time.sleep(.1); assert c.recv(1) == b""                     # stalled, and replaced at once
    d.sendall(pcm(.15, 3000)); time.sleep(.02); p = b.pos(); e = b.to("media.sock"); e.sendall(pcm(.5, 5000)); time.sleep(.6); y = b.out(p + SR // 50); assert b.when(5000, p) < .12
    s = np.abs(np.fft.rfft(y[2400:2400+4800, FL])); assert s[300] < s[500] / 50                         # nothing left of the one before
    e.close(); q = [b.to("media.sock") for _ in range(20)]; [k.sendall(b"\x01") for k in q[-1:]]; [k.close() for k in q]; time.sleep(.1); n = b.pos(); time.sleep(.3); assert b.pos() > n + SR // 10 and b.p.poll() is None
def test_media_is_read_at_playing_speed_while_something_else_is_heard(box):
    b = box(); b.play("tv", 1000); b.until("tv", 3); b.say("source tv"); c = b.to("media.sock"); c.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192); t = time.monotonic(); c.sendall(pcm(2, 3000)); took = time.monotonic() - t
    s = b.ask("status"); assert 1.5 < took < 2.2 and s["source"] == "tv" and set(s["playing"]) == {"tv", "media"} and b.when(3000, 0) is None
@pytest.mark.parametrize("name", ["media", "announce"])
def test_the_engine_hangs_up_when_everything_was_heard(box, name):
    b = box(); c = b.to(f"{name}.sock"); p = b.pos(); t = time.monotonic(); c.sendall(pcm(.5, 3000)); c.shutdown(socket.SHUT_WR); assert c.recv(1) == b"" and .45 < time.monotonic() - t < .75; x = np.flatnonzero(np.abs(b.out(p)[:, FL]) > .01); assert .48 < (x[-1] - x[0]) / SR < .51
    c = b.to(f"{name}.sock"); t = time.monotonic(); c.shutdown(socket.SHUT_WR); assert c.recv(1) == b"" and time.monotonic() - t < .1                # nothing sent
    c = b.to(f"{name}.sock"); c.sendall(pcm(.15, 3000)); c.shutdown(socket.SHUT_WR); d = b.to(f"{name}.sock"); t = time.monotonic()      # replaced: at once
    try: assert c.recv(1) == b""
    except ConnectionResetError: pass                                                                  # something was still unread
    assert time.monotonic() - t < .08
def test_the_end_of_a_short_sound_is_played(box):
    b = box(); c = b.to("media.sock"); p = b.pos(); c.sendall(pcm(.06, 3000)); c.close(); time.sleep(.4); x = np.abs(b.out(p)[:, FL]); assert .05 < np.count_nonzero(x > .01) / SR < .065
def test_announcements_and_ducking(box):
    b = box(); b.play("tv", 1000, .2); b.until("tv", 3); time.sleep(.3); lvl = lambda x, f: 20 * np.log10(np.abs(np.fft.rfft(x[:, FL] * np.hanning(len(x))))[round(f * len(x) / SR)] * 4 / len(x))
    b.say("trim tv -6"); time.sleep(.5); before = lvl(b.out()[-4800:], 1000); c = b.to("announce.sock"); c.sendall(pcm(1, 3000)); time.sleep(.5); x = b.out()[-4800:]
    assert lvl(x, 1000) - before == pytest.approx(-15, abs=.7) and lvl(x, 3000) == pytest.approx(20 * np.log10(.3), abs=.7) and b.ask("status")["playing"] == ["tv"]
    c.close(); time.sleep(1.8); assert lvl(b.out()[-4800:], 1000) == pytest.approx(before, abs=.5) and b.source() == "tv"
    b.say("duck 1"); time.sleep(.3); assert lvl(b.out()[-4800:], 1000) - before == pytest.approx(-15, abs=.7); b.say("duck 0"); time.sleep(.9); assert lvl(b.out()[-4800:], 1000) == pytest.approx(before, abs=.5)
    for bad in ("duck", "duck 2", "duck x", "chimes", "chimes 5"): assert not b.ask(bad)["ok"], bad

# --- Chimes ----------------------------------------------------------------
NAMES = ("on", "off", "pair", "connect", "disconnect")
def heard(b, name): p = b.pos(); b.say(f"chime {name}"); time.sleep(1); return b.out(p)
def test_chimes_are_low_short_quiet_and_soft(box):
    b = box(); b.say("chimes 1"); s = b.ask("status")
    for n in NAMES:
        x = heard(b, n)[:, FL]; on = np.flatnonzero(np.abs(x) > 1e-4); sec = (on[-1] - on[0]) / SR; assert .2 < sec < .8, (n, sec)
        f = np.abs(np.fft.rfft(x)) ** 2; hz = np.fft.rfftfreq(len(x), 1 / SR); assert f[(hz > 80) & (hz < 320)].sum() > .75 * f.sum() and f[hz > 1000].sum() < 1e-3 * f.sum(), n
        assert .01 < np.abs(x).max() < .035 and np.abs(np.diff(x)).max() < .002, (n, np.abs(x).max(), np.abs(np.diff(x)).max())      # no step anywhere, so no click
    assert not b.ask("chime nonsense")["ok"] and not b.ask("chime")["ok"] and b.ask("status")["playing"] == s["playing"] == [] and b.source() == "tv"
    p = b.pos(); b.say("chime on"); time.sleep(.2); b.say("chime off"); time.sleep(1.2); assert np.abs(np.diff(b.out(p)[:, FL])).max() < .002            # one interrupts the other
@pytest.mark.parametrize("volume,top", [(12, .06), (0, .06), (-30, .02), (-60, .001)])
def test_chimes_follow_the_volume_but_never_get_loud(box, volume, top):
    b = box(); b.say("chimes 1", "maxvolume 12", f"volume {volume}", "crossover 150", "upmix matrix"); time.sleep(.2); x = np.abs(heard(b, "connect")); assert 0 < x.max() < top and x[:, LFE].max() > x[:, FL].max() / 3      # the low part goes to the subwoofer
def test_no_chime_when_muted_switched_off_or_measuring(box):
    b = box(); assert np.abs(heard(b, "on")).max() == 0; b.say("chimes 1", "mute 1"); time.sleep(.1); assert np.abs(heard(b, "on")).max() < 1e-4
    b.say("mute 0", "measure start -40"); assert b.ask("chime on") == {"ok": False, "error": "busy"}; b.say("measure stop"); time.sleep(.3); assert np.abs(heard(b, "on")).max() > .01
def test_start_sound_only_once_after_booting(card, box):
    b = box(plain=False); time.sleep(1.8); assert np.abs(b.out()).max() > 0; b.p.terminate(); b.p.wait(5); assert (b.run/"started").exists()
    b.launch(card); time.sleep(1.5); assert np.abs(b.out()).max() == 0; b.p.terminate(); b.p.wait(5)                  # a restart of the engine
    (b.run/"started").unlink(); (b.d/"start").write_text("chimes 0\n"); b.launch(card); time.sleep(1.5); assert np.abs(b.out()).max() == 0
def test_goodbye(box, tmp_path):
    """What systemd runs before it stops the engine, with a systemctl that says whether the system goes down."""
    def bye(b, state):
        (tmp_path/"systemctl").write_text(f"#!/bin/sh\necho {state}\n"); (tmp_path/"systemctl").chmod(0o755); t = time.monotonic(); subprocess.run([S/"tools/pisurround-bye", str(b.p.pid)], env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}, check=True); return time.monotonic() - t
    b = box(); b.say("chimes 1"); b.play("tv", 1000); b.until("tv", 3); bye(b, "running"); time.sleep(.2); assert b.p.poll() is None
    import threading; threading.Thread(target=b.p.wait).start(); p = b.pos(); assert bye(b, "stopping") < 1.4; assert b.p.wait(1) == 0; x = b.out(p)[:, FL]; assert .7 < len(x) / SR < 1.2 and .005 < np.abs(x[SR//2:SR//2+4800]).max() < .035 and np.abs(x[-1000:]).max() < 1e-3
def test_goodbye_without_sound_takes_no_time(box):
    b = box(); t = time.monotonic(); b.p.send_signal(signal.SIGUSR1); assert b.p.wait(2) == 0 and time.monotonic() - t < .4
def test_units_say_goodbye():
    for u in ("system", "image/root/etc/systemd/system"): t = (S/u/"pisurround-engine.service").read_text(); assert "ExecStop=-+/usr/local/bin/pisurround-bye $MAINPID\n" in t and "RuntimeDirectoryPreserve=restart\n" in t
    assert ",bye," in (S/"image/build.sh").read_text() and all(f.stem in (S/"image/build.sh").read_text().split("/engine/{")[1].split("}")[0].split(",") for f in (S/"engine").glob("*.c") if f.stem not in ("offline", "analyze"))
