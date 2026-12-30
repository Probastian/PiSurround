#!/usr/bin/env python3
"""Control service for pisurroundd: web interface, HTTP API, Home Assistant (MQTT), knobs and remote control."""
import asyncio, copy, json, math, os, re, time, uuid
from pathlib import Path
from aiohttp import web
import i18n
from i18n import Err, builtin
from front import Front
import calibration
import debug
from bluetooth import SETTLE, Bluetooth
from measuring import Measuring
from netclient import Net, WEB, own_host
from nowplaying import NowPlaying
from sources import KINDS, RETURN, Sources, labels
from spotify import Spotify
from stream import Streams
import presets
from updates import Updates
from voice import EMPTY, Voice
from version import VERSION, keep_config
from volume import Volumes

SCHEMA = 6                               # version of the configuration file, see upgrade()
CONFIG = Path(os.environ.get("PISURROUND_CONFIG", "/var/lib/pisurround/config.json"))
SOCKET = os.environ.get("PISURROUND_SOCKET", "/run/pisurround/engine.sock")
CH = ["FL", "FR", "FC", "LFE", "RL", "RR"]
ACTIONS = ["volume_up", "volume_down", "mute", "next_source", "next_profile", "night"] + [f"source_{s}" for s in KINDS if s != "media"]          # media starts by itself
SOUND = 343.0
START = os.environ.get("PISURROUND_START", "engine.start")   # next to the configuration: commands that let the engine play correctly before the control service is up
STEPS = ("language", "name", "wifi", "card", "speakers", "room", "measure", "levels", "tv", "remote", "done")
MAX_DB = 12                              # highest ceiling for the volume, VOL_MAX_DB in dsp.h. Above 0 the limiter holds back loud passages
NEQ = 10                                 # EQ bands per speaker, as in dsp.h

def profile(**k):
    p = dict(upmix="matrix", crossover=150, lfe=10, center=.7, surround=.7,
             bass=0, treble=0, dialog=0, loudness=False, night=0, subsonic=20, sub_invert=False,
             gains={c: 0 for c in CH}, eq={c: [] for c in CH})
    p.update(k); return p

def gains(**k): return {**{c: 0 for c in CH}, **k}
def first_profiles():
    """The built-in profiles up to version 3.2."""
    return {"movie": profile(), "gaming": profile(surround=.9, center=.5), "music": profile(upmix="stereo", lfe=0), "party": profile(upmix="all", lfe=4), "night": profile(lfe=0, center=.9, night=2, dialog=3, gains=gains(FC=3, LFE=-8))}
def second_profiles():
    """The built-in profiles of versions 3.3 and 3.4."""
    return {"movie": profile(dialog=2, bass=1), "gaming": profile(surround=1, center=.5, dialog=1, bass=1, treble=2, gains=gains(RL=2, RR=2)), "music": profile(upmix="stereo", lfe=0, bass=1, treble=1, loudness=True),
            "party": profile(upmix="all", lfe=4, bass=4, treble=2), "night": profile(lfe=0, center=.9, night=2, dialog=4, bass=-3, gains=gains(FC=3, LFE=-8))}

DEFAULT = {
    "name": "PiSurround", "volume": 25, "max_db": -10, "mute": False, "source": "tv", "auto_source": True, "auto_return": 10, "profile": "movie", "language": i18n.DEFAULT, "schema": SCHEMA,
    "chimes": True,                       # short sounds for pairing, connecting, starting and shutting down
    "profiles": {                         # all about equally loud, whatever plays: tests/listening.py measures it, tests/test_profiles.py watches over it
        "movie": profile(center=.8, surround=1, bass=1, dialog=2, loudness=True, gains=gains(RL=1, RR=1)),      # voices from the screen, the room around it
        "gaming": profile(center=.5, surround=1, dialog=1, treble=2, gains=gains(RL=2, RR=2)),                  # hear where something comes from, no extra bass over it
        "music": profile(center=.3, surround=1, bass=1, treble=1, loudness=True, gains=gains(RL=1, RR=1)),      # a wide stereo stage, its ambience behind you
        "party": profile(upmix="all", center=.5, surround=.8, bass=2, treble=2, gains=gains(FL=-1, FR=-1, FC=-1, LFE=-4, RL=-1, RR=-1)),    # the same everywhere. The bass of five speakers adds up in the subwoofer, hence -4
        "night": profile(center=.7, surround=1, lfe=6, dialog=2, loudness=True, night=2, gains=gains(FC=1, RL=2, RR=2)),                    # full and warm, but nothing jumps out
    },
    "eq_presets": {},                     # your own, see presets.py
    "room": {"width": 4.5, "depth": 4.0, "listener": [2.25, 2.6], "level_compensation": True,
             "speakers": {"FL": [1.0, .4], "FR": [3.5, .4], "FC": [2.25, .35], "LFE": [.5, .4], "RL": [.8, 3.6], "RR": [3.7, 3.6]}},
    "voice": EMPTY,                       # microphone for Home Assistant, see voice.py. Only changed there, never through /api/set
    "calibration": None,                  # result of the measurement with the phone, see calibration.py. The drawing stays untouched
    "lipsync": 0, "trims": {s: 0 for s in KINDS},
    "display": {"timeout": 8, "brightness": 5, "on_change": False},
    "map": None,                          # order of the outputs, None = as the card reports them
    "setup": {"done": False, "step": "language"},
    "ir": {}, "mqtt": {"host": "", "port": 1883, "user": "", "password": ""},
}

