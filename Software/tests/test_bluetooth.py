"""Bluetooth: several phones, only one is heard, and nobody gets in over the network. BlueZ and the player are simulated."""
import asyncio, importlib.machinery, importlib.util, json, os, re, subprocess, sys, time
import debug
from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer
S = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(S/"control")); sys.dont_write_bytecode = True
import bluetooth as b, front, nearby, pisurround_control as pc

def tool(name): l = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(S/"tools"/name)); m = importlib.util.module_from_spec(importlib.util.spec_from_loader(l.name, l)); l.exec_module(m); return m
A, B, C = "AA:00:00:00:00:01", "AA:00:00:00:00:02", "AA:00:00:00:00:03"; HCI = "/org/bluez/hci0"
ident = lambda mac: "bt_" + mac.replace(":", "").lower(); path = lambda mac: f"{HCI}/dev_{mac.replace(':', '_')}"; v = lambda x: {"type": "v", "data": x}

class Bluez:
    """The part of BlueZ that is used, and a clock of its own."""
    def __init__(self): self.dev, self.open, self.up, self.calls, self.refuse, self.now = {}, False, True, [], set(), 1000.
    def add(self, mac, name="Phone", on=True, paired=True, **k): self.dev[mac] = {"name": name, "on": on, "paired": paired, "sound": "idle", "player": "", "icon": "phone", **k}
    def objects(self):
        o = {HCI: {"org.bluez.Adapter1": {"Alias": v("PiSurround"), "Discoverable": v(self.open), "Pairable": v(self.open)}}}
        for m, d in self.dev.items():
            o[path(m)] = {"org.bluez.Device1": {"Alias": v(d["name"]), "Icon": v(d["icon"]), "Paired": v(d["paired"]), "Connected": v(d["on"]), "UUIDs": v([b.SOURCE] if d.get("audio", True) else [])}}
            if d["on"]: o[path(m) + "/sep1/fd0"] = {"org.bluez.MediaTransport1": {"State": v(d["sound"])}} if d.get("audio", True) else {}
            if d["on"] and d["player"]: o[path(m) + "/player0"] = {"org.bluez.MediaPlayer1": {"Status": v(d["player"]), "Track": v({"Title": v("Song of " + d["name"])})}}
        return o
    async def call(self, p, interface, method, *args, timeout=3):
        if not self.up: return None
        if method == "GetManagedObjects": return json.dumps({"data": [self.objects()]})
        self.calls.append((p, interface, method, *args)); mac = next((m for m in self.dev if (args[1] if args else p).startswith(path(m))), None)
        if method in self.refuse or not mac: return None
        if method == "RemoveDevice": assert p == HCI and args == ("o", path(mac)); del self.dev[mac]
        elif method in ("Connect", "Disconnect"): self.dev[mac].update(on=method == "Connect", sound="idle")
        elif method == "Pause": self.dev[mac].update(sound="idle", player="paused")
        return b"{}"
    def play(self, mac, player="playing"): self.dev[mac].update(sound="active", player=player)
    def stop(self, mac): self.dev[mac].update(sound="idle", player=self.dev[mac]["player"] and "paused")

@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "REQUESTS", tmp_path); monkeypatch.setattr(front, "REQUESTS", tmp_path); monkeypatch.setattr(debug, "FLAG", tmp_path/"nowhere"/"on")
    c = pc.Control(tmp_path/"c.json", str(tmp_path/"no.sock")); z = Bluez(); c.bt.clock = c.select.clock = lambda: z.now; monkeypatch.setattr(c.bt, "call", z.call); c.status = {"source": "bluetooth", "active": True, "playing": ["bluetooth"]}; c.online = True; z.c, z.bt, z.tmp = c, c.bt, tmp_path; z.sent = 0
    async def broadcast(full=True): z.sent += 1
    monkeypatch.setattr(c, "broadcast", broadcast)
    async def pick(i): await c.patch({"source": i} if i is not None else {"auto_source": True})
    z.pick = pick; c.save = lambda: None; monkeypatch.setattr(b, "SWITCH", 0); z.told = []
    async def send(*lines): z.told += lines; return None
    c.engine.send = send
    async def step(s=1):
        for _ in range(s): z.now += 1; await z.bt.tick(); await asyncio.sleep(0)
    z.step = step; z.routed = lambda: (tmp_path/"bluetooth").read_text() if (tmp_path/"bluetooth").exists() else None
    return z
def run(f, *a): asyncio.run(f(*a))

# --- Sources and switching -------------------------------------------------
def test_every_connected_device_is_a_source(rig):
    async def go():
        await rig.step(); assert rig.bt.sources() == [] and [s["id"] for s in rig.c.sources()] == ["tv", "airplay", "spotify", "bluetooth"] and rig.routed() is None
        rig.add(B, "Zoe"); rig.add(A, "Adam"); rig.add(C, "Off", on=False); await rig.step()
        assert rig.bt.sources() == [{"id": ident(A), "name": "Adam", "active": False}, {"id": ident(B), "name": "Zoe", "active": False}] and [s["id"] for s in rig.c.sources()][3:] == [ident(A), ident(B)]
        rig.play(B); await rig.step(); rig.c.status = {"source": "tv", "active": True}; assert [s["active"] for s in rig.c.sources()][3:] == [False, True] and rig.bt.current() is None and rig.bt.state(ident(B)) == "silent"       # playing, though not heard
        await rig.step(); n = rig.sent; await rig.step(3); assert rig.sent == n                     # nothing new, nothing sent
        rig.dev[B]["on"] = False; await rig.step(); assert [s["name"] for s in rig.bt.sources()] == ["Adam"] and rig.sent > n
        assert all(re.fullmatch("bt_[0-9a-f]{12}", s["id"]) for s in rig.bt.sources())
    run(go)
