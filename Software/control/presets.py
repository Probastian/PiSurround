"""Equalizer presets: curves for all six speakers that can be loaded into any sound profile. The built-in ones are here and can't be changed,
your own ones are in the settings under "eq_presets".

The subwoofer has a curve of its own, because everything below the crossover goes there: a bass boost on the other speakers alone would hardly be heard.
Boosts stay at 4 dB or less, so that the limiter has little to do."""
import copy, re
from i18n import CODES, Err, table

CH = ("FL", "FR", "FC", "LFE", "RL", "RR")
LIMIT = 20
def bell(f, g, q=1): return {"f": f, "g": g, "q": q, "t": 0}
def low(f, g): return {"f": f, "g": g, "q": .7, "t": 1}
def high(f, g): return {"f": f, "g": g, "q": .7, "t": 2}
def curve(main=(), sub=()): return {c: [dict(b) for b in (sub if c == "LFE" else main)] for c in CH}

EQ = {
    "flat": curve(),
    "bass": curve([low(200, 2)], [bell(50, 4, .8)]),
    "warm": curve([low(250, 2), bell(3500, -1.5, .8), high(7000, -2)], [bell(60, 2, .8)]),
    "clear": curve([bell(300, -2, .9), bell(3000, 1.5, .8), high(8000, 3)]),
    "voice": curve([low(200, -3), bell(450, -1.5), bell(2500, 3.5, .8)], [bell(60, -3, .7)]),
    "lively": curve([low(180, 2), bell(500, -2, .8), high(7000, 3)], [bell(55, 3, .8)]),
    "soft": curve([bell(3200, -3), high(7000, -2.5)]),
    "tame": curve([bell(200, -2)], [bell(55, -5, 1.4)]),          # for rooms in which the bass booms
}

def taken(name):
    """Is it called like a built-in preset, in any language?"""
    n = name.casefold(); return any(n in (k, table(c)["eq_preset." + k].casefold()) for k in EQ for c in CODES)
def save(cfg, name):
    name = name.strip() if isinstance(name, str) else ""; own = cfg["eq_presets"]
    if not re.fullmatch(r"[\w \-+.]{1,30}", name) or taken(name) or name not in own and len(own) >= LIMIT: raise Err("error.eq_preset_name")
    own[name] = copy.deepcopy(cfg["profiles"][cfg["profile"]]["eq"])
def find(cfg, name):
    p = cfg["eq_presets"].get(name) or EQ.get(name) if isinstance(name, str) else None
    if p is None: raise Err("error.eq_preset")
    return p
def load(cfg, name): cfg["profiles"][cfg["profile"]]["eq"] = copy.deepcopy(find(cfg, name))
def delete(cfg, name):
    if not isinstance(name, str) or name not in cfg["eq_presets"]: raise Err("error.eq_preset")
    del cfg["eq_presets"][name]