OLD_PROFILES = {"Film": "movie", "Gaming": "gaming", "Musik": "music", "Party": "party", "Nacht": "night"}
OLD_STEPS = {"wlan": "wifi", "karte": "card", "boxen": "speakers", "raum": "room", "pegel": "levels", "fernbedienung": "remote", "fertig": "done"}
def upgrade(c):
    """Brings the settings of an older version up to date, step by step."""
    if c.get("schema", 1) < 2: c = english(c)
    if c.get("schema", 1) < 3:                            # "auto" was a source. Whoever had chosen a fixed one keeps it
        auto = c.get("source", "auto") == "auto"; c = {**c, "auto_source": auto, "source": "tv" if auto else c["source"], "schema": 3}
    if c["schema"] < 5:                                   # the equalizer has sliders now. Loaded presets move along, curves of your own stay as they are
        c = {**c, "schema": 5, "profiles": {k: presets.renew(p) for k, p in c.get("profiles", DEFAULT["profiles"]).items()}}
    if c["schema"] < 6:                                   # the built-in profiles got better settings, twice. Whoever changed one keeps it as it is
        old = first_profiles(), second_profiles()
        c = {**c, "schema": 6, "profiles": {k: copy.deepcopy(DEFAULT["profiles"][k]) if any({**profile(), **p} == o.get(k) for o in old) else p for k, p in c.get("profiles", DEFAULT["profiles"]).items()}}
    return c
def english(c):
    """Up to version 1.4 everything was German and the built-in profiles had German names. Nothing is lost: names are mapped, your own profiles stay."""
    names = {}
    for k in c.get("profiles", {}):
        n = OLD_PROFILES.get(k) or (f"{k} 2" if builtin(k) else k)          # your own profile may be called like a built-in one
        while n in names.values(): n += " 2"
        names[k] = n
    c = {"language": "de", **c, "schema": 2}
    if names: c["profiles"] = {names[k]: v for k, v in c["profiles"].items()}
    if "profile" in c: c["profile"] = names.get(c["profile"]) or OLD_PROFILES.get(c["profile"], c["profile"])
    if "step" in c.get("setup", {}): c["setup"] = {**c["setup"], "step": OLD_STEPS.get(c["setup"]["step"], c["setup"]["step"])}
    return c

def num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise Err("error.range", low=lo, high=hi)
    return v

def check_profile(p):
    if p["upmix"] not in ("stereo", "all", "matrix"): raise Err("error.value", field="upmix")
    if num(p["crossover"], 0, 300) and p["crossover"] < 40: raise Err("error.value", field="crossover")
    num(p["lfe"], -20, 12); num(p["center"], 0, 1); num(p["surround"], 0, 1)
    num(p["bass"], -10, 10); num(p["treble"], -10, 10); num(p["dialog"], 0, 9)
    if p["night"] not in (0, 1, 2, 3) or isinstance(p["night"], bool): raise Err("error.value", field="night")
    if num(p["subsonic"], 0, 60) and p["subsonic"] < 15: raise Err("error.value", field="subsonic")
    if not isinstance(p["loudness"], bool) or not isinstance(p["sub_invert"], bool): raise Err("error.value", field="loudness, sub_invert")
    if set(p) != set(profile()) or set(p["gains"]) != set(CH) or set(p["eq"]) != set(CH): raise Err("error.value", field="sound")
    for c in CH:
        num(p["gains"][c], -24, 12)
        if not isinstance(p["eq"][c], list) or len(p["eq"][c]) > NEQ: raise Err("error.eq_bands", n=NEQ)
        for b in p["eq"][c]:
            b.setdefault("t", 0)                                 # 0 bell, 1 everything below, 2 everything above
            if set(b) != {"f", "g", "q", "t"} or b["t"] not in (0, 1, 2) or isinstance(b["t"], bool): raise Err("error.value", field="eq")
            num(b["f"], 20, 20000); num(b["g"], -15, 12); num(b["q"], .2, 10)

def check_room(r):
    num(r["width"], 1, 20); num(r["depth"], 1, 20)
    if set(r["speakers"]) != set(CH): raise Err("error.value", field="speakers")
    for x, y in [r["listener"], *r["speakers"].values()]: num(x, 0, r["width"]); num(y, 0, r["depth"])

def alignment(room):
    """Distance -> delay (the nearest speaker waits for the farthest) and level compensation."""
    lx, ly = room["listener"]
    d = {c: max(.2, math.hypot(x - lx, y - ly)) for c, (x, y) in room["speakers"].items()}
    far = max(d.values())
    return {c: {"distance": round(v, 2), "delay": round((far - v) / SOUND * 1000, 2),
                "gain": round(20 * math.log10(v / far), 2) if room["level_compensation"] else 0.0} for c, v in d.items()}

def tuned(cfg, bypass=False):
    """What the speakers really get: from the measurement if there is one and it is switched on, otherwise from the drawing."""
    al = alignment(cfg["room"]); m = cfg["calibration"]; use = bool(m and m["on"] and not bypass); invert = cfg["profiles"][cfg["profile"]]["sub_invert"]
    for c, a in al.items():
        a["polarity"] = -1 if c == "LFE" and invert else 1; a["measured"] = use; a["filters"] = m["filters"][c] if m else []
        if not use: continue
        a["delay"] = m["delays"][c]
        if m["gains"][c] is not None: a["gain"] = m["gains"][c]
        if m["polarity"][c]: a["polarity"] = m["polarity"][c]
        if m.get("distances") and c in m["distances"]: a["distance"] = m["distances"][c]
    return al

