"""Translations are complete, and outside the translation files everything is English."""
import json, re, subprocess
from pathlib import Path
import pytest
import i18n
SOFTWARE = Path(__file__).resolve().parent.parent; REPO = SOFTWARE.parent
HA = SOFTWARE/"homeassistant/custom_components/pisurround"
def slots(s): return sorted(re.findall(r"\{\w+\}", s))
def flat(d, p=""): return {k: v for a, b in d.items() for k, v in (flat(b, f"{p}{a}.") if isinstance(b, dict) else {p + a: b}).items()}
def unique(pairs): d = dict(pairs); assert len(d) == len(pairs), "duplicate key"; return d

@pytest.mark.parametrize("code", i18n.CODES)
def test_every_language_is_complete(code):
    en, other = i18n.table("en"), json.loads((i18n.DIR/f"{code}.json").read_text(), object_pairs_hook=unique)
    assert set(en) - set(other) == set() and set(other) - set(en) == set()
    for k, v in other.items(): assert isinstance(v, str) and v.strip() and slots(v) == slots(en[k]), k
def test_every_key_in_the_code_exists():
    en = i18n.table("en"); code = "".join((SOFTWARE/"control"/f).read_text() for f in ("front.py", "oled223.py", "netclient.py", "pisurround_control.py", "calibration.py", "measuring.py", "updates.py", "bluetooth.py", "spotify.py", "voice.py", "presets.py", "nearby.py", "debug.py", *(f"static/{p.name}" for p in (SOFTWARE/"control/static").iterdir())))
    sections = {k.split(".")[0] for k in en}; used = {k for k in re.findall(r'"([a-z]+(?:\.[A-Za-z0-9_]+)+)"', code) if k.split(".")[0] in sections}
    used -= {"engine.start", "device.name", "measure.html", "measure.js", "room.js", "home.js", "device.js", "bluetooth.js", "bluetooth.tmp", "sound.js", "measure.warn_", *(f.name for f in (SOFTWARE/"control/static").iterdir())} - set(en); assert len(used) > 150 and used <= set(en), used - set(en)
    helper = (SOFTWARE/"image/pisurround-net").read_text(); codes = set(re.findall(r'Bad\("(\w+)"\)', helper)) | set(re.findall(r'text\([^"]*"\w+"\)?, \d+, \d+, "(\w+)"', helper)) | {"invalid", "not_saved"}
    assert len(codes) >= 11 and {f"net.error.{c}" for c in codes} <= set(en)
    codes = set(re.findall(r'(?:Refused\(|self\.error = )"(\w+)"', "".join((SOFTWARE/"image"/f).read_text() for f in ("updatefile.py", "pisurround-update")))); assert len(codes) > 18 and {f"update.error.{c}" for c in codes} <= set(en), codes
    codes = set(re.findall(r'(?:Refused\(|else |self\.error = )"(\w+)"', (SOFTWARE/"image/pisurround-soloist").read_text())) - {"idle"}; assert len(codes) >= 9 and {f"spotify.error.{c}" for c in codes} <= set(en), codes
def test_home_assistant_translations_match():
    s = flat(json.loads((HA/"strings.json").read_text())); assert s == flat(json.loads((HA/"translations/en.json").read_text()))
    for f in (HA/"translations").glob("*.json"): o = flat(json.loads(f.read_text())); assert o.keys() == s.keys() and all(slots(o[k]) == slots(s[k]) for k in s), f.name
def test_unknown_key_and_language_are_harmless():
    i18n.use("xx"); assert i18n.current() == "en" and i18n.t("nothing.here") == "nothing.here" and i18n.t("error.range", low=1) == "Expected a number between 1 and {high}"

GERMAN = re.compile(r"[äöüßÄÖÜ„]|\b(und|nicht|für|mit|oder|wird|werden|eine|einen|einer|ist|sind|das|dem|der|auf|nur|noch|kein|keine|wenn|beim|vom|zum|zur|Knopf|Lautstärke|Quelle|Boxen|Steuerung|siehe)\b")
FINE = re.compile(r'Österreich|Küche|Björk|Lautstärke"$|Lautstärke" and|"Nachtmodus"|"Menü"|Sprache|Ü|"Mein Abend"|erwartet"|GERMAN|FINE')
def test_no_german_outside_the_translation_files():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True, text=True); names = files.stdout.split("\n")[:-1] if files.returncode == 0 else []
    if not names: pytest.skip("not a git checkout")
    bad = []
    for n in names:
        if n.startswith("CAD/") or n.endswith(("lang/de.json", "translations/de.json", "tests_ui/flow.py")) or not (REPO/n).is_file(): continue
        try: text = (REPO/n).read_text()
        except UnicodeDecodeError: continue
        bad += [f"{n}:{i}: {l.strip()[:100]}" for i, l in enumerate(text.split("\n"), 1) if GERMAN.search(l) and not FINE.search(l)]
    assert not bad, "\n".join(bad)