def test_strangers_and_keyboards_are_no_source(rig):
    async def go():
        rig.add(A, paired=False); rig.add(B, "Keyboard", audio=False); await rig.step(); assert rig.bt.sources() == [] and [d["name"] for d in rig.bt.public()["devices"]] == ["Keyboard"] and rig.routed() is None
    run(go)
def test_the_last_one_to_start_is_heard_and_the_other_pauses(rig):
    async def go():
        rig.add(A, "A"); rig.add(B, "B"); await rig.step(); rig.play(A); await rig.step(); assert rig.bt.current() == ident(A) and rig.routed() == A
        rig.play(B); await rig.step(); assert rig.bt.current() == ident(B) and rig.routed() == B and rig.calls == [(path(A) + "/player0", "org.bluez.MediaPlayer1", "Pause")]
        rig.stop(B); await rig.step(5); assert rig.routed() == B                                  # nobody plays: stay
        rig.play(A); await rig.step(); assert rig.routed() == A
    run(go)
def test_a_phone_that_ignores_pause_stays_silent(rig):
    async def go():
        rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); rig.play(A); await rig.step(); rig.play(B); await rig.step(10)
        assert rig.routed() == B and len(rig.calls) == 1 and {d["name"]: d["state"] for d in rig.bt.public()["devices"]} == {"A": "silent", "B": "playing"}
        rig.stop(B); await rig.step(2); assert rig.routed() == B; await rig.step(2); assert rig.routed() == A          # a gap between two tracks is no reason to switch, an end is
    run(go)
def test_a_notification_does_not_take_over_but_a_game_does(rig):
    async def go():
        rig.add(A, "A"); rig.add(B, "B"); rig.play(A); await rig.step(); rig.play(B, "paused"); await rig.step(4); rig.stop(B); await rig.step(5); assert rig.routed() == A and not rig.calls
        rig.play(B, ""); await rig.step(4); assert rig.routed() == A; await rig.step(3); assert rig.routed() == B
    run(go)
def test_a_picked_device_stays_until_another_one_starts(rig):
    async def go():
        rig.add(A, "A"); rig.add(B, "B"); rig.add(C, "C", on=False); await rig.step(); rig.play(B); await rig.step(); n = rig.sent; await rig.pick(ident(A)); assert rig.routed() == A and rig.bt.current() == ident(A) and rig.sent > n
        await rig.step(4); assert rig.routed() == A and rig.c.select.held; rig.play(B, "paused"); await rig.step(3); rig.stop(B); await rig.step(5); assert rig.routed() == A and rig.c.select.held      # a notification is no start
        rig.play(B); await rig.step(); assert rig.routed() == B and not rig.c.select.held
        await rig.pick(ident(A)); assert rig.routed() == A; await rig.pick(None); assert rig.routed() == B
        for bad in (ident(C), "bt_000000000000", "", 7):
            with pytest.raises(ValueError): await rig.pick(bad)
        assert rig.routed() == B
    run(go)
def test_one_that_was_already_playing_does_not_end_a_hold(rig):
    async def go():
        rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); await rig.step(); rig.play(B); await rig.step(); await rig.pick(ident(A)); await rig.step(20); assert rig.routed() == A and rig.c.select.held
    run(go)
def test_vanishing_and_coming_back(rig):
    async def go():
        rig.add(A, "A"); rig.add(B, "B"); await rig.step(); await rig.pick(ident(A)); rig.play(A); rig.play(B); await rig.step(); rig.dev[A]["on"] = False; await rig.step(); assert rig.routed() == B and not rig.c.select.held
        rig.dev[B]["on"] = False; await rig.step(); assert rig.bt.sources() == [] and rig.bt.current() is None and rig.routed() == B      # may come back and is heard at once
        rig.up = False; await rig.step(); assert rig.bt.public() is None; rig.up = True; rig.dev[A]["on"] = True; rig.play(A); await rig.step(); assert rig.routed() == A
    run(go)
def test_after_a_restart_the_playing_one_is_found(rig):
    async def go():
        rig.add(A, "A"); rig.add(B, "B"); rig.play(B); await rig.step(); assert rig.routed() == B
        (rig.tmp/"bluetooth").unlink(); rig.bt.written = None; await rig.step(); assert rig.routed() == B
    run(go)
def test_a_broken_answer_changes_nothing(rig, monkeypatch):
    async def go():
        rig.add(A, "A"); await rig.step(); before = rig.bt.public()
        for x in (b"no json", b"{}", b'{"data": []}', b'{"data": [[]]}'):
            async def broken(*a, **k): return x
            monkeypatch.setattr(rig.bt, "call", broken); await rig.step(); assert rig.bt.public() == before
    run(go)
def test_the_title_belongs_to_the_one_that_is_heard(rig):
    async def go():
        rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); rig.play(A); await rig.step(); rig.play(B); await rig.step(); assert (await rig.c.now.ask_bluez())["title"] == "Song of B"
        await rig.pick(ident(A)); assert (await rig.c.now.ask_bluez())["title"] == "Song of A"
    run(go)