def check_mqtt(m):
    if set(m) != {"host", "port", "user", "password"}: raise Err("error.value", field="mqtt")
    if not all(isinstance(m[k], str) and len(m[k]) <= 200 for k in ("host", "user", "password")): raise Err("error.value", field="mqtt")
    if m["host"] and not re.fullmatch(r"[A-Za-z0-9.:_-]+", m["host"]): raise Err("error.mqtt_host")
    if isinstance(m["port"], bool) or not isinstance(m["port"], int) or not 1 <= m["port"] <= 65535: raise Err("error.value", field="port")

def check_display(d):
    if set(d) != set(DEFAULT["display"]) or not isinstance(d["on_change"], bool): raise Err("error.value", field="display")
    if num(d["timeout"], 3, 60) != int(d["timeout"]) or num(d["brightness"], 1, 10) != int(d["brightness"]): raise Err("error.value", field="display")

def check_return(v):
    if num(v, *RETURN) != int(v): raise Err("error.value", field="auto_return")
    return int(v)

def check_map(m):
    if m is not None and (not isinstance(m, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in m) or sorted(m) != list(range(6))): raise Err("error.value", field="map")

def percent_to_db(p, max_db): return -90.0 if p <= 0 else max_db - (100 - p) * .5

class Engine:
    def __init__(self, path): self.path, self.r, self.w, self.lock = path, None, None, asyncio.Lock()
    async def send(self, *lines):
        async with self.lock:
            try:
                if not self.w: self.r, self.w = await asyncio.wait_for(asyncio.open_unix_connection(self.path), 2)
                out = []
                for l in lines:
                    self.w.write((l + "\n").encode()); await self.w.drain()
                    a = await asyncio.wait_for(self.r.readline(), 2)
                    if not a: raise ConnectionError
                    out.append(json.loads(a))
                return out
            except (OSError, asyncio.TimeoutError, ConnectionError, json.JSONDecodeError):
                if self.w: self.w.close()
                self.r = self.w = None
                return None

