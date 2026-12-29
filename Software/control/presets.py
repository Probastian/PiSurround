"""Equalizer presets: curves that can be loaded into any sound profile, for all speakers or some of them. The built-in ones are here and can't be
changed, your own ones are in the settings under "eq_presets".

The page has ten sliders per speaker, one per octave. Every slider that isn't at 0 is a bell with a fixed frequency and width; sound.js has the same numbers.
All speakers get the same curve, the subwoofer too: it plays what is below the crossover, so only together do they sound like the curve.
No slider is above 4 dB, so that the limiter has little to do."""
import copy, re
from i18n import CODES, Err, table

CH = ("FL", "FR", "FC", "LFE", "RL", "RR")
LIMIT = 20
BANDS, WIDTH = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000), 1.2
def sliders(*g): return {c: [{"f": f, "g": x, "q": WIDTH, "t": 0} for f, x in zip(BANDS, g) if x] for c in CH}

EQ = {               # 31  62 125  250  500   1k   2k   4k   8k  16k
    "flat":   sliders(),
    "bass":   sliders( 3,  4,  3,   1),
    "warm":   sliders( 1,  2,  2,   1,   0,   0,  -1,  -1,  -2,  -2),
    "clear":  sliders( 0,  0,  0,-1.5,  -1,   0,   1, 1.5,   2, 2.5),
    "voice":  sliders(-4, -4, -3,  -1,  -1,   1,   3,   3,   1),
    "lively": sliders( 3,  3,  2,   0,-1.5,  -1,   0,   1,   2,   3),
    "soft":   sliders( 0,  0,  0,   0,   0,   0,-1.5,-2.5,  -2,  -2),
    "tame":   sliders(-1, -5, -3,-1.5),              # for rooms in which the bass booms
}

def first_presets():
    """The built-in presets of version 3.3, made of free points."""
    def bell(f, g, q=1): return {"f": f, "g": g, "q": q, "t": 0}
    def low(f, g): return {"f": f, "g": g, "q": .7, "t": 1}
    def high(f, g): return {"f": f, "g": g, "q": .7, "t": 2}
    def curve(main=(), sub=()): return {c: [dict(b) for b in (sub if c == "LFE" else main)] for c in CH}
    return {
        "bass": curve([low(200, 2)], [bell(50, 4, .8)]),
        "warm": curve([low(250, 2), bell(3500, -1.5, .8), high(7000, -2)], [bell(60, 2, .8)]),
        "clear": curve([bell(300, -2, .9), bell(3000, 1.5, .8), high(8000, 3)]),
        "voice": curve([low(200, -3), bell(450, -1.5), bell(2500, 3.5, .8)], [bell(60, -3, .7)]),
        "lively": curve([low(180, 2), bell(500, -2, .8), high(7000, 3)], [bell(55, 3, .8)]),
        "soft": curve([bell(3200, -3), high(7000, -2.5)]),
        "tame": curve([bell(200, -2)], [bell(55, -5, 1.4)]),          # for rooms in which the bass booms
    }
def renew(p):
    """A profile with a preset of version 3.3 gets the one that is called the same now."""
    k = next((k for k, x in first_presets().items() if p.get("eq") == x), None)
    return {**p, "eq": copy.deepcopy(EQ[k])} if k else p

def taken(name):
    """Is it called like a built-in preset, in any language?"""
    n = name.casefold(); return any(n in (k, table(c)["eq_preset." + k].casefold()) for k in EQ for c in CODES)
def split(v):
    """'name' means all speakers, {"name": ..., "speakers": [...]} only these."""
    if not isinstance(v, dict): return v, CH
    s = v.get("speakers")
    if set(v) != {"name", "speakers"} or not isinstance(s, list) or not s or any(c not in CH for c in s): raise Err("error.value", field="speakers")
    return v["name"], s
def save(cfg, v):
    """Speakers with the same curve make a preset that fits every speaker, otherwise it remembers all six."""
    name, sp = split(v); name = name.strip() if isinstance(name, str) else ""; own = cfg["eq_presets"]; eq = cfg["profiles"][cfg["profile"]]["eq"]
    if not re.fullmatch(r"[\w \-+.]{1,30}", name) or taken(name) or name not in own and len(own) >= LIMIT: raise Err("error.eq_preset_name")
    own[name] = copy.deepcopy({c: eq[sp[0]] for c in CH} if all(eq[c] == eq[sp[0]] for c in sp) else eq)
def find(cfg, name):
    p = cfg["eq_presets"].get(name) or EQ.get(name) if isinstance(name, str) else None
    if p is None: raise Err("error.eq_preset")
    return p
def load(cfg, v):
    name, sp = split(v); x = find(cfg, name); cfg["profiles"][cfg["profile"]]["eq"].update({c: copy.deepcopy(x[c]) for c in sp})
def delete(cfg, name):
    if not isinstance(name, str) or name not in cfg["eq_presets"]: raise Err("error.eq_preset")
    del cfg["eq_presets"][name]