def test_names_come_from_strangers(rig):
    async def go():
        rig.add(A, "  <b>x</b>\x1b[31m\n\u202egnp.exe\0 " + "y" * 500); rig.add(B, "\u200b\n"); rig.add(C, "iPhone"); rig.add("AA:00:00:00:00:04", "IPHONE"); await rig.step(); n = {s["id"]: s["name"] for s in rig.bt.sources()}
        assert n[ident(A)].startswith("<b>x</b> [31m gnp.exe") and len(n[ident(A)]) <= 40 and all(x.isprintable() for x in n.values())
        assert n[ident(B)] == "Bluetooth" and n[ident(C)] == "iPhone (00:03)" and n["bt_aa0000000004"] == "IPHONE (00:04)"
    run(go)
    js = (S/"control/static/bluetooth.js").read_text(); assert "innerHTML" not in js and "insertAdjacentHTML" not in js

# --- Together with automatic switching and the engine ---------------------------
class Whole:
    """Phones, TV and an engine that switches as main.c does. One second per step, the order of the real tasks."""
    def __init__(self, rig, **cfg):
        self.r, self.c = rig, rig.c; self.tv = False; self.want = None; self.hold = self.broke = 0; self.act, self.off, self.order, self.cur = {}, {}, 0, "tv"; self.c.cfg.update(cfg); self.c.select.clock = lambda: rig.now; self.c.engine.w = object(); self.c.engine.send = self.send
    async def send(self, *lines):
        for l in lines:
            if l.startswith("source "): self.want, _, n = l[7:].partition(" hold "); self.hold = int(n or 0)
            if l == "started bluetooth" and "bluetooth" in self.act: self.start("bluetooth")
        return [self.status()] * len(lines)
    def start(self, k):
        if self.hold and k != self.want:
            if self.want in self.act: self.order += 1; self.act[self.want] = self.order
            self.want, self.broke, self.hold = "auto", self.hold, 0
        self.order += 1; self.act[k] = self.order
    def status(self): self.cur = self.want if self.want not in (None, "auto") else max(self.act, key=self.act.get) if self.act else self.cur; return {"ok": True, "source": self.cur, "active": self.cur in self.act, "playing": list(self.act), "broke": self.broke}
    async def step(self, n=1):
        for _ in range(n):
            m = self.r.routed(); sig = {"tv": self.tv, "bluetooth": m in self.r.dev and self.r.dev[m]["on"] and self.r.dev[m]["sound"] == "active"}
            for k, on in sig.items():
                if on:
                    self.off[k] = 0
                    if k not in self.act: self.start(k)
                else:
                    self.off[k] = self.off.get(k, 0) + 1
                    if self.off[k] > (1 if k == "bluetooth" and k != self.cur else 3): self.act.pop(k, None)
            await self.r.step(); await asyncio.sleep(.001); self.c.status = self.status()
            if self.c.select.step() or not self.want: await self.c.push(save=False)
            self.c.status = self.status(); self.c.select.step()
    def heard(self): s = self.c.select.status()["source"]; assert s == self.c.cfg["source"] or self.c.select.held; return s
def test_a_second_phone_takes_over_without_the_engine_noticing(rig):
    async def go():
        w = Whole(rig); rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); await w.step(); rig.play(B); await w.step(2); assert w.heard() == ident(B)
        rig.play(A); await w.step(2); assert w.heard() == ident(A) and rig.routed() == A and all(s["active"] for s in rig.c.sources()[3:])         # both play, the public source is the routed one
        rig.stop(A); await w.step(6); assert w.heard() == ident(B)
    run(go)
def test_phone_then_tv_then_another_phone(rig):
    async def go():
        w = Whole(rig); rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); await w.step(); rig.play(A); await w.step(3); w.tv = True; await w.step(12); assert w.heard() == "tv"
        rig.play(B, ""); await w.step(2); rig.stop(B); await w.step(6); assert w.heard() == "tv"                                              # just a notification
        rig.play(B); await w.step(2); assert w.heard() == ident(B) and rig.routed() == B
        w.tv = False; await w.step(5); w.tv = True; await w.step(2); assert w.heard() == "tv"; await w.step(20); assert w.heard() == "tv"        # nothing pulls it back later
        rig.stop(B); await w.step(6); assert rig.routed() == A
    run(go)
def test_a_phone_does_not_steal_the_sound_back(rig):
    async def go():
        w = Whole(rig); rig.add(A, "A"); await w.step(); rig.play(A, ""); await w.step(2); assert w.heard() == ident(A); w.tv = True; await w.step(12); assert w.heard() == "tv"
    run(go)
def test_a_held_phone_is_routed_and_released_after_silence(rig):
    async def go():
        w = Whole(rig); rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); await w.step(); rig.play(A); await w.step(2); await rig.pick(ident(B)); assert rig.routed() == B; await w.step(2)
        assert w.heard() == ident(B) and rig.c.select.held and w.want == "bluetooth" and rig.c.select.left() is not None       # A still plays, but that doesn't count
        rig.play(B); await w.step(700); assert w.heard() == ident(B) and rig.c.select.left() is None; rig.stop(B); await w.step(590); assert rig.c.select.held; await w.step(20); assert not rig.c.select.held and w.heard() == ident(A) and rig.routed() == A
        await rig.pick("tv"); assert w.want == "tv"; await w.step(5); assert w.heard() == "tv"; rig.play(B); await w.step(3); assert w.heard() == ident(B) and not rig.c.select.held          # something new beats the choice
        await rig.pick(ident(A)); rig.dev[A]["on"] = False; await w.step(2); assert not rig.c.select.held and w.heard() == ident(B)
    run(go)