class Control:
    def __init__(self, cfg_path=CONFIG, sock=SOCKET):
        self.path, self.engine, self.cfg = Path(cfg_path), Engine(sock), copy.deepcopy(DEFAULT)
        self.quiet = {}; self.last_key = None; self.applied_mqtt = None
        self.status, self.clients, self.online, self.mqtt, self.learn, self._save = {}, set(), False, None, None, None
        self.test = None; self.test_task = None; self.compare = self.bypass = False; self.compare_task = None; self.sent = []; self.sent_to = None; self.push_lock = asyncio.Lock()
        self.volume = Volumes(self); self.now = NowPlaying(self); self.spotify = Spotify(self); self.select = Sources(self); self.front = Front(self); self.net = Net(self); self.measuring = Measuring(self); self.update = Updates(self); self.bt = Bluetooth(self); self.streams = Streams(self); self.voice = Voice(self); other = keep_config(self.path)
        if self.path.exists():
            # Whoever already has a configuration isn't sent through the wizard again
            try: self.cfg.update({"setup": {"done": True, "step": "done"}, **upgrade(json.loads(self.path.read_text()))})
            except (OSError, ValueError, AttributeError, TypeError) as e: print("Configuration unreadable, using defaults:", e)
            for k in ("display", "trims"): self.cfg[k] = {**DEFAULT[k], **self.cfg[k]}       # carried over from older versions
            for p in self.cfg["profiles"].values():
                for k, v in profile().items(): p.setdefault(k, v)
                for bands in p["eq"].values():
                    for b in bands: b.setdefault("t", 0)
            if self.cfg["calibration"] is not None and not calibration.check(self.cfg["calibration"]): self.cfg["calibration"] = None
        elif os.environ.get("PISURROUND_LANG") in i18n.CODES: self.cfg["language"] = os.environ["PISURROUND_LANG"]       # install.sh --lang=
        if self.cfg["language"] not in i18n.CODES: self.cfg["language"] = i18n.DEFAULT
        if not isinstance(self.cfg["auto_source"], bool): self.cfg["auto_source"] = True
        if not isinstance(self.cfg["chimes"], bool): self.cfg["chimes"] = True
        self.select.load(); self.voice.load()
        try: check_return(self.cfg["auto_return"])
        except ValueError: self.cfg["auto_return"] = DEFAULT["auto_return"]
        i18n.use(self.cfg["language"])
        # fixed id by which Home Assistant recognises the device
        self.new_id = "id" not in self.cfg or other; self.cfg.setdefault("id", uuid.uuid4().hex)
        self.cfg["volume"] = min(self.cfg["volume"], 40)      # never start loud

    def sources(self):
        """Everything that can be selected right now, in order: {"id", "kind", "name", "active"}. See sources.py."""
        return self.select.list()

    def save(self):
        if self._save: self._save.cancel()
        self._save = asyncio.get_running_loop().call_later(1, self.write)
    def write(self):
        self._save = None; self.path.parent.mkdir(parents=True, exist_ok=True)
        t = self.path.with_suffix(".tmp"); fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.select.stored(), f, ensure_ascii=False, indent=1)
            f.flush(); os.fsync(f.fileno())
        os.replace(t, self.path)
        # this is how the engine plays after the next power-on, never loud
        q = self.path.with_name(START); t = q.with_suffix(".tmp"); t.write_text("\n".join(self.commands(start=True)) + "\n"); os.replace(t, q)

    def commands(self, start=False):
        c = self.cfg; volume = min(c["volume"], 40) if start else c["volume"]; p = c["profiles"][c["profile"]]; al = tuned(c, self.bypass and not start)
        out = [f"maxvolume {c['max_db']}", f"volume {percent_to_db(volume, c['max_db'])}", f"mute {int(c['mute'])}", f"chimes {int(c['chimes'])}",
               f"source {self.select.command(start)}", f"upmix {p['upmix']}", f"crossover {p['crossover']}", f"lfe {p['lfe']}",
               f"center {p['center']}", f"surround {p['surround']}",
               f"bass {p['bass']}", f"treble {p['treble']}", f"dialog {p['dialog']}", f"loudness {int(p['loudness'])}", f"night {p['night']}",
               f"subsonic {p['subsonic']}", f"eqoff {int(self.compare and not start)}", f"lipsync {c['lipsync']}", f"corroff {int(not (c['calibration'] and c['calibration']['on'] and c['calibration']['filters_on']) or self.bypass and not start)}"]
        if c["map"]: out.append("map " + ",".join(map(str, c["map"])))
        out += [f"trim {s} {v}" for s, v in c["trims"].items()]
        for ch in CH:
            out += [f"gain {ch} {max(-24, min(12, p['gains'][ch] + al[ch]['gain'])):.2f}", f"delay {ch} {al[ch]['delay']}", f"polarity {ch} {al[ch]['polarity']}"]
            for i in range(calibration.NCORR):
                b = al[ch]["filters"][i] if i < len(al[ch]["filters"]) else None
                out.append(f"corr {ch} {i} 1 {b['f']} {b['g']} {b['q']}" if b else f"corr {ch} {i} 0 100 0 1")
            for i in range(NEQ):
                b = p["eq"][ch][i] if i < len(p["eq"][ch]) else None
                out.append(f"eq {ch} {i} 1 {b['f']} {b['g']} {b['q']} {b['t']}" if b else f"eq {ch} {i} 0 1000 0 1")
        return out
    async def push(self, save=True):
        """Sends only what changed. After a new connection, everything."""
        async with self.push_lock:
            self.bt.route(); cmds = self.commands(); same = self.engine.w and self.engine.w is self.sent_to and len(cmds) == len(self.sent)
            new = [c for i, c in enumerate(cmds) if not same or c != self.sent[i]]
            if new:
                ans = await self.engine.send(*new); self.online = ans is not None
                self.sent, self.sent_to = (cmds, self.engine.w) if ans else ([], None)
                if ans and not all(a["ok"] for a in ans): print("Engine rejects commands:", [c for c, a in zip(new, ans) if not a["ok"]])
        if save: self.save()
        await self.broadcast()

    def public(self):
        c = copy.deepcopy(self.cfg); c["mqtt"]["password"] = bool(c["mqtt"]["password"]); del c["voice"]
        return {"id": c.pop("id"), "version": VERSION, "languages": i18n.names(), "config": c, "eq_presets": presets.EQ, "changed": c["profile"] in DEFAULT["profiles"] and c["profiles"][c["profile"]] != DEFAULT["profiles"][c["profile"]], "alignment": tuned(c), "measure": self.measuring.public(), "sources": self.sources(), "status": self.select.status(), "online": self.online,
                "learn": self.learn, "test": self.test, "track": self.now.current(), "compare": self.compare, "bypass": self.bypass, "actions": ACTIONS, "net": self.net.public(), "update": self.update.public(), "bluetooth": self.bt.public(), "spotify": self.spotify.public(), "voice": self.voice.public(), "mic": self.voice.live(), "debug": debug.on(), "streams": list(self.streams.paths),
                "homeassistant": {"integration": any(v == "homeassistant" for v in self.quiet.values()), "mqtt": bool(self.mqtt and self.mqtt.up)}}
    async def _send(self, group, msg):
        async def one(ws):
            try: await asyncio.wait_for(ws.send_str(msg), 1)
            except Exception: group.pop(ws, None) if isinstance(group, dict) else group.discard(ws)
        if group: await asyncio.gather(*(one(w) for w in list(group)))
    async def broadcast(self, full=True):
        """Browsers get levels all the time, "quiet" clients (Home Assistant) only real changes."""
        s = self.select.status(); key = (self.online, *(s.get(k) for k in ("source", "active", "tv_format", "out_open", "tv_open", "held")), json.dumps(self.sources()), json.dumps(self.now.current()))
        changed = key != self.last_key; self.last_key = key
        if full or changed:
            msg = json.dumps(self.public()); await self._send(self.quiet, msg)
            await self._send(self.clients, msg)
        else: await self._send(self.clients, json.dumps({"status": s, "online": self.online, "mic": self.voice.live()}))
        if self.mqtt: self.mqtt.publish_state()
        self.front.menu.changed(); self.volume.step()

    def restart_mqtt(self):
        m = dict(self.cfg["mqtt"])
        if m == self.applied_mqtt: return
        self.applied_mqtt = m
        if self.mqtt: asyncio.get_running_loop().run_in_executor(None, self.mqtt.stop); self.mqtt = None
        if m["host"]:
            try: self.mqtt = Mqtt(self)
            except Exception as e: print("MQTT off:", e)

    async def patch(self, d, settle=0):
        """Partial change; everything is checked first, then applied."""
        n = copy.deepcopy(self.cfg)
        for k, v in d.items():
            if k == "volume": n[k] = num(v, 0, 100)
            elif k == "max_db": n[k] = num(v, -40, MAX_DB)
            elif k == "mute":
                if not isinstance(v, bool): raise Err("error.value", field="mute")
                n[k] = v
            elif k == "source":
                if v == "auto": n["auto_source"] = True          # up to 2.x this was a source, old automations still send it
                elif v == "bluetooth" and v not in self.select.ids() and (s := self.select.of_kind(v)): n[k] = s          # whoever is connected
                elif v not in self.select.ids() and v != "media": raise Err("error.value", field="source")
                else: n[k] = v
            elif k == "auto_source":
                if not isinstance(v, bool): raise Err("error.value", field="auto_source")
                n[k] = v
            elif k == "chimes":
                if not isinstance(v, bool): raise Err("error.value", field="chimes")
                n[k] = v
            elif k == "auto_return": n[k] = check_return(v)
            elif k == "profile":
                n[k] = self.find_profile(n, v)
            elif k == "sound":                                   # change the active profile
                p = n["profiles"][n["profile"]]
                for a, b in v.items():
                    if a in ("gains", "eq"): p[a].update(b)
                    elif a in p: p[a] = b
                    else: raise Err("error.unknown", field=a)
                check_profile(p)
            elif k == "save_profile":
                name = str(v).strip()[:30]; name = builtin(name) or name
                if not re.fullmatch(r"[\w \-+.]+", name) or len(n["profiles"]) >= 20: raise Err("error.profile_name")
                n["profiles"][name] = copy.deepcopy(n["profiles"][n["profile"]]); n["profile"] = name
            elif k == "delete_profile":
                v = self.find_profile(n, v)
                if len(n["profiles"]) < 2: raise Err("error.last_profile")
                del n["profiles"][v]; n["profile"] = n["profile"] if n["profile"] != v else next(iter(n["profiles"]))
            elif k == "reset_profile":
                v = self.find_profile(n, v)
                if v not in DEFAULT["profiles"]: raise Err("error.profile")
                n["profiles"][v] = copy.deepcopy(DEFAULT["profiles"][v])
            elif k == "save_eq": presets.save(n, v)
            elif k == "load_eq": presets.load(n, v)
            elif k == "delete_eq": presets.delete(n, v)
            elif k == "room":
                r = n["room"]; r.update({a: b for a, b in v.items() if a != "speakers"}); r["speakers"].update(v.get("speakers", {}))
                if set(r) != set(DEFAULT["room"]): raise Err("error.value", field="room")
                for q in [r["listener"], *r["speakers"].values()]: q[0] = min(q[0], r["width"]); q[1] = min(q[1], r["depth"])
                check_room(r)
            elif k == "calibration":                             # switch on or off, or forget it (None)
                if v is None: n[k] = None
                elif not n[k] or set(v) - {"on", "filters_on"} or not all(isinstance(x, bool) for x in v.values()): raise Err("error.value", field="calibration")
                else: n[k].update(v)
            elif k == "name":
                v = str(v).strip()
                if not re.fullmatch(r"[\w \-+.]{1,30}", v): raise Err("error.name")
                n[k] = v
            elif k == "language":
                if v not in i18n.CODES: raise Err("error.language")
                n[k] = v
            elif k == "mqtt":                                    # without "password" the old one stays, unless the address is new
                if "password" not in v and any(q in v and v[q] != n[k][q] for q in ("host", "port")): v = {**v, "password": ""}
                n[k].update(v); check_mqtt(n[k])
            elif k == "lipsync": n[k] = num(v, 0, 200)
            elif k == "trims":
                n[k].update(v)
                if set(n[k]) != set(KINDS): raise Err("error.value", field="trims")
                for q in n[k].values(): num(q, -12, 12)
            elif k == "display": n[k].update(v); check_display(n[k])
            elif k == "map": check_map(v); n[k] = v
            elif k == "setup":
                if set(v) - {"done", "step"} or not isinstance(v.get("done", False), bool) or v.get("step", "name") not in STEPS: raise Err("error.value", field="setup")
                n[k].update(v)
            elif k == "ir_remove": n["ir"].pop(v, None)
            else: raise Err("error.unknown", field=k)
        if "volume" in d and d["volume"] > self.cfg["volume"] and "mute" not in d: n["mute"] = False
        chime = n["chimes"] and not self.cfg["chimes"]; self.cfg = n
        if d.get("source", "auto") != "auto": self.select.picked()
        elif "source" in d or "auto_source" in d: self.select.release()          # turning it on again also ends a hold
        if "language" in d:
            i18n.use(n["language"])
            if self.mqtt and self.mqtt.up: self.mqtt.discovery()
        if "mqtt" in d: self.restart_mqtt()
        if "name" in d and self.net.w: asyncio.ensure_future(self.rename())
        await self.push()
        if chime: await self.chime("connect")                    # this is what they sound like
        if d.get("source", "auto") != "auto": self.bt.chosen(settle)

    @staticmethod
    def find_profile(cfg, v):
        """Built-in profiles also answer to their translated names, so automations with "Night" or "Nacht" work."""
        if not isinstance(v, str): raise Err("error.profile")
        if v in cfg["profiles"]: return v
        if (k := builtin(v)) in cfg["profiles"]: return k
        raise Err("error.profile")

    async def rename(self):
        """AirPlay, Spotify and Bluetooth use the name of the device (only in the image, where the helper may do that)."""
        try: await self.net.request("name", name=self.cfg["name"])
        except ValueError as e: print("Name:", e)

    async def action(self, a, here=False):
        """here: somebody at the device (or debug mode). Only then does picking Bluetooth open pairing, see docs/bluetooth.md."""
        c = self.cfg
        if a in ("volume_up", "volume_down"): await self.patch({"volume": max(0, min(100, c["volume"] + (2 if a == "volume_up" else -2)))})
        elif a == "mute": await self.patch({"mute": not c["mute"]})
        elif a == "night": await self.patch({"sound": {"night": 0 if c["profiles"][c["profile"]]["night"] else 2}})
        elif a == "next_source": l = self.select.ids(); await self.patch({"source": l[(l.index(c["source"]) + 1) % len(l) if c["source"] in l else 0]}, settle=SETTLE); here and self.bt.later(self.bt.invite_later())
        elif a == "next_profile": l = list(c["profiles"]); await self.patch({"profile": l[(l.index(c["profile"]) + 1) % len(l)]})
        elif a == "source_auto": await self.patch({"auto_source": True})          # learned with an older version
        elif a.startswith("source_") and a[7:] in KINDS:
            if s := self.select.of_kind(a[7:]): await self.patch({"source": s}); here and self.bt.invite()
        else: raise Err("error.unknown", field="action")

    async def chime(self, name):
        """The engine knows whether they are switched on, and plays none while measuring."""
        await self.engine.send(f"chime {name}")
    async def testtone(self, ch):
        if ch not in CH and ch != "off": raise Err("error.value", field="channel")
        if self.measuring.playing:
            if ch == "off": return
            raise Err("measure.error.busy")
        if self.test_task: self.test_task.cancel(); self.test_task = None
        await self.engine.send(f"test {ch}"); self.test = None if ch == "off" else ch
        if self.test:
            async def stop(): await asyncio.sleep(8); self.test_task = None; await self.testtone("off")
            self.test_task = asyncio.create_task(stop())
        await self.broadcast()

    async def set_compare(self, on, what="sound"):
        """Turn off equalizer and tone controls (sound) or the result of the measurement (room) briefly, to compare. Ends by itself after 30 s."""
        if not isinstance(on, bool) or what not in ("sound", "room"): raise Err("error.value", field="on")
        if self.compare_task: self.compare_task.cancel(); self.compare_task = None
        self.compare, self.bypass = on and what == "sound", on and what == "room"
        if on:
            async def stop(): await asyncio.sleep(30); self.compare_task = None; await self.set_compare(False)
            self.compare_task = asyncio.create_task(stop())
        await self.push(save=False)

    async def poll(self):
        while True:
            a = await self.engine.send("status"); was = self.online; self.online = a is not None
            if a: self.status = a[0]
            moved = self.select.step(); self.volume.step()
            if self.online and (moved or not was or self.engine.w is not self.sent_to): await self.push(save=False)       # another source, or the engine (re)started
            elif self.clients or self.quiet or self.mqtt or was != self.online: await self.broadcast(full=was != self.online)
            await asyncio.sleep(.2 if self.clients or self.volume.busy() else 1)

    async def inputs(self):
        """Knobs and IR receiver as Linux input devices."""
        try: import evdev
        except ImportError: print("python3-evdev is missing: knobs and IR are off"); return
        e = evdev.ecodes; open_ = {}
        async def reader(dev):
            down = 0; holding = None; last = ("", 0)
            try:
                async for ev in dev.async_read_loop():
                    # axes and keys are assigned in config.txt so that both knobs are distinct
                    if ev.type == e.EV_REL and ev.value:
                        if ev.code == e.REL_WHEEL: await self.front.menu.turn(1 if ev.value > 0 else -1)
                        else: await self.action("volume_up" if ev.value > 0 else "volume_down")
                    elif ev.type == e.EV_KEY and ev.code in (e.KEY_MENU, e.KEY_MUTE) and re.search("button|gpio.key", dev.name, re.I):
                        if ev.value == 1:
                            down = time.monotonic()
                            # a long press acts while holding, not on release
                            async def hold(code=ev.code):
                                nonlocal down
                                await asyncio.sleep(.7)
                                if down: down = 0; await (self.front.menu.long() if code == e.KEY_MENU else self.action("next_profile"))
                            holding = asyncio.create_task(hold())
                        elif ev.value == 0:
                            if holding: holding.cancel()
                            if down: down = 0; await (self.front.menu.press() if ev.code == e.KEY_MENU else self.action("mute"))
                    elif ev.type == e.EV_MSC and ev.code == e.MSC_SCAN:
                        code = hex(ev.value & 0xffffffff); now = time.monotonic()
                        if self.learn: self.cfg["ir"][code] = self.learn; self.learn = None; last = (code, now + .6); self.save(); await self.broadcast(); continue
                        a = self.cfg["ir"].get(code)
                        # allow repeats for the volume only
                        if a and (a.startswith("volume") or code != last[0] or now - last[1] > .4): 
                            if now >= last[1]: await self.action(a, here=True)
                        last = (code, max(now, last[1]))
            except OSError: pass
            finally: open_.pop(dev.path, None)
        while True:
            for path in evdev.list_devices():
                if path in open_: continue
                try: d = evdev.InputDevice(path)
                except OSError: continue
                # Bluetooth (bus 5) never counts: BlueZ creates input devices that carry the name of the phone, and "button" would be the menu knob
                if d.info.bustype != 5 and re.search(r"rotary|gpio|ir[_ -]|button", d.name, re.I): open_[path] = asyncio.create_task(reader(d))
                else: d.close()
            await asyncio.sleep(5)

