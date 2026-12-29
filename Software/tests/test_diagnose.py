"""Diagnosis of the image: LED codes, no private data in the report, and the card survives writing it."""
import importlib.machinery, importlib.util, json, os, shutil, subprocess, sys
from pathlib import Path
import pytest
S = Path(__file__).resolve().parent.parent; sys.dont_write_bytecode = True
_l = importlib.machinery.SourceFileLoader("diagnose", str(S/"image/pisurround-diagnose")); d = importlib.util.module_from_spec(importlib.util.spec_from_loader("diagnose", _l)); _l.exec_module(d)

NET = {"wifi": True, "mode": "off", "ip": None, "eth": None}
@pytest.mark.parametrize("net,air,others,want", [
    (None, False, "net", "net"), (None, False, "engine", "net"), (NET, False, "control", "control"), (NET, False, "engine", "engine"),
    ({**NET, "wifi": False}, False, None, "chip"), ({**NET, "wifi": False, "eth": "10.0.0.2"}, False, None, "ready"), ({**NET, "mode": "station", "ip": "10.0.0.2"}, False, None, "ready"),
    (NET, False, None, "radio"), ({**NET, "mode": "hotspot"}, True, None, "hotspot"),
    ({**NET, "mode": "hotspot"}, False, None, "radio")])                    # the helper believes in the hotspot, the driver doesn't
def test_verdict(net, air, others, want): assert d.judge(net, air, others) == want

def test_every_code_blinks_differently():
    flashes = [n for n, _ in d.CODES.values()]; assert len(set(flashes)) == len(flashes)
    for n in flashes[2:]: assert sum(on for on, _ in d.pattern(n)) == n and d.pattern(n)[-1] == (0, 1.6)
    text = (S/"docs/diagnosis.md").read_text(); assert all(f"| {n} flashes, pause |" in text for n in flashes[2:])

PRIVATE = {"ssid": "Villa Kunterbunt", "psk": "ab" * 32, "hotspot": "geheim-hotspot", "name": "PiSurround-ACDE", "country": "DE"}
def settings(p, net=PRIVATE):
    (p/"net").mkdir(); (p/"pisurround").mkdir(); (p/"net/net.json").write_text(json.dumps(net)); (p/"net/name.env").write_text('NAME="Wohnzimmer Meier"\n')
    (p/"pisurround/config.json").write_text(json.dumps({"volume": 30, "mqtt": {"host": "broker.meier.lan", "port": 1883, "user": "pippi", "password": "s3cr3t-mqtt"}})); return p

def test_private_data_is_replaced(tmp_path):
    c = d.Cleaner(settings(tmp_path)); assert not c.blind
    secrets = ["Villa Kunterbunt", "VILLA KUNTERBUNT", b"Villa Kunterbunt".hex(), "ab" * 32, "cd" * 32, "geheim-hotspot", "Wohnzimmer Meier", "broker.meier.lan", "pippi", "s3cr3t-mqtt", "me@example.org", "2001:db8::17", "fe80::ba27:ebff:fe12:3456"]
    t = d.report("short\n", c, lambda logs: [("Log", "\n".join(f'x="{s}" y' for s in secrets) + "\nb8:27:eb:12:34:56 http://joe:pw@host/ \x1b[31mred\x07")])
    assert not [s for s in secrets if s in t]; assert "b8:27:eb:xx:xx:xx" in t and "12:34:56" not in t and "joe" not in t and "\x1b" not in t and "\x07" not in t
def test_useful_things_stay(tmp_path):
    t = "PiSurround-ACDE pisurround-net.service wlan0 192.168.1.5 0d8c:0102 25a4:9411 brcmfmac43430-sdio [   12.345678] error -110 mode DE"
    assert d.Cleaner(settings(tmp_path))(t) == t
def test_short_network_names_dont_eat_the_text(tmp_path):
    c = d.Cleaner(settings(tmp_path, {**PRIVATE, "ssid": "a"})); assert c('wlan0 state ssid="a"') == 'wlan0 state ssid="<private>"'
def test_a_secret_at_the_cut_is_not_missed(tmp_path):
    c = d.Cleaner(settings(tmp_path))
    for shift in range(20): assert "terbunt" not in d.report("", c, lambda logs: [("Log", "." * 5000 + "Villa Kunterbunt" + "." * (7000 - 16 + shift))])
def test_without_readable_settings_no_logs(tmp_path, monkeypatch):
    settings(tmp_path); (tmp_path/"net/net.json").write_text("{broken"); asked = []
    monkeypatch.setattr(d, "run", lambda *a, **k: asked.append(a[0]) or "LOG\n"); c = d.Cleaner(tmp_path); assert c.blind
    t = d.report("", c); assert "Left out" in t and "journalctl" not in asked
def test_new_device_has_no_settings_yet(tmp_path): assert not d.Cleaner(tmp_path).blind
def test_no_scan_and_no_private_logs(monkeypatch):
    asked = []; monkeypatch.setattr(d, "run", lambda *a, **k: asked.append(" ".join(a)) or ""); list(d.sections(True)); t = "\n".join(asked)
    assert "journalctl" in t and not [w for w in ("scan", "airplay", "spotify", "bluetooth", "shairport") if w in t]

@pytest.mark.parametrize("text", ["", "é" * 10, "é" * 200000, "x" * d.SIZE])
def test_always_the_same_size(text): b = d.fit(text); assert len(b) == d.SIZE and b.decode().startswith(text[:100])

