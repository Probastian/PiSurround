"""Translations for display, menu, web interface and API errors.

One JSON file per language in lang/, flat keys, {name} as placeholder. To add a language: copy en.json to lang/<code>.json,
translate the values, done. The web interface loads the same files. tests/test_i18n.py checks that no key is missing."""
import json, re
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent / "lang"
DEFAULT = "en"
CODES = [DEFAULT, *sorted(p.stem for p in DIR.glob("*.json") if p.stem != DEFAULT)]
PROFILES = ("movie", "gaming", "music", "party", "night")     # built-in sound profiles, translated as profile.*
_current = DEFAULT

@lru_cache(None)
def table(code): return json.loads((DIR / f"{code}.json").read_text(encoding="utf8"))
def names(): return {c: table(c)["language.name"] for c in CODES}
def use(code):
    """Sets the language for everything the device shows from now on."""
    global _current
    if code in CODES: _current = code
def current(): return _current
def t(key, _lang=None, **p):
    s = table(_lang or _current).get(key) or table(DEFAULT).get(key, key)
    return re.sub(r"\{(\w+)\}", lambda m: str(p.get(m[1], m[0])), s)

def profile(key):
    """Display name of a sound profile. Your own profiles keep the name you gave them."""
    return t("profile." + key) if key in PROFILES else key
def builtin(name):
    """'Night', 'Nacht' or 'night' -> 'night'. None if it isn't a built-in profile in any language."""
    n = str(name).strip().casefold()
    return next((k for k in PROFILES if n == k or any(n == table(c)["profile." + k].casefold() for c in CODES)), None)

class Err(ValueError):
    """Error with a stable code. str() is English for the log, text() is in the current language."""
    def __init__(self, code, **p): self.code, self.p = code, p; super().__init__(t(code, DEFAULT, **p))
    def text(self): return t(self.code, **self.p)