class Mqtt:
    """Home Assistant finds the device by itself through MQTT discovery."""
    def __init__(self, ctl):
        import paho.mqtt.client as m
        self.c, self.loop, cfg = ctl, asyncio.get_running_loop(), ctl.cfg["mqtt"]; self.last = {}; self.up = False
        self.cl = m.Client(m.CallbackAPIVersion.VERSION2, client_id="pisurround") if hasattr(m, "CallbackAPIVersion") else m.Client("pisurround")
        if cfg["user"]: self.cl.username_pw_set(cfg["user"], cfg["password"])
        self.cl.will_set("pisurround/online", "offline", retain=True)
        self.cl.on_connect = lambda c, u, f, rc, *a: self.connected(rc); self.cl.on_disconnect = lambda *a: self.flag(False); self.cl.on_message = lambda cl, u, msg: self.message(msg.topic, msg.payload.decode("utf8", "replace"))
        self.cl.connect_async(cfg["host"], cfg["port"]); self.cl.loop_start()
    def entities(self):
        """Names follow the language, ids and values never do."""
        t = lambda k: i18n.t("mqtt." + k)
        return {("number", "volume"): dict(name=t("volume"), min=0, max=100, step=1, unit_of_measurement="%", icon="mdi:volume-high"),
                ("switch", "mute"): dict(name=t("mute"), icon="mdi:volume-off"),
                ("select", "source"): dict(name=t("source"), options=list(self.options().values()), icon="mdi:import"),
                ("switch", "auto_source"): dict(name=t("auto_source"), icon="mdi:import"),
                ("select", "profile"): dict(name=t("profile"), options=list(self.c.cfg["profiles"]), icon="mdi:tune"),
                ("sensor", "active_source"): dict(name=t("active_source")), ("sensor", "format"): dict(name=t("format"))}
    def options(self):
        """Ids for the built-in sources, names for Bluetooth devices."""
        return labels(self.c.sources(), str)
    def listed(self): return list(self.c.cfg["profiles"]), list(self.options().values())
    def flag(self, up):
        self.up = up; self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self.c.broadcast()))
    def stop(self):
        self.cl.on_disconnect = None; self.cl.publish("pisurround/online", "offline", retain=True); self.cl.disconnect(); self.cl.loop_stop()
    def connected(self, rc):
        if getattr(rc, "is_failure", rc not in (0, None)): print("MQTT refused:", rc); return
        self.flag(True); self.last = {}; self.loop.call_soon_threadsafe(self.discovery); self.cl.subscribe("pisurround/set/#"); self.cl.publish("pisurround/online", "online", retain=True)
    def discovery(self):
        dev = {"identifiers": ["pisurround"], "name": self.c.cfg["name"], "model": "PiSurround 5.1"}
        for (kind, key), e in self.entities().items():
            d = dict(e, unique_id=f"pisurround_{key}", object_id=f"pisurround_{key}", device=dev, availability_topic="pisurround/online", state_topic=f"pisurround/state/{key}")
            if kind != "sensor": d["command_topic"] = f"pisurround/set/{key}"
            self.cl.publish(f"homeassistant/{kind}/pisurround/{key}/config", json.dumps(d), retain=True)
        self.names = self.listed(); self.publish_state()
    def publish_state(self):
        c, s, names = self.c.cfg, self.c.select.status(), self.options()
        if getattr(self, "names", None) not in (None, self.listed()): self.discovery(); return
        for k, v in {"volume": round(c["volume"]), "mute": "ON" if c["mute"] else "OFF", "source": names.get(c["source"], c["source"]), "auto_source": "ON" if c["auto_source"] else "OFF", "profile": c["profile"],
                     "active_source": names.get(s["source"], s["source"]), "format": s.get("tv_format", "?")}.items():
            if self.last.get(k) != v: self.last[k] = v; self.cl.publish(f"pisurround/state/{k}", str(v), retain=True)
    def parse(self, topic, v):
        k = topic.rsplit("/", 1)[-1]
        return {"volume": lambda: float(v), "mute": lambda: v == "ON", "source": lambda: v, "auto_source": lambda: v == "ON", "profile": lambda: v}[k](), k
    def message(self, topic, v):
        try: val, k = self.parse(topic, v)
        except (KeyError, ValueError): return
        async def go():
            try: await self.c.patch({k: next((i for i, n in self.options().items() if n == val), val) if k == "source" else val})
            except ValueError as e: print("MQTT:", e)
        asyncio.run_coroutine_threadsafe(go(), self.loop)