def test_another_phone_that_starts_ends_a_hold(rig):
    async def go():
        w = Whole(rig); rig.refuse = {"Pause"}; rig.add(A, "A"); rig.add(B, "B"); await w.step(); rig.play(A); await w.step(3); await rig.pick(ident(A)); await w.step(9); assert w.heard() == ident(A) and w.hold
        rig.play(B, ""); await w.step(3); assert rig.c.select.held; rig.stop(B); await w.step(5); assert rig.c.select.held                       # just a notification
        rig.play(B); await w.step(2); assert w.heard() == ident(B) and rig.routed() == B and not rig.c.select.held and w.want == "auto"
        await rig.pick("tv"); await w.step(9); assert w.heard() == "tv" and rig.c.select.held                                                     # both played before
        await rig.c.patch({"auto_source": False, "source": ident(B)}); rig.stop(A); await w.step(5); rig.play(A); await w.step(5); assert w.heard() == ident(B)
    run(go)
def test_a_fixed_phone_survives_leaving_and_a_restart(rig):
    async def go():
        w = Whole(rig, auto_source=False); rig.add(A, "A"); rig.add(B, "B"); await w.step(); await rig.pick(ident(A)); await w.step(); rig.play(B); await w.step(3); assert w.heard() == ident(A) and rig.routed() == A
        rig.dev[A]["on"] = False; await w.step(2); assert w.heard() == "tv" and rig.c.select.stored()["source"] == ident(A); rig.c.write(); assert json.loads((rig.tmp/"c.json").read_text())["source"] == ident(A)
        again = pc.Control(rig.tmp/"c.json", "x"); assert again.cfg["source"] == "tv" and again.select.missing == ident(A) and "source tv" in again.commands(start=True)
        rig.dev[A]["on"] = True; await w.step(3); assert w.heard() == "tv"; rig.play(B); await w.step(2); assert w.heard() == "tv"; rig.play(A); await w.step(2); assert w.heard() == ident(A) and rig.routed() == A and rig.c.select.missing is None
        rig.dev[A]["on"] = False; await w.step(2); await rig.pick("spotify"); rig.dev[A]["on"] = True; rig.play(A); await w.step(3); assert w.heard() == "spotify"       # somebody decided otherwise
    run(go)
def test_the_general_bluetooth_choice_of_older_versions(rig):
    async def go():
        w = Whole(rig, auto_source=False, source="bluetooth"); await w.step(); assert w.heard() == "bluetooth" and rig.c.select.stored()["source"] == "bluetooth"; rig.add(A, "A"); await w.step(3); assert w.heard() == ident(A) == rig.c.cfg["source"]
    run(go)
def test_without_bluetooth(rig, monkeypatch):
    async def go():
        assert rig.c.sources()[-1]["id"] == "bluetooth"                         # no answer yet, or not a Pi: the general entry
        rig.up = False; await rig.step(); assert [s["id"] for s in rig.c.sources()] == ["tv", "airplay", "spotify"]            # no BlueZ, so nothing can play
    run(go)

# --- Sounds ------------------------------------------------------------------
def test_sounds_for_coming_going_and_pairing(rig):
    async def go():
        said = lambda: [(rig.told.remove(l), l[6:])[1] for l in list(rig.told) if l.startswith("chime ")]
        rig.add(A, "A"); await rig.step(5); assert said() == []                                             # was there when the service started
        rig.add(B, "B"); await rig.step(5); assert said() == ["connect"]
        rig.dev[B]["on"] = False; await rig.step(2); rig.dev[B]["on"] = True; await rig.step(6); assert said() == []        # only gone for a moment
        rig.dev[B]["on"] = False; await rig.step(2); assert said() == []; await rig.step(4); assert said() == ["disconnect"]
        rig.dev[A]["on"] = False; await rig.step(1); rig.dev[B]["on"] = True; await rig.step(1); assert said() == ["connect"]; await rig.step(9); assert said() == []      # one phone after the other is one sound
        rig.up = False; await rig.step(9); rig.up = True; await rig.step(5); assert said() == []             # BlueZ restarted
        rig.open = True; await rig.step(5); assert said() == ["pair"]; rig.add(C, "C", on=False); rig.open = False; await rig.step(); rig.dev[C]["on"] = True; await rig.step(5); assert said() == ["pair"]          # it worked, and it isn't greeted twice
        rig.dev[C]["on"] = False; await rig.step(5); rig.dev[C]["on"] = True; await rig.step(5); assert said() == ["disconnect", "connect"]
        rig.open = True; await rig.step(5); rig.open = False; await rig.step(5); assert said() == ["pair"]   # nobody came
        rig.add("AA:00:00:00:00:09", "Keys", audio=False); await rig.step(5); assert said() == []
    run(go)

