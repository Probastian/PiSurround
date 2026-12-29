"""Settings the sound profiles come with, and equalizer presets."""
import asyncio, copy, json
import pytest
import i18n, presets, pisurround_control as pc
from i18n import Err

def ctl(tmp, cfg=None):
    if cfg is not None: (tmp/"c.json").write_text(json.dumps(cfg))
    c = pc.Control(tmp/"c.json", str(tmp/"no.sock")); c.save = lambda: None; return c
def run(c, *changes):
    async def go():
        for d in changes: await c.patch(d)
    asyncio.run(go())
def refused(c, d, code):
    before = copy.deepcopy(c.cfg)
    with pytest.raises(Err) as e: run(c, d)
    assert e.value.code == code and c.cfg == before
BAND = {"f": 100, "g": 3, "q": 1, "t": 0}

# --- Profiles ---------------------------------------------------------------
def test_every_built_in_profile_is_valid_and_has_a_character_of_its_own():
    p = pc.DEFAULT["profiles"]; assert tuple(p) == tuple(i18n.PROFILES) and len({json.dumps(x) for x in p.values()}) == 5
    for x in p.values(): pc.check_profile(copy.deepcopy(x)); assert x != pc.profile()
def test_only_untouched_profiles_get_the_new_settings(tmp_path):
    old = pc.first_profiles(); old["movie"]["gains"]["RL"] = -24; mine = {**old["party"], "bass": 7}; old["mine"] = mine; del old["party"]; before = copy.deepcopy(old)
    c = ctl(tmp_path, {"schema": 3, "profiles": old, "profile": "movie"}); p = c.cfg["profiles"]
    assert p["movie"] == before["movie"] and p["mine"] == mine and "party" not in p and c.cfg["schema"] == pc.SCHEMA
    for k in ("gaming", "music", "night"): assert p[k] == pc.DEFAULT["profiles"][k] and p[k] is not pc.DEFAULT["profiles"][k]
def test_the_step_runs_only_once(tmp_path): old = pc.first_profiles(); assert ctl(tmp_path, {"schema": 4, "profiles": old}).cfg["profiles"] == old
def test_reset_a_profile(tmp_path):
    c = ctl(tmp_path); assert c.public()["changed"] is False; run(c, {"sound": {"bass": 9, "gains": {"RL": -24}, "eq": {"FL": [BAND]}}}); assert c.public()["changed"] is True
    run(c, {"reset_profile": "movie"}); assert c.cfg["profiles"]["movie"] == pc.DEFAULT["profiles"]["movie"] and c.public()["changed"] is False
    run(c, {"sound": {"bass": 5}}); assert pc.DEFAULT["profiles"]["movie"]["bass"] == 1                      # the original stays the original
    run(c, {"save_profile": "Mine"}); assert c.public()["changed"] is False; refused(c, {"reset_profile": "Mine"}, "error.profile"); refused(c, {"reset_profile": ["movie"]}, "error.profile")

# --- Equalizer presets --------------------------------------------------------
def test_built_in_presets_are_valid():
    assert presets.CH == tuple(pc.CH)
    for k, x in presets.EQ.items():
        pc.check_profile(pc.profile(eq=copy.deepcopy(x))); assert all(b["g"] <= 4 for l in x.values() for b in l), k
        for c in i18n.CODES: assert "eq_preset." + k in i18n.table(c)
    assert len({json.dumps(x) for x in presets.EQ.values()}) == len(presets.EQ)
def test_load_into_any_profile(tmp_path):
    c = ctl(tmp_path); run(c, {"load_eq": "bass"}, {"profile": "music"}); assert c.cfg["profiles"]["movie"]["eq"] == presets.EQ["bass"] and not any(c.cfg["profiles"]["music"]["eq"].values())
    run(c, {"load_eq": "bass"}, {"sound": {"eq": {"FL": [BAND]}}}); assert presets.EQ["bass"]["FL"][0]["f"] == 200 and c.cfg["profiles"]["movie"]["eq"] == presets.EQ["bass"]
    s = {k: v for k, v in c.cfg["profiles"]["music"].items() if k != "eq"}; run(c, {"load_eq": "flat"}); assert not any(c.cfg["profiles"]["music"]["eq"].values()) and s == {k: v for k, v in c.cfg["profiles"]["music"].items() if k != "eq"}
def test_save_load_delete_your_own(tmp_path):
    c = ctl(tmp_path); run(c, {"sound": {"eq": {"FC": [BAND]}}}, {"save_eq": " Küche 1 "}, {"load_eq": "flat"}, {"profile": "night"}, {"load_eq": "Küche 1"}); assert c.cfg["profiles"]["night"]["eq"]["FC"] == [BAND]
    run(c, {"sound": {"eq": {"FC": []}}}); assert c.cfg["eq_presets"]["Küche 1"]["FC"] == [BAND]                  # changing the sound doesn't change the preset
    run(c, {"save_eq": "Küche 1"}); assert c.cfg["eq_presets"]["Küche 1"]["FC"] == []; assert c.public()["config"]["eq_presets"].keys() == {"Küche 1"}
    pc.Control.write(c); assert "Küche 1" in ctl(tmp_path).cfg["eq_presets"]; run(c, {"delete_eq": "Küche 1"}); assert c.cfg["eq_presets"] == {}
@pytest.mark.parametrize("name", ["", "  ", "x" * 31, "a/b", "<b>", None, 5, ["x"], "flat", "Neutral", "MEHR BASS", "warm"])
def test_names_that_are_refused(tmp_path, name): refused(ctl(tmp_path), {"save_eq": name}, "error.eq_preset_name")
def test_limits(tmp_path):
    c = ctl(tmp_path); run(c, *({"save_eq": f"P{i}"} for i in range(presets.LIMIT))); refused(c, {"save_eq": "more"}, "error.eq_preset_name"); run(c, {"save_eq": "P3"})
    for k in ("load_eq", "delete_eq"):
        for v in ("nothing", None, [], {}): refused(c, {k: v}, "error.eq_preset")
    refused(c, {"delete_eq": "flat"}, "error.eq_preset")
def test_settings_from_before_have_no_presets(tmp_path): assert ctl(tmp_path, {"schema": 3}).cfg["eq_presets"] == {}