needs_fat = pytest.mark.skipif(not shutil.which("mkfs.vfat") or not shutil.which("mcopy"), reason="needs dosfstools and mtools")
def card(tmp_path, *names, report=d.SIZE):
    p = tmp_path/"p1"; p.write_bytes(b""); os.truncate(p, 36 << 20); subprocess.run(["mkfs.vfat", "-F", "32", "-s", "1", p], check=True, stdout=subprocess.DEVNULL)
    (tmp_path/"autoboot.txt").write_bytes(d.slot.selector(2)); (tmp_path/"zz.bin").write_bytes(os.urandom(5000)); files = ["autoboot.txt"]
    if report is not None: (tmp_path/"report.txt").write_bytes(b"\n" * report); files += ["report.txt"]
    for n in names: (tmp_path/n).write_text("")
    subprocess.run(["mcopy", "-i", p, *(tmp_path/n for n in [*files, "zz.bin", *names]), "::"], check=True); return p
def content(p, name): return subprocess.run(["mcopy", "-i", p, f"::{name}", "-"], check=True, stdout=subprocess.PIPE).stdout
@needs_fat
@pytest.mark.parametrize("name,ok", [("debug.txt", True), ("debug", True), ("DEBUG.TXT", True), ("debug.txt.txt", True), ("._debug.txt", False), ("updates.txt", False), ("authorized_keys", False)])
def test_switch_on_the_card(tmp_path, name, ok): assert d.wanted(card(tmp_path, name)) is ok
@needs_fat
def test_only_the_report_changes(tmp_path):
    p = card(tmp_path, "debug.txt"); before = p.read_bytes(); new = d.fit("Hello\n" * 1000); d.store(p, new); after = p.read_bytes()
    assert content(p, "report.txt") == new and content(p, "autoboot.txt") == d.slot.selector(2) and content(p, "zz.bin") == (tmp_path/"zz.bin").read_bytes() and d.slot.default(p) == 2
    at = after.index(new); assert after[:at] == before[:at] and after[at + d.SIZE:] == before[at + d.SIZE:]; subprocess.run(["fsck.vfat", "-n", p], check=True, stdout=subprocess.DEVNULL)
@needs_fat
@pytest.mark.parametrize("size", [None, 0, 100, d.SIZE + 1])
def test_a_changed_report_is_left_alone(tmp_path, size):
    p = card(tmp_path, report=size); before = p.read_bytes()
    with pytest.raises(OSError): d.store(p, d.fit("x"))
    assert p.read_bytes() == before
@needs_fat
def test_a_report_in_pieces_is_left_alone(tmp_path):
    p = card(tmp_path)
    with open(p, "r+b") as f:
        fat = d.slot.Fat(f); first = next(c for e, c, _ in fat.entries() if e == b"REPORT  TXT"); f.seek(fat.fat + (first + 100) * 4); f.write((first + 150).to_bytes(4, "little"))
    before = p.read_bytes()
    with pytest.raises(OSError): d.store(p, d.fit("x"))
    assert p.read_bytes() == before
@needs_fat
@pytest.mark.parametrize("name", ["debug.txt", "debug", "DEBUG.TXT", "debug.txt.txt"])
def test_debug_mode_is_switched_off_on_the_card(tmp_path, name):
    p = card(tmp_path, "A note with a long name.txt", name, "updates.txt"); before = p.read_bytes(); (tmp_path/"on").write_text(""); d.off(p, tmp_path/"on"); after = p.read_bytes()
    assert not d.wanted(p) and not (tmp_path/"on").exists() and d.slot.allowed(p) and d.slot.default(p) == 2 and content(p, "zz.bin") == (tmp_path/"zz.bin").read_bytes() and content(p, "A note with a long name.txt") == b""
    diff = [i for i in range(len(before)) if before[i] != after[i]] if before != after else []; assert 1 <= len(diff) <= 3 and all(after[i] == 0xe5 and i % 32 == 0 for i in diff)
    subprocess.run(["fsck.vfat", "-n", p], check=True, stdout=subprocess.DEVNULL); d.off(p, tmp_path/"on"); assert p.read_bytes() == after
@needs_fat
def test_debug_mode_stays_visible_if_the_card_cannot_be_changed(tmp_path, monkeypatch):
    p = card(tmp_path, "debug.txt"); (tmp_path/"on").write_text(""); monkeypatch.setattr(d, "wanted", lambda _: True)
    with pytest.raises(OSError): d.off(p, tmp_path/"on")
    assert (tmp_path/"on").exists()
def test_only_off_can_be_asked_for():
    with pytest.raises(SystemExit): d.main("on")
    u = S/"image/root/etc/systemd/system"; t = (u/"pisurround-debug-off.service").read_text(); assert "ExecStart=/usr/local/lib/pisurround/diagnose off\n" in t and "CapabilityBoundingSet=CAP_DAC_OVERRIDE\n" in t
    assert "PathExists=/run/pisurround-control/debug-off\n" in (u/"pisurround-debug-off.path").read_text() and "try,debug-off,spotify-apply}.path" in (S/"image/build.sh").read_text()

def test_first_partition_starts_on_a_pi_3():
    line = next(l for l in (S/"image/build.sh").read_text().splitlines() if '"$P1/"' in l); assert all(f in line for f in ("bootcode.bin", "start.elf", "fixup.dat"))
def test_part_of_the_image():
    b = (S/"image/build.sh").read_text(); assert "net slot update diagnose soloist spotify;" in b and "trial,diagnose}.service" in b and f"ljust({d.SIZE}," in b
    u = (S/"image/root/etc/systemd/system/pisurround-diagnose.service").read_text(); assert "CapabilityBoundingSet=CAP_DAC_OVERRIDE\n" in u and "NoNewPrivileges=yes" in u