# --- Bluetooth without a device ----------------------------------------------
def asked(rig): f = rig.tmp/"pair"; there = f.exists(); f.unlink(missing_ok=True); return there
def test_picking_bluetooth_at_the_device_opens_pairing(rig):
    async def go():
        m = rig.c.front.menu; await rig.step(); await m.turn(-1); assert m.pick == "bluetooth" and not asked(rig); await m.press(); assert rig.c.cfg["source"] == "bluetooth" and rig.c.select.held and asked(rig) and m.view == "note"
        rig.open = True; await rig.step(); await rig.c.action("source_bluetooth", here=True); assert not asked(rig)               # open already
        rig.open = False; await rig.step(); await rig.pick("tv"); await rig.c.action("source_bluetooth", here=True); assert asked(rig)                # remote control
        rig.add(A, "A"); rig.add(B, "B"); rig.play(B); await rig.step(); assert rig.c.cfg["source"] == ident(B) and rig.c.select.held and rig.routed() == B                # the choice moves on to the phone
        await rig.c.action("source_bluetooth", here=True); await m.turn(1); await m.press(); assert not asked(rig)
    run(go)
def test_passing_by_with_next_source_does_not_open_pairing(rig, monkeypatch):
    monkeypatch.setattr(b, "SETTLE", .05)
    async def go():
        await rig.step(); await rig.pick("spotify"); await rig.c.action("next_source", here=True); assert rig.c.cfg["source"] == "bluetooth"; await rig.c.action("next_source", here=True); await asyncio.sleep(.1); assert not asked(rig)
        await rig.pick("spotify"); await rig.c.action("next_source", here=True); assert not asked(rig); await asyncio.sleep(.1); assert asked(rig)
    run(go)
def test_picking_bluetooth_over_the_network_only_switches(rig, monkeypatch):
    async def go():
        cl = await client(rig); await rig.step(); monkeypatch.setattr(b, "SETTLE", 0)
        async def every():
            for u, d in (("/api/set", {"source": "bluetooth"}), ("/api/action", {"action": "source_bluetooth"})): await rig.pick("tv"); assert (await cl.post(u, json=d)).status == 200 and rig.c.cfg["source"] == "bluetooth"; yield asked(rig)
            await rig.pick("spotify"); assert (await cl.post("/api/action", json={"action": "next_source"})).status == 200; await asyncio.sleep(.05); yield asked(rig)
        assert [x async for x in every()] == [False] * 3; await cl.post("/api/set", json={"source": "bluetooth", "here": True}); assert not asked(rig)
        monkeypatch.setattr(debug, "on", lambda: True); assert [x async for x in every()] == [True] * 3; await cl.post("/api/set", json={"volume": 20}); assert not asked(rig)
        rig.add(A, "A"); await rig.step(); assert (await cl.post("/api/set", json={"source": "bluetooth"})).status == 200 and rig.c.cfg["source"] == ident(A) and not asked(rig); await cl.close()
    run(go)
def test_nobody_came(rig):
    async def go(): w = Whole(rig); w.tv = True; await w.step(2); await rig.pick("bluetooth"); await w.step(599); assert w.heard() == "bluetooth"; await w.step(3); assert not rig.c.select.held and w.heard() == "tv"
    run(go)

# --- In range, but not connected ---------------------------------------------
@pytest.fixture
def air(rig, monkeypatch):
    rig.air = set(); rig.asked = []; rig.c.status = {"source": "tv", "active": False, "playing": []}; rig.answer = lambda mac: mac in rig.air
    async def ask(adapter, mac): assert adapter == 0; rig.asked.append(mac); return rig.answer(mac)
    monkeypatch.setattr(nearby, "ask", ask); rig.list = lambda: [s["id"] for s in rig.c.sources()][3:]
    async def look(s=1):
        for _ in range(s): await rig.step(); await rig.bt.probe()
    async def done(): await asyncio.gather(*rig.bt.jobs)
    rig.look = look; rig.done = done; return rig
def test_a_paired_phone_in_range_is_a_source_without_a_connection(air):
    async def go():
        air.add(A, "Adam", on=False); air.add(B, "Zoe", on=False); air.add(C, "Keys", on=False, audio=False); await air.look(3); assert air.list() == ["bluetooth"] and set(air.asked) == {A, B}
        air.air = {A}; await air.look(20); assert air.list() == [ident(A), "bluetooth"] and not air.calls and not air.dev[A]["on"] and [d["state"] for d in air.bt.public()["devices"]] == ["near", "off", "off"]
        assert not next(s for s in air.c.sources() if s["id"] == ident(A))["active"] and set(air.c.sources()[3]) == {"id", "kind", "name", "active"}
        air.asked.clear(); await air.look(60); assert 6 <= len(air.asked) <= 10; air.air = set(); await air.look(17); assert ident(A) in air.list(); await air.look(17); assert air.list() == ["bluetooth"]          # one miss is no proof
    run(go)
def test_only_picking_it_connects(air):
    async def go():
        air.add(A, "Adam", on=False); air.air = {A}; await air.look(2); await air.pick("tv"); await air.look(40); await air.pick(None); await air.done(); assert not air.calls
        await air.pick(ident(A)); assert air.c.cfg["source"] == ident(A) and air.c.select.held; await air.done(); assert [x[2] for x in air.calls] == ["Connect"] and air.dev[A]["on"]
        await air.look(); assert air.list() == [ident(A)] and air.routed() == A and air.c.cfg["source"] == ident(A) and air.c.select.held; air.asked.clear(); await air.look(40); assert not air.asked           # connected: no need to ask
    run(go)