TASKS = web.AppKey("tasks", list)

def make_app(ctl, background=True):
    st = Path(__file__).parent / "static"
    @web.middleware
    async def guard(req, handler):
        if req.method == "GET" and (to := ctl.net.foreign(req.host)): return web.Response(status=302, headers={"Location": to, "Cache-Control": "no-store"})
        # Other websites must not be able to control the device through the browser
        if req.method != "GET" and req.content_type != {"/api/measure/recording": "audio/wav", "/api/update/file": "application/octet-stream"}.get(req.path, "application/json"): raise web.HTTPUnsupportedMediaType()
        o = req.headers.get("Origin")
        if o and o.split("//")[-1] != req.host: raise web.HTTPForbidden()
        try: return await handler(req)
        except Err as e: return web.json_response({"ok": False, "error": e.text(), "code": e.code}, status=400)
        except (ValueError, KeyError, TypeError, AttributeError): return web.json_response({"ok": False, "error": i18n.t("error.request"), "code": "error.request"}, status=400)
    app = web.Application(middlewares=[guard], client_max_size=65536)
    async def _file(f): return web.FileResponse(f, headers={"Cache-Control": "no-cache"})
    async def index(r): return await _file(st / "index.html")
    async def nothing(r): raise web.HTTPNotFound()          # in the hotspot this also catches addresses like /generate_204
    async def lang(r):
        if r.match_info["code"] not in i18n.CODES: raise web.HTTPNotFound()
        return web.FileResponse(i18n.DIR / f"{r.match_info['code']}.json", headers={"Cache-Control": "no-cache"})
    async def state(r): return web.json_response(ctl.public())
    async def patch(r):
        d = await r.json(); await ctl.patch(d)
        if "source" in d and debug.on(): ctl.bt.invite()
        return web.json_response({"ok": True})
    async def action(r): await ctl.action((await r.json())["action"], here=debug.on()); return web.json_response({"ok": True})
    async def test(r): await ctl.testtone((await r.json())["channel"]); return web.json_response({"ok": True})
    async def compare(r): d = await r.json(); await ctl.set_compare(d["on"], d.get("what", "sound")); return web.json_response({"ok": True})
    async def learn(r):
        a = (await r.json())["action"]
        if a is not None and a not in ACTIONS: raise Err("error.unknown", field="action")
        ctl.learn = a; await ctl.broadcast(); return web.json_response({"ok": True})
    async def net(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        d = await r.json(); op = d.pop("op", None); d.pop("id", None)
        if op not in WEB: raise Err("net.error.unknown_request")
        a = await ctl.net.request(op, **d); a.pop("id", None); return web.json_response(a)
    async def update(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        return web.json_response({"ok": True, **await ctl.update.web(await r.json())})
    async def bluetooth(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        await ctl.bt.web(await r.json()); return web.json_response({"ok": True})
    async def spotify(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        return web.json_response({"ok": True, **await ctl.spotify.web(await r.json())})
    async def voice(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        return web.json_response({"ok": True, **await ctl.voice.web(await r.json())})
    async def voice_stream(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        return await ctl.voice.stream(r)
    async def debug_mode(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        await debug.web(ctl, await r.json()); return web.json_response({"ok": True})
    async def update_file(r):
        if not own_host(r.host): raise web.HTTPForbidden()
        await ctl.update.receive(r.headers.get("X-Ticket"), r.content_length, r.content.iter_chunked(1 << 17)); return web.json_response({"ok": True})
    async def cover(r):
        c = ctl.now.covers.get(r.match_info["id"])
        if not c: raise web.HTTPNotFound()
        return web.Response(body=c[0], content_type=c[1], headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"})
    async def health(r): return web.json_response({"ok": True, "version": VERSION})
    async def ws(r):
        s = web.WebSocketResponse(heartbeat=20); await s.prepare(r); 
        who = r.query.get("client"); await s.send_json(ctl.public())
        if who: ctl.quiet[s] = who; await ctl.broadcast()
        else: ctl.clients.add(s)
        try:
            async for _ in s: pass
        finally: ctl.clients.discard(s); ctl.quiet.pop(s, None)
        if who: await ctl.broadcast()
        return s
    app.add_routes(ctl.measuring.routes())
    page = lambda n: lambda r: _file(st / n)
    app.add_routes([web.get("/" + n, page(n)) for n in ("core.js", "home.js", "sound.js", "device.js", "bluetooth.js", "spotify.js", "voice.js", "room.js", "setup.js", "app.js")])
    app.add_routes([web.get("/", index), web.get("/lang/{code}.json", lang), web.get("/api/state", state), web.get("/api/cover/{id}", cover), web.post("/api/set", patch), web.post("/api/action", action),
                    web.post("/api/test", test), web.post("/api/learn", learn), web.post("/api/compare", compare), web.post("/api/net", net), web.post("/api/update", update), web.post("/api/bluetooth", bluetooth), web.post("/api/spotify", spotify), web.post("/api/voice", voice), web.get("/api/voice/stream", voice_stream), web.post("/api/debug", debug_mode), web.post("/api/update/file", update_file), web.get("/api/health", health), web.get("/ws", ws), web.get("/api/stream", ctl.streams.handle), web.get("/{rest:.*}", nothing)])
    async def start(app):
        app[TASKS] = [asyncio.create_task(ctl.poll()), asyncio.create_task(ctl.inputs()), asyncio.create_task(ctl.front.run()), asyncio.create_task(ctl.now.run()), asyncio.create_task(ctl.net.run()), asyncio.create_task(ctl.bt.run()), asyncio.create_task(ctl.bt.scan()), asyncio.create_task(ctl.update.run()), asyncio.create_task(ctl.update.auto()), asyncio.create_task(ctl.spotify.run()), asyncio.create_task(ctl.spotify.listen()), asyncio.create_task(ctl.spotify.auto()), asyncio.create_task(ctl.voice.run())]
        if ctl.new_id: ctl.save()
        ctl.restart_mqtt()
    async def stop(app):
        for t in app[TASKS]: t.cancel()
        await ctl.measuring.close(); ctl.streams.close(); await ctl.voice.drop()
        await asyncio.gather(*app[TASKS], return_exceptions=True)    # turn the display off cleanly
        for w in [*ctl.clients, *ctl.quiet]: await w.close()
        if ctl.mqtt: ctl.mqtt.stop(); ctl.mqtt = None
        if ctl._save: ctl._save.cancel(); ctl.write()
    if background: app.on_startup.append(start); app.on_shutdown.append(stop)
    return app

def run():
    import socket
    def listen(port):
        """IPv4 and IPv6 on one port."""
        s = socket.create_server(("", port), family=socket.AF_INET6, dualstack_ipv6=True) if socket.has_dualstack_ipv6() else socket.create_server(("", port))
        s.setblocking(False); return s
    async def main(): return make_app(Control())
    ports = [int(p) for p in os.environ.get("PISURROUND_PORT", "8080").split(",")]       # "8080,80" in the image
    web.run_app(main(), sock=[listen(p) for p in ports], access_log=None, print=None)

if __name__ == "__main__": run()
