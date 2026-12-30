"""What the built-in profiles make of speech, music and films, measured at the speaker outputs. The material is in listening.py."""
import copy, functools
import numpy as np, pytest
import listening as l, pisurround_control as pc
from listening import FC, FL, FR, LFE, RL, RR
P = pc.DEFAULT["profiles"]; SAT = (FL, FR, FC, RL, RR); STEREO = ("tv", "music", "pink")

@pytest.fixture(scope="module", autouse=True)
def built():
    if not l.ENGINE.exists(): pytest.skip("engine not built")
@functools.lru_cache(None)
def material(m): return l.MATERIAL[m]()
@functools.lru_cache(None)
def play(name, m, volume=-30, **k): y, t = l.render({**P[name], **k}, material(m), volume); return y / l.db(volume), t
def between(y, a, b, ch=SAT): return l.level(y[int(a * l.FS):int(b * l.FS)], *ch)

@pytest.mark.parametrize("volume", [-45, -30])
@pytest.mark.parametrize("m", l.MATERIAL)
def test_switching_profiles_does_not_jump(m, volume):
    a = {k: l.loudness(play(k, m, volume)[0]) for k in P}; assert max(a.values()) - min(a.values()) < 4.5, a
def test_profiles_are_equally_loud_on_average():
    a = {k: np.mean([l.loudness(play(k, m)[0]) for m in l.MATERIAL]) for k in P}; assert max(a.values()) - min(a.values()) < 1.5, a
@pytest.mark.parametrize("name", P)
def test_the_room_is_filled(name):
    """Stereo sound with ambience reaches the rear speakers, front and center together aren't much louder."""
    for m in STEREO[1:]: y = play(name, m)[0]; d = l.level(y, FL, FR, FC) - l.level(y, RL, RR); assert -2 < d < 4, (m, d)
@pytest.mark.parametrize("name", P)
def test_the_limiter_rests_at_full_volume(name):
    """-10 dB is the highest volume as delivered."""
    for m in l.MATERIAL: y, t = play(name, m, -10); assert t[:, 2].min() > -.1 and np.abs(y).max() * l.db(-10) < .95, m
def test_night_is_full_and_not_dull():
    """The same balance of bass, middle and treble as the movie profile, a little less in the lowest octave."""
    for m in ("music", "pink"):
        for lo, hi, most in ((80, 150, 3), (150, 500, 1), (2000, 6000, 1), (6000, 16000, 1.5)):
            n, f = ((lambda y: l.band(y, lo, hi) - l.band(y, 500, 2000))(play(k, m)[0]) for k in ("night", "movie")); assert abs(n - f) < most, (m, lo, n - f)
def test_night_tames_effects_and_keeps_voices():
    n, f = play("night", "film")[0], play("movie", "film")[0]; voice = 5, 6.9; boom = 7.1, 7.4
    assert between(n, *voice) > between(f, *voice) + 2 and between(n, *boom) < between(f, *boom) - .5 and between(n, *boom, [LFE]) < between(f, *boom, [LFE]) - 5
    assert l.spread(n) < l.spread(f) - 4
def test_night_does_not_pump():
    for m in ("music", "pink"): g = play("night", m)[1][750:, 0]; assert np.ptp(g) < 2.5 and np.abs(np.diff(g)).sum() / (len(g) * 128 / l.FS) < 5, m
    g = play("night", "film")[1][int(5 * 375):int(6.9 * 375), 0]; assert np.ptp(g) < 2          # while somebody speaks
def test_night_levels_get_stronger():
    s = [l.spread(play("night", "film", night=k)[0]) for k in range(4)]; assert s == sorted(s, reverse=True) and s[0] - s[3] > 5, s
    assert not play("night", "film", night=0)[1][:, :2].any()