def test_a_failed_connection_falls_back(air):
    async def go():
        air.add(A, "Adam", on=False); air.air = {A}; air.refuse = {"Connect"}; await air.look(2); m = air.c.front.menu; await m.turn(-2); assert m.pick == ident(A); await m.press(); await air.done()
        assert air.c.cfg["source"] == "tv" and not air.c.select.held and air.list() == ["bluetooth"] and air.bt.failed == [1, "Adam"] and air.bt.public()["failed"] == [1, "Adam"] and m.view == "note" and m.note[0] == "Adam" and not air.bt.busy
        await air.look(20); assert air.list() == [ident(A), "bluetooth"]
    run(go)
def test_passing_by_does_not_connect(air, monkeypatch):
    monkeypatch.setattr(pc, "SETTLE", .05)
    async def go():
        air.add(A, "Adam", on=False); air.air = {A}; await air.look(2); await air.pick("spotify"); await air.c.action("next_source"); assert air.c.cfg["source"] == ident(A); await air.c.action("next_source"); assert air.c.cfg["source"] == "bluetooth"; await air.done(); assert not air.calls
        await air.pick("spotify"); await air.c.action("next_source"); await air.done(); assert air.dev[A]["on"]
    run(go)
def test_the_radio_is_left_alone(air):
    async def go():
        air.add(A, "A", on=False); air.add(B, "B"); await air.step(); air.play(B); await air.look(100); assert not air.asked; air.stop(B); air.open = True; await air.look(30); assert not air.asked
        air.open = False; air.c.status = {"source": "tv", "active": True, "playing": ["tv"]}; await air.look(121); assert 2 <= len(air.asked) <= 3; air.up = False; air.asked.clear(); await air.look(100); assert not air.asked
    run(go)
def test_no_clear_answer_changes_nothing(air):
    async def go(): air.add(A, "A", on=False); air.air = {A}; await air.look(2); air.answer = lambda mac: None; await air.look(100); assert air.list() == [ident(A), "bluetooth"]
    run(go)
def test_an_error_of_the_chip_does_not_end_the_search(air, monkeypatch, capsys):
    monkeypatch.setattr(b, "RETRY", .01); monkeypatch.setattr(b, "GAP_NEAR", 0)
    async def go():
        air.add(A, "A", on=False); air.air = {A}; await air.step(); bad = [1, 2, 3]
        def answer(mac):
            if bad: bad.pop(); raise OSError(100, "Network is down")
            return True
        air.answer = answer; k = asyncio.ensure_future(air.bt.scan())
        for _ in range(200):
            if ident(A) in air.list(): break
            await asyncio.sleep(.01)
        k.cancel(); assert ident(A) in air.list() and capsys.readouterr().out.count("Network is down") == 1
    run(go)
def test_the_bluetooth_button_prefers_who_is_connected(air):
    async def go():
        air.add(A, "A", on=False); air.air = {A}; await air.look(2); await air.c.action("source_bluetooth", here=True); await air.done(); assert air.c.cfg["source"] == "bluetooth" and asked(air) and not air.calls
        air.add(B, "B"); await air.look(); assert air.list() == [ident(A), ident(B)] and air.c.cfg["source"] == ident(B); await air.pick("tv"); await air.c.action("source_bluetooth", here=True); await air.done(); assert air.c.cfg["source"] == ident(B) and not air.calls and not asked(air)
    run(go)
def test_the_question_to_the_phone():
    c = nearby.command(A); assert c == bytes.fromhex("0119040a" "0100000000aa" "02000000"); v = nearby.verdict; me, other = c[4:10], nearby.command(B)[4:10]
    done = lambda status, who: b"\x04\x07\xff" + bytes([status]) + who + b"Phone".ljust(248, b"\0")
    assert v(done(0, me), A) is True and v(done(4, me), A) is False and v(done(0x0c, me), A) is None and v(done(0, other), A) == ""
    assert v(bytes.fromhex("040f0400011904"), A) == "" and v(bytes.fromhex("040f040c011904"), A) is None and v(bytes.fromhex("040f040c010504"), A) == "" and v(b"", A) == ""

# --- Over the network --------------------------------------------------------
async def client(rig): cl = TestClient(TestServer(pc.make_app(rig.c, background=False))); await cl.start_server(); return cl
def test_managing(rig):
    async def go():
        cl = await client(rig); rig.add(A, "A"); rig.add(B, "B", on=False); await rig.step(); post = lambda **d: cl.post("/api/bluetooth", json=d)
        assert (await post(op="connect", id=ident(B))).status == 200 and rig.dev[B]["on"]; assert (await post(op="disconnect", id=ident(B))).status == 200 and not rig.dev[B]["on"]
        rig.refuse = {"Connect"}; r = await post(op="connect", id=ident(B)); assert r.status == 400 and (await r.json())["code"] == "bluetooth.error.connect" and not rig.bt.busy
        assert rig.routed() == A and (await post(op="forget", id=ident(A))).status == 200 and A not in rig.dev and rig.routed() == ""
        n = len(rig.calls)
        for d in ({"op": "forget", "id": ident(A)}, {"op": "forget", "id": path(B)}, {"op": "forget", "id": ident(B) + "\n"}, {"op": "forget", "id": [ident(B)]}, {"op": "forget"}, {"op": "Trust", "id": ident(B)}, {"op": ["forget"], "id": ident(B)}, {}, []):
            assert (await cl.post("/api/bluetooth", json=d)).status == 400, d
        assert len(rig.calls) == n; await cl.close()
    run(go)
def test_other_websites_are_kept_out(rig):
    async def go():
        cl = await client(rig); rig.add(A); await rig.step(); d = {"op": "forget", "id": ident(A)}
        assert (await cl.post("/api/bluetooth", json=d, headers={"Host": "evil.example.com"})).status == 403
        assert (await cl.post("/api/bluetooth", json=d, headers={"Origin": "http://evil.example.com"})).status == 403
        assert (await cl.post("/api/bluetooth", data=json.dumps(d), headers={"Content-Type": "text/plain"})).status == 415; assert (await cl.get("/api/bluetooth")).status == 404 and A in rig.dev and not rig.calls; await cl.close()
    run(go)
def test_no_pairing_over_the_network(rig, monkeypatch):
    async def go():
        cl = await client(rig); rig.add(A); rig.add(B, paired=False); await rig.step(); r = await cl.post("/api/bluetooth", json={"op": "pair"}); assert r.status == 400 and (await r.json())["code"] == "bluetooth.error.device_only"
        for d in ({"op": "pair", "debug": True}, {"op": "pair", "id": ident(A)}, {"op": "PAIR"}, {"op": "trust", "id": ident(B)}, {"op": "connect", "id": ident(B)}, {"op": "discoverable"}): assert (await cl.post("/api/bluetooth", json=d)).status == 400
        for u, d in (("/api/action", {"action": "pair"}), ("/api/action", {"action": "menu.pair"}), ("/api/learn", {"action": "pair"}), ("/api/set", {"pair": True}), ("/api/set", {"debug": True}), ("/api/set", {"bluetooth": {"debug": True, "open": True}}), ("/api/net", {"op": "pair"}), ("/api/update", {"op": "pair"})):
            assert (await cl.post(u, json=d)).status == 400, (u, d)
        assert not (rig.tmp/"pair").exists() and not rig.calls and rig.bt.public()["debug"] is False
        monkeypatch.setattr(debug, "on", lambda: True); assert (await cl.post("/api/bluetooth", json={"op": "pair"})).status == 200 and (rig.tmp/"pair").exists(); await cl.close()
    run(go)
def test_the_service_cannot_turn_debug_mode_on(tmp_path):
    me = os.getuid(); d = tmp_path/"d"; d.mkdir(mode=0o755); f = d/"on"; assert not debug.on(f, me); f.write_text(""); f.chmod(0o644); d.chmod(0o755)
    assert debug.on(f, me) and not debug.on(f, me + 1)                              # belongs to somebody else than root
    f.chmod(0o666); assert not debug.on(f, me); f.chmod(0o644); d.chmod(0o777); assert not debug.on(f, me); d.chmod(0o755)
    (d/"link").symlink_to(f); (d/"dir").mkdir(); assert not debug.on(d/"link", me) and not debug.on(d/"dir", me); (tmp_path/"l").symlink_to(d); assert not debug.on(tmp_path/"l"/"on", me)
    if me: assert not debug.on(f)
    units = S/"image/root/etc/systemd/system"; u = (units/"pisurround-diagnose.service").read_text(); assert "RuntimeDirectory=pisurround-debug\n" in u and "RuntimeDirectoryMode=0755\n" in u and "User=" not in u
    assert str(debug.FLAG) == "/run/pisurround-debug/on" and [p.name for p in units.rglob("*") if p.is_file() and "/run/pisurround-debug" in p.read_text()] == ["pisurround-debug-off.service"]
    for c in (units/"pisurround-control.service", S/"system/pisurround-control.service"): t = c.read_text(); assert "User=pisurround\n" in t and "ProtectSystem=strict" in t and not re.search(r"^ReadWritePaths=.*/run", t, re.M)
def test_the_diagnosis_announces_debug_mode(tmp_path):
    l = importlib.machinery.SourceFileLoader("diag", str(S/"image/pisurround-diagnose")); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("diag", l)); l.exec_module(m)
    (tmp_path/"d").mkdir(mode=0o755); m.announce(tmp_path/"d"/"on"); assert m.DEBUG == debug.FLAG and debug.on(tmp_path/"d"/"on", os.getuid())
def test_the_display_shows_that_pairing_is_open(rig):
    async def go():
        m = rig.c.front.menu; await rig.step(); await m.press(); rig.open = True; await rig.step(); assert m.scene() == ("note", "Bluetooth open", "Pair your phone within 2 minutes") and rig.bt.public()["open"]
        m.clock = lambda: time.monotonic() + 119; await m.tick(); assert m.view == "note"; rig.add(A, "Lisa"); rig.open = False; await rig.step(); assert m.scene() == ("note", "Paired", "Lisa")
        rig.open = True; await rig.step(); rig.open = False; await rig.step(); assert m.view == "off"
        m.ask("Allow?", "", 60); rig.open = True; await rig.step(); assert m.view == "confirm"                       # never covers a question
    run(go)

# --- The player: only ever one -------------------------------------------------
route = tool("pisurround-bluetooth")
@pytest.mark.parametrize("text,ok", [(A, True), ("", False), ("00:00:00:00:00:00", False), (A.lower(), False), (A + "\n", False), (f"{A} {B}", False), ("--pcm=x", False), ("-h", False), ("AA:00:00:00:00", False), ("\xff" * 17, False), (A * 50, False)])
def test_only_one_real_address_is_accepted(tmp_path, text, ok): f = tmp_path/"r"; f.write_text(text); assert route.wanted(f) == (A if ok else "")
def test_no_file_and_no_links(tmp_path):
    assert route.wanted(tmp_path/"r") is None; (tmp_path/"x").write_text(A); (tmp_path/"r").symlink_to(tmp_path/"x"); assert route.wanted(tmp_path/"r") == ""; os.mkfifo(tmp_path/"p"); assert route.wanted(tmp_path/"p") == ""
def test_never_two_players(tmp_path):
    """The stand-in notes when it starts and ends, and takes its time to end."""
    log = tmp_path/"log"; log.write_text(""); f = tmp_path/"r"; play = tmp_path/"play.py"
    play.write_text("import signal, sys, time\ndef w(x): open(%r, 'a').write(x + sys.argv[1] + '\\n')\ndef end(*_): time.sleep(.1); w('-'); sys.exit()\nsignal.signal(signal.SIGTERM, end); w('+')\nwhile True: time.sleep(1)\n" % str(log))
    x = route.Player(f, [sys.executable, str(play)]); lines = lambda: log.read_text().split()
    def until(n):
        end = time.monotonic() + 10
        while len(lines()) < n and time.monotonic() < end: x.step(); time.sleep(.02)
    try:
        x.step(); assert x.p is None; f.write_text(A); until(1); f.write_text(B); until(3); f.unlink(); x.step(); assert x.p.poll() is None; f.write_text("nonsense"); until(4); x.step(); assert x.p is None; f.write_text(C); until(5)
    finally: x.stop()
    assert lines() == ["+" + A, "-" + A, "+" + B, "-" + B, "+" + C, "-" + C]
def test_a_dead_player_is_started_again(tmp_path):
    now = [100.]; f = tmp_path/"r"; f.write_text(A); x = route.Player(f, ["true"], lambda: now[0]); x.step(); first = x.p; first.wait(); x.step(); assert x.p is None; x.step(); assert x.p is None; now[0] += 2; x.step(); assert x.p and x.p is not first; x.stop()

# --- Pairing at the device --------------------------------------------------------
def pairing(monkeypatch, at=None, uuid=b.SOURCE, dies=None):
    """A phone that pairs after `at` seconds. -> everything that was done, seconds it took"""
    p = tool("pisurround-pair"); now = [0.]; done = []; dev = {path(A): {"Paired": v(True), "Trusted": v(True), "UUIDs": v([b.SOURCE])}}
    class Agent:
        def __init__(self, cmd, **k): assert cmd == ["bt-agent", "-c", "NoInputNoOutput"]; done.append("agent")
        def send_signal(self, s): done.append(s.name)
        def wait(self, t=None): pass
        def poll(self): return 1 if dies and now[0] >= dies else None
    def bus(*a):
        if a[0] == "set-property":
            done.append(" ".join(a[2:]))
            if a[4] == "Trusted": dev[a[2]]["Trusted"] = v(True)
            return b""
        if at and now[0] >= at: dev.setdefault(path(B), {"Paired": v(True), "Trusted": v(False), "UUIDs": v([uuid])})
        return json.dumps({"data": [{HCI: {"org.bluez.Adapter1": {}}, **{k: {"org.bluez.Device1": d} for k, d in dev.items()}}]}).encode()
    monkeypatch.setattr(p, "bus", bus); monkeypatch.setattr(p.subprocess, "Popen", Agent); p.main(lambda: now[0], lambda s: now.__setitem__(0, now[0] + s)); return done, now[0]
def closed(done): return done[-3:] == [f"{HCI} org.bluez.Adapter1 Discoverable b false", f"{HCI} org.bluez.Adapter1 Pairable b false", "SIGINT"]
def test_pairing_closes_after_two_minutes(monkeypatch):
    done, sec = pairing(monkeypatch); assert sec == 120 and closed(done) and f"{HCI} org.bluez.Adapter1 PairableTimeout u 120" in done and f"{HCI} org.bluez.Adapter1 DiscoverableTimeout u 120" in done and not [d for d in done if "Trusted" in d]
def test_pairing_closes_after_success_and_the_phone_may_come_back(monkeypatch): done, sec = pairing(monkeypatch, 20); assert 20 <= sec < 30 and closed(done) and f"{path(B)} org.bluez.Device1 Trusted b true" in done
def test_a_keyboard_is_not_trusted(monkeypatch): done, sec = pairing(monkeypatch, 20, "00001124-0000-1000-8000-00805f9b34fb"); assert sec == 120 and closed(done) and not [d for d in done if "Trusted" in d]
def test_pairing_closes_if_the_agent_dies(monkeypatch): done, sec = pairing(monkeypatch, dies=5); assert sec == 5 and closed(done)
def test_units():
    p = (S/"system/pisurround-pair.service").read_text(); assert "User=pisurround\n" in p and "ExecStopPost=/usr/bin/rm -f /run/pisurround-control/pair\n" in p and "NoNewPrivileges=yes" in p
    d = (S/"image/root/etc/systemd/system/bluealsa-aplay.service.d/pisurround.conf").read_text(); assert "User=pisurround\n" in d and "ExecStart=\nExecStart=/usr/local/bin/pisurround-bluetooth\n" in d
    assert "{bluetooth,cardtest,ir," in (S/"image/build.sh").read_text() and route.ROUTE == "/run/pisurround-control/bluetooth" and str(b.REQUESTS) == os.environ.get("PISURROUND_REQUESTS", "/run/pisurround-control")
