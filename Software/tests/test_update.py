"""Updates: signature, everything that can be wrong with a file, power cuts, rollback, confirmation. The partitions are ordinary files here.
The keys are made fresh for every run and exist nowhere else."""
import asyncio, base64, hashlib, importlib.machinery, importlib.util, json, os, random, shutil, struct, subprocess, sys, time
from pathlib import Path
import pytest
HERE = Path(__file__).resolve().parent; S = HERE.parent
sys.path[:0] = [str(S/"control"), str(S/"image"), str(S/"release")]; sys.dont_write_bytecode = True
import bundle, updatefile as u, pisurround_control as pc, updates, version as ver
from aiohttp.test_utils import TestClient, TestServer
pytestmark = pytest.mark.skipif(not shutil.which("ssh-keygen") or not shutil.which("xz"), reason="needs ssh-keygen and xz")
def script(name):
    l = importlib.machinery.SourceFileLoader(name, str(S/f"image/pisurround-{name}")); m = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, l)); l.exec_module(m); return m
slot = script("slot"); FP = "ab" * 32

@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """Two keys and a set of signed files."""
    d = tmp_path_factory.mktemp("made"); r = random.Random(1)
    for k in ("good", "backup", "evil"): subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", k, "-f", d/k], check=True)
    boot = bytearray(r.randbytes(700_000) + bytes(1_400_000)); boot[1_000_000:1_000_030] = b"root=PARTUUID=50530001-05 ro\n\n"; (d/"boot").write_bytes(boot); (d/"root").write_bytes(r.randbytes(2_600_000) + bytes(5_000_000))
    def make(v, name=None, key="good", space=u.NAMESPACE, edit=None, fp=None, sigs=None):
        os.environ.update(PISURROUND_VERSION=v, PISURROUND_FINGERPRINT=fp or hashlib.sha256(v.encode()).hexdigest()); o = d/("m-" + (name or v)); os.environ.pop("PISURROUND_NOTES", None); bundle.payload(d/"boot", d/"root", o)
        if edit: m = json.loads((o/"manifest.json").read_text()); edit(m); (o/"manifest.json").write_text(json.dumps(m))
        (o/"manifest.json.sig").unlink(missing_ok=True); subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", d/key, "-n", space, o/"manifest.json"], check=True, stderr=subprocess.DEVNULL)
        bundle.join(o, str(o/"f"), *(sigs or [o/"manifest.json.sig"])); return (o/"f.psu").read_bytes()
    make.d = d; make.boot, make.root = bytes(boot), (d/"root").read_bytes(); make.new = make("1.7.0"); make.keys = u.read_keys((d/"good.pub").read_text()); return make

# --- File and signature ---------------------------------------------------------
def head(b): return b[:u.head_size(b)]
def test_good_file(made): m = u.read_head(head(made.new), made.keys); assert m["version"] == "1.7.0" and made.boot[m["slot_at"]:m["slot_at"]+1] == b"5"; bundle.verify(made.d/"m-1.7.0/f.psu", made.d/"good.pub")
def refused(code, f, *a, **k):
    with pytest.raises(u.Refused) as e: f(*a, **k)
    assert str(e.value) == code
def test_signature_must_be_ours(made):
    for name, k in (("evil", dict(key="evil")), ("space", dict(space="git"))): refused("signature", u.read_head, head(made("1.7.0", name, **k)), made.keys)
    refused("no_key", u.read_head, head(made.new), []); h = bytearray(head(made.new)); h[200] ^= 1; refused("signature", u.read_head, bytes(h), made.keys)
    refused("signature", u.read_head, u.pack_head((made.d/"m-1.7.0/manifest.json").read_bytes(), b""), made.keys)
    other = (made.d/"m-evil/manifest.json").read_bytes().replace(b"1.7.0", b"9.7.0"); refused("signature", u.read_head, u.pack_head(other, (made.d/"m-1.7.0/manifest.json.sig").read_bytes()), made.keys)
def test_every_flipped_byte_of_the_signature_counts(made):
    data, armor = (made.d/"m-1.7.0/manifest.json").read_bytes(), (made.d/"m-1.7.0/manifest.json.sig").read_text(); assert u.signed(data, armor, made.keys)
    raw = base64.b64decode("".join(armor.split("\n")[1:-2]))
    for i in range(len(raw)):
        b = bytearray(raw); b[i] ^= 1; assert not u.signed(data, f"-----BEGIN SSH SIGNATURE-----\n{base64.b64encode(b).decode()}\n-----END SSH SIGNATURE-----", made.keys), i
    for cut in range(0, len(raw), 7): assert not u.signed(data, f"-----BEGIN SSH SIGNATURE-----\n{base64.b64encode(raw[:cut]).decode()}\n-----END SSH SIGNATURE-----", made.keys)
def test_second_key_for_a_change_of_keys(made):
    made("1.7.0", "b1", key="evil"); made("1.7.0", "b2", key="backup"); d = made.d; both = u.pack_head((d/"m-b2/manifest.json").read_bytes(), (d/"m-evil/manifest.json.sig").read_bytes() + (d/"m-b2/manifest.json.sig").read_bytes())
    keys = u.read_keys((d/"good.pub").read_text() + (d/"backup.pub").read_text() + "ssh-rsa AAAA x\nssh-ed25519 broken\n"); assert len(keys) == 2 and u.read_head(both, keys); refused("signature", u.read_head, both, made.keys)
@pytest.mark.parametrize("edit", [lambda m: m.update(version="1.7.0-dev"), lambda m: m.update(version="../1"), lambda m: m.update(format=2), lambda m: m["root"].update(size=1 << 40), lambda m: m["boot"]["chunks"].pop(), lambda m: m.pop("fingerprint"),
    lambda m: m.update(channel="beta"), lambda m: m.update(slot_at=-1), lambda m: m.update(slot_at=True), lambda m: m["root"].update(packed=0), lambda m: m.update(hardware="x")])
def test_strange_content_is_refused_even_if_signed(made, edit): refused("format", u.read_head, head(made("1.7.0", "odd", edit=edit)), made.keys)
def test_head_has_a_limit(): refused("format", u.head_size, u.MAGIC + b"\xff\xff\xff\xff"); refused("format", u.head_size, b"<html>"); assert u.head_size(b"PISURR") is None
def test_a_bomb_does_not_get_past_the_stated_size():
    import lzma
    x = lzma.compress(bytes(50_000_000)); out = []; p = {"size": 1000, "packed": len(x), "chunks": [hashlib.sha256(x).hexdigest()], "sha256": "0" * 64}
    refused("damaged", u.Unpack(p, out.append).feed, x); assert sum(map(len, out)) <= 1000

# --- The device: selector partition, two slots, update service -------------------
def fat(path, boot=2, extra=()):
    path.write_bytes(b""); os.truncate(path, 36 << 20); subprocess.run(["mkfs.vfat", "-F", "32", "-s", "1", "-n", "PISURROUND", path], check=True, stdout=subprocess.DEVNULL)
    a = path.with_name("autoboot.txt"); a.write_bytes(slot.selector(boot)); [f.write_text("") for f in extra]
    subprocess.run(["mcopy", "-i", path, a, *extra, "::"], check=True)
needs_fat = pytest.mark.skipif(not shutil.which("mkfs.vfat") or not shutil.which("mcopy"), reason="needs dosfstools and mtools")

class Device:
    """Behaves like the Pi: the firmware starts the default slot, or once the other one after "tryboot"."""
    def __init__(self, tmp, made, monkeypatch, version="1.6.0", models=("raspberrypi,3-model-b-plus",)):
        self.d = tmp; self.made = made; self.mp = monkeypatch; self.now = 5000.; self.tryboot = False
        for n in ("run", "data", "etc"): (tmp/n).mkdir(exist_ok=True)
        for n, mb in (("p2", 8), ("p3", 8), ("p5", 12), ("p7", 12)): (tmp/n).write_bytes(random.Random(n).randbytes(1000)); os.truncate(tmp/n, mb << 20)
        fat(tmp/"p1"); self.installed = {"A": version, "B": None}; (tmp/"etc/pisurround-update-keys").write_text((made.d/"good.pub").read_text()); (tmp/"compatible").write_bytes("\0".join((*models, "brcm,bcm2837", "")).encode())
        for k, v in {"RUN": "run", "DATA": "data", "ETC": "etc"}.items(): monkeypatch.setenv("PISURROUND_UPDATE_" + k, str(tmp/v))
        monkeypatch.setenv("PISURROUND_COMPATIBLE", str(tmp/"compatible")); self.web = Fake(self); self.boot()
    def slot_hash(self, s): return [hashlib.sha256((self.d/p).read_bytes()).hexdigest() for p in {"A": ("p2", "p5"), "B": ("p3", "p7")}[s]]
    def boot(self):
        d = slot.default(self.d/"p1"); assert d in (2, 3), "the card doesn't start any more"
        n = 5 - d if self.tryboot else d; self.tryboot = False; self.slot = "A" if n == 2 else "B"; v = self.installed[self.slot]; assert v, "starts into an empty slot"
        self.mp.setattr(slot, "disk", lambda: str(self.d/"p")); self.mp.setattr(slot, "running", lambda *a: slot.SLOTS["5" if self.slot == "A" else "7"]); self.mp.setattr(slot, "RUN", self.d/"run"); os.getuid() == 0 or self.mp.setattr(slot.os, "chown", lambda *a: None)       # only root can give files away
        (self.d/"etc/pisurround-release").write_text(json.dumps({"version": v, "fingerprint": hashlib.sha256(v.encode()).hexdigest(), "repo": "o/r"})); (self.d/"run/try").unlink(missing_ok=True); self.service()
    def service(self): slot.open_slot(os.getuid(), os.getgid()); self.m = script("update"); self.u = self.m.Updater(self.web, lambda: self.now)
    def ask(self, op, **a): return asyncio.run(getattr(self.u, "op_" + op)(a))
    def fails(self, code, op, **a): refused(code, self.ask, op, **a)
    def upload(self, b, step=100_000, downgrade=False):
        async def go():
            r = asyncio.StreamReader(); [r.feed_data(b[i:i+step]) for i in range(0, len(b), step)]; r.feed_eof()
            class W: write = staticmethod(lambda x: None)
            return await self.u.op_upload({"size": len(b), "downgrade": downgrade}, r, W)
        return asyncio.run(go())
    def restart(self): self.ask("restart"); assert (self.d/"run/try").exists(); assert slot.default(self.d/"p1") == self.u.slot["default"]; self.tryboot = True; self.installed["B" if self.slot == "A" else "A"] = "1.7.0"; self.boot()
    def confirm(self): slot.select(self.d/"p1", 2 if self.slot == "A" else 3); self.service()
class Fake:
    """Instead of github.com."""
    def __init__(self, dev): self.dev = dev; self.files = {}; self.asked = []; self.error = None
    def open(self, url, limit):
        self.asked.append(url)
        if self.error: raise u.Refused(self.error)
        b = self.files.get(url.rsplit("/", 1)[1])
        if b is None: raise u.Refused("not_found")
        import io; r = io.BytesIO(b); r.hold = io.BytesIO(); return r, "v1.7.0"
    def offer(self, b): self.files = {"pisurround-update.manifest": head(b), "pisurround-update.psu": b}
@pytest.fixture
def dev(tmp_path, made, monkeypatch):
    if not shutil.which("mkfs.vfat") or not shutil.which("mcopy"): pytest.skip("needs dosfstools and mtools")
    return Device(tmp_path, made, monkeypatch)

def test_off_by_default_and_then_nothing_happens(dev, made):
    s = dev.u.state(); assert s["available"] and not s["enabled"] and not s["auto"]; dev.web.offer(made.new)
    for op in ("check", "install"): dev.fails("disabled", op, version="1.7.0")
    refused("disabled", dev.upload, made.new); assert not dev.web.asked; dev.ask("set", auto=True); assert not dev.u.state()["auto"]
def test_without_a_key_it_cannot_even_be_turned_on(dev, made):
    (dev.d/"etc/pisurround-update-keys").unlink(); (dev.d/"data/settings.json").write_text('{"enabled": true, "auto": true}'); dev.service(); s = dev.u.state(); assert not s["available"] and not s["enabled"] and s["reason"] == "no_key"
    dev.fails("no_key", "set", enabled=True); dev.fails("no_key", "check"); refused("no_key", dev.upload, made.new)
def test_full_way_from_release_to_confirmed(dev, made):
    dev.ask("set", enabled=True); dev.web.offer(made.new); old = dev.slot_hash("A"); dev.ask("check"); s = dev.u.state(); assert s["offer"]["version"] == "1.7.0" and not s["offer"]["skip"]; dev.ask("install", version="1.7.0")
    assert dev.u.state()["phase"] == "ready" and dev.slot_hash("A") == old and dev.web.asked[-1] == "https://github.com/o/r/releases/download/v1.7.0/pisurround-update.psu"
    b = bytearray(made.boot); b[b.index(b"50530001-05") + 10] = ord("7"); assert (dev.d/"p3").read_bytes()[:len(b)] == b and (dev.d/"p7").read_bytes()[:len(made.root)] == made.root
    dev.restart(); assert dev.slot == "B"; s = dev.u.state(); assert s["trial"] and s["version"] == "1.7.0" and s["last"] is None
    dev.fails("trial", "install", version="1.8.0"); refused("trial", dev.upload, made("1.8.0")); assert dev.slot_hash("A") == old          # the way back stays untouched
    dev.confirm(); s = dev.u.state(); assert not s["trial"] and s["last"] == {"version": "1.7.0", "ok": True}; dev.boot(); assert dev.slot == "B"
    dev.ask("check"); assert dev.u.state()["offer"] is None; n = made("1.8.0"); assert dev.upload(n) == {}; assert b"50530001-05" in (dev.d/"p2").read_bytes()      # and back into A
def test_unhealthy_system_goes_back_and_is_not_tried_forever(dev, made):
    dev.ask("set", enabled=True); dev.web.offer(made.new); dev.ask("check")
    for n in (1, 2):
        dev.ask("install", version="1.7.0"); dev.restart(); assert dev.slot == "B" and dev.u.state()["trial"]
        dev.boot(); s = dev.u.state(); assert dev.slot == "A" and s["version"] == "1.6.0" and s["last"] == {"version": "1.7.0", "ok": False} and s["enabled"]; dev.ask("check"); assert dev.u.state()["offer"]["skip"] == (n == 2)
def test_damaged_and_truncated_files(dev, made):
    dev.ask("set", enabled=True); h = len(head(made.new)); old = dev.slot_hash("A")
    for b in (made.new[:h - 5], made.new[:h], made.new[:h + 300_000], made.new[:-1], made.new + b"x", made.new[:h + 5000] + b"\0" + made.new[h + 5001:], made.new[:-9] + b"\0" + made.new[-8:], b"PK\3\4" + bytes(5000)):
        with pytest.raises(u.Refused) as e: dev.upload(b)
        assert str(e.value) in ("damaged", "format") and dev.u.state()["phase"] == "idle" and dev.u.log["pending"] is None; dev.fails("nothing", "restart"); dev.boot(); assert dev.slot == "A"
    assert dev.slot_hash("A") == old and dev.upload(made.new, step=7777) == {}
def test_wrong_version_or_device_never_touches_the_card(dev, made):
    dev.ask("set", enabled=True); b = dev.slot_hash("B")
    for code, f in (("hardware", made("1.7.0", "pi5", edit=lambda m: m.update(hardware=["raspberrypi,5-model-b"]))), ("downgrade", made("1.5.0", "old")), ("same", made("1.6.0")), ("min_version", made("1.9.0", "jump", edit=lambda m: m.update(min_version="1.8.0"))), ("signature", made("1.7.0", "evil2", key="evil"))): refused(code, dev.upload, f)
    assert dev.slot_hash("B") == b; assert dev.upload(made("1.5.0", "old"), downgrade=True) == {}                          # confirmed at the device
def test_replayed_old_release_is_not_an_offer(dev, made):
    dev.ask("set", enabled=True); dev.web.offer(made("1.5.0", "old")); dev.ask("check"); assert dev.u.state()["offer"] is None; dev.fails("changed", "install", version="1.5.0")
    dev.web.offer(made("1.7.0", "docs", fp=hashlib.sha256(b"1.6.0").hexdigest())); dev.ask("check"); assert dev.u.state()["offer"] is None        # same payload: nothing to do
def test_file_changed_between_looking_and_loading(dev, made):
    dev.ask("set", enabled=True); dev.web.offer(made.new); dev.ask("check"); dev.web.files["pisurround-update.psu"] = made("1.8.0"); b = dev.slot_hash("B"); dev.fails("changed", "install", version="1.7.0"); assert dev.slot_hash("B") == b
def test_power_cut_at_any_moment_of_writing(dev, made, monkeypatch):
    """The write stops after N bytes, once in every phase. Afterwards the old system starts, and the next attempt works."""
    dev.ask("set", enabled=True); old = dev.slot_hash("A"); total = len(made.boot) + len(made.root)
    class Cut(BaseException): pass
    for at in (0, 1, 500_000, len(made.boot) - 1, len(made.boot) + 1, total - 1, total):
        left = [at]; real = dev.m.Writer.put
        def put(self, f, d):
            if left[0] < len(d): real(self, f, d[:left[0]]); raise Cut
            left[0] -= len(d); real(self, f, d)
        def finish(self): raise Cut
        dev.m.Writer.put = put
        if at == total: dev.m.Writer.finish = finish
        with pytest.raises(Cut): dev.upload(made.new)
        dev.boot(); assert dev.slot == "A" and dev.slot_hash("A") == old and dev.u.state()["phase"] == "idle" and dev.u.state()["last"] is None
    dev.upload(made.new); dev.boot(); assert dev.slot == "A" and dev.u.state()["last"] is None                 # off after installing, before the restart
    dev.upload(made.new); dev.ask("restart"); dev.boot(); assert dev.slot == "A" and dev.u.state()["last"]["ok"] is False      # off while restarting: the firmware forgot the wish
    dev.upload(made.new); dev.restart(); dev.boot(); assert dev.slot == "A"                                             # off during the first start
    dev.upload(made.new); dev.restart(); dev.confirm(); dev.boot(); assert dev.slot == "B"
def test_card_that_forgets_is_noticed(dev, made):
    dev.ask("set", enabled=True); real = dev.m.Writer.check
    def check(self, k, f): f.seek(123_456); f.write(b"\0\1\2\3"); real(self, k, f)
    dev.m.Writer.check = check; refused("disk", dev.upload, made.new); assert dev.u.log["pending"] is None
def test_turning_off_stops_everything(dev, made):
    dev.ask("set", enabled=True, auto=True); dev.upload(made.new); dev.ask("set", enabled=False); s = dev.u.state(); assert not s["enabled"] and not s["auto"] and s["phase"] == "idle"; dev.fails("nothing", "restart")

# --- Selecting the slot, health check --------------------------------------------
@needs_fat
def test_selector_is_one_sector_and_keeps_the_rest(tmp_path):
    p = tmp_path/"p1"; note = tmp_path/"A note with a long name.txt"; fat(p, extra=[note]); before = p.read_bytes(); assert slot.default(p) == 2 and not slot.allowed(p); slot.select(p, 3); after = p.read_bytes(); assert slot.default(p) == 3
    diff = {i // 512 for i in range(0, len(before), 512) if before[i:i+512] != after[i:i+512]}; assert len(diff) == 1
    t = subprocess.run(["mtype", "-i", p, "::autoboot.txt"], capture_output=True, text=True).stdout; assert len(t) == 500 and "[all]\ntryboot_a_b=1\nboot_partition=3\n[tryboot]\nboot_partition=2\n" in t; assert subprocess.run(["fsck.vfat", "-n", p], stdout=subprocess.DEVNULL).returncode == 0
@needs_fat
@pytest.mark.parametrize("name,ok", [("updates", True), ("updates.txt", True), ("UPDATES.TXT", True), ("updates.txt.txt", True), ("readme.txt", False)])
def test_permission_file(tmp_path, name, ok): fat(tmp_path/"p1", extra=[tmp_path/name]); assert slot.allowed(tmp_path/"p1") is ok
@needs_fat
def test_foreign_autoboot_is_left_alone(tmp_path):
    p = tmp_path/"p1"; fat(p); a = tmp_path/"autoboot.txt"; a.write_text("[all]\nboot_partition=2\n"); subprocess.run(["mcopy", "-o", "-i", p, a, "::"], check=True)
    with pytest.raises(OSError): slot.select(p, 3)
def test_running_slot():
    assert slot.running("a root=PARTUUID=50530001-05 ro")[0] == "A" and slot.running("root=PARTUUID=50530001-07 ro") == ("B", 3, 7)
    for c in ("root=/dev/sda1", "root=PARTUUID=50530001-02 ro"):
        with pytest.raises(SystemExit): slot.running(c)
def test_health_check_needs_a_full_minute():
    def run(answers):
        t = [0.]; it = iter(answers)
        return slot.trial(lambda: next(it, answers[-1]), lambda s: t.__setitem__(0, t[0] + s), lambda: t[0]), t[0]
    assert run([None])[0] is None and 60 <= run([None])[1] < 66; assert run(["engine"] * 20 + [None])[0] is None; assert run(["net"])[0] == "net"; assert run([None] * 5 + ["control"] + [None])[0] is None; assert run([None] * 5 + ["control", None] * 200)[0] == "control"
def test_health_check_against_the_real_services(tmp_path):
    """Engine and control service really run, the network helper is missing: exactly that is reported."""
    (tmp_path/"pisurround").mkdir(); s = str(tmp_path/"pisurround/engine.sock"); assert slot.healthy(tmp_path) == "engine"; p = subprocess.Popen([S/"engine/pisurroundd", *"-i null -a null -s null -b null -o null -S".split(), s], env={**os.environ, "PISURROUND_DRY": "1"}, stderr=subprocess.DEVNULL)
    async def go():
        c = pc.Control(tmp_path/"c.json", s); loop = asyncio.get_running_loop(); assert await loop.run_in_executor(None, slot.healthy, tmp_path, 1) == "control"
        async with TestServer(pc.make_app(c, background=False)) as srv: assert await loop.run_in_executor(None, slot.healthy, tmp_path, srv.port) == "net"
    try:
        for _ in range(60):
            if slot.healthy(tmp_path) != "engine": break         # the file is there a little before the engine listens
            time.sleep(.05)
        asyncio.run(go())
    finally: p.terminate(); p.wait(5)

# --- HTTPS -------------------------------------------------------------------------
def test_only_github_and_only_https(monkeypatch):
    m = script("update"); w = m.Web(); import ssl; assert w.ctx.verify_mode == ssl.CERT_REQUIRED and w.ctx.check_hostname; seen = []
    class C:
        def __init__(self, host): self.host = host
        def request(self, meth, path, headers): seen.append((self.host, path)); assert set(headers) == {"User-Agent", "Accept"}
        def getresponse(self):
            r = type("R", (), {})(); r.status, r.headers = plan.pop(0); r.close = lambda: None; return r
        def close(self): pass
    w.connect = C; go = lambda: w.open("https://github.com/o/r/releases/latest/download/pisurround-update.manifest", 1000)
    plan = [(302, {"Location": "https://github.com/o/r/releases/download/v1.7.0/pisurround-update.manifest"}), (302, {"Location": "https://release-assets.githubusercontent.com/x?sig=1"}), (200, {"Content-Length": "9"})]; assert go()[1] == "v1.7.0" and seen[-1] == ("release-assets.githubusercontent.com", "/x?sig=1")
    for to in ("http://github.com/x", "https://github.com.evil.org/x", "https://evil.org/x", "https://github.com@evil.org/", "https://github.com:8443/x", "file:///etc/passwd", "//evil.org/x"): plan = [(302, {"Location": to})]; refused("redirect", go)
    plan = [(302, {"Location": "/loop"})] * 9; refused("redirect", go); plan = [(404, {})]; refused("not_found", go); plan = [(500, {})]; refused("server", go); plan = [(200, {"Content-Length": "1001"})]; refused("size", go); plan = [(200, {})]; refused("size", go)

# --- Control service: confirmation, upload, schedule ----------------------------------
class Panel:
    """The control service with the real update service behind it, over the real socket."""
    def __init__(self, dev, display=True):
        self.dev = dev; self.c = pc.Control(dev.d/"c.json", str(dev.d/"none")); self.c.save = lambda: None; self.t = 100.; self.c.front.menu.clock = lambda: self.t; self.up = self.c.update; self.up.path = str(dev.d/"u.sock"); self.up.clock = lambda: self.t; self.up.sound = -9999; self.c.front.dev = object() if display else None; self.m = self.c.front.menu; self.c.cfg["setup"]["done"] = True
    async def __aenter__(self):
        Path(self.up.path).unlink(missing_ok=True); self.srv = await asyncio.start_unix_server(self.dev.u.serve, self.up.path, limit=1 << 19); self.task = asyncio.ensure_future(self.up.run()); await self.until(lambda: self.up.state)
        self.cl = TestClient(TestServer(pc.make_app(self.c, background=False))); await self.cl.start_server(); return self
    async def __aexit__(self, *a): self.task.cancel(); await self.cl.close(); self.srv.close()
    async def until(self, f):
        for _ in range(500):
            if f(): return
            await asyncio.sleep(.02)
        raise AssertionError(self.up.public())
    async def post(self, **d): r = await self.cl.post("/api/update", json=d); return r.status, await r.json()
    async def press(self): self.t += 2; await self.m.press(); await asyncio.sleep(.05)
    async def send(self, ticket, b): r = await self.cl.post("/api/update/file", data=b, headers={"X-Ticket": ticket, "Content-Type": "application/octet-stream"}); return r.status, await r.json()
    @property
    def s(self): return self.up.public()
def panel(dev, f, **k):
    async def go():
        async with Panel(dev, **k) as p: await f(p)
    asyncio.run(go())
def test_turning_on_needs_the_knob_turning_off_does_not(dev):
    async def f(p):
        st, a = await p.post(op="enable", on=True); assert st == 200 and a["confirm"] in p.m.scene()[2] and not p.s["enabled"] and p.s["confirm"] == {"what": "enable", "code": a["confirm"]}
        await p.m.press(); assert not p.s["enabled"] and p.m.view == "confirm"; await p.press(); assert p.s["enabled"] and not p.s["confirm"] and p.m.view == "note"       # the first press came too early to be meant
        await p.post(op="auto", on=True); await p.m.turn(1); assert not p.s["auto"] and not p.s["confirm"]; await p.post(op="auto", on=True); await p.press(); assert p.s["auto"]
        assert (await p.post(op="enable", on=False))[0] == 200 and not p.s["enabled"] and not p.s["auto"]
    panel(dev, f)
def test_no_answer_means_no_and_nagging_is_locked(dev):
    async def f(p):
        for _ in range(3): await p.post(op="enable", on=True); assert (await p.post(op="enable", on=True))[1]["code"] == "update.error.asking"; p.t += 61; await p.m.tick(); await p.m.tick(); assert not p.s["confirm"] and p.m.view == "off"
        assert (await p.post(op="enable", on=True))[1]["code"] == "update.error.locked"; p.t += 601; assert (await p.post(op="enable", on=True))[0] == 200; assert not p.s["enabled"]
    panel(dev, f)
def test_without_display_only_the_file_on_the_card_helps(dev):
    async def f(p): assert (await p.post(op="enable", on=True))[1]["code"] == "update.error.no_display" and not p.s["enabled"]
    panel(dev, f, display=False)
    dev.u.slot["allowed"] = True; dev.now = 100
    async def g(p): assert (await p.post(op="enable", on=True))[1].get("done") and p.s["enabled"]
    panel(dev, g, display=False); dev.now = 3601; assert not dev.u.state()["allowed"]
def test_upload_in_the_browser(dev, made):
    async def f(p):
        assert (await p.post(op="upload"))[1]["code"] == "update.error.disabled"; await p.up.request("set", enabled=True); old = made("1.5.0", "old")
        k = (await p.post(op="upload"))[1]["ticket"]; assert k not in json.dumps(p.c.public()); assert (await p.send(k, made.new))[1]["code"] == "update.error.ticket"; assert (await p.send("", made.new))[0] == 400            # not confirmed yet
        await p.press(); st, a = await p.send(k, old); assert a["code"] == "update.error.downgrade"; assert (await p.send(k, made.new))[1]["code"] == "update.error.ticket"          # good for one try
        k = (await p.post(op="downgrade"))[1]["ticket"]; await p.press(); assert (await p.send(k, old))[0] == 200; await p.until(lambda: p.s["phase"] == "restarting"); assert (dev.d/"run/try").exists()
    panel(dev, f)
def test_foreign_websites_are_locked_out(dev):
    async def f(p):
        for h, body in (({"Content-Type": "text/plain"}, b"{}"), ({"Content-Type": "application/json", "Origin": "http://evil.org"}, b'{"op":"check"}'), ({"Content-Type": "application/json", "Host": "evil.org"}, b'{"op":"check"}')): assert (await p.cl.post("/api/update", data=body, headers=h)).status in (403, 415)
        assert (await p.cl.post("/api/set", data=b"{}", headers={"Content-Type": "application/octet-stream"})).status == 415; assert (await p.post(op="restart"))[0] == 400
    panel(dev, f)
def test_install_from_the_web_interface(dev, made):
    async def f(p):
        await p.up.request("set", enabled=True); assert (await p.post(op="check"))[1]["code"] == "update.error.not_found" and p.s["error"] == "not_found"; dev.web.offer(made.new); assert (await p.post(op="check"))[0] == 200 and p.s["offer"]["version"] == "1.7.0"
        assert (await p.post(op="install", version="1.6.9"))[1]["code"] == "update.error.changed"; assert (await p.post(op="install", version="1.7.0"))[0] == 200; await p.until(lambda: p.s["phase"] == "restarting")
    panel(dev, f)
def test_from_the_menu_without_further_questions(dev, made):
    async def f(p):
        dev.web.offer(made.new); m = p.m; await m.press(); await m.press()
        async def to(id):
            for _ in range(30): await m.turn(-1)
            for _ in range(30):
                if m.item().id == id: return
                await m.turn(1)
            raise AssertionError(id)
        await to("menu.update"); await m.press(); await to("menu.update_on"); await m.press(); assert p.s["enabled"]; await to("menu.update_check"); await m.press(); await to("menu.update_install"); assert m.item().value() == "1.7.0"; await m.press(); await to("menu.update_yes"); await m.press(); await p.until(lambda: p.s["phase"] == "restarting")
    panel(dev, f)
def test_schedule(dev, made, monkeypatch):
    import datetime as dt; night, day = dt.datetime(2027, 1, 1, 3, 30), dt.datetime(2027, 1, 1, 15); monkeypatch.setattr(updates.random, "random", lambda: 0)
    async def f(p):
        dev.web.offer(made.new); p.up.next = 0; await p.up.step(night); assert not dev.web.asked; await p.up.request("set", enabled=True); await p.up.step(night); assert len(dev.web.asked) == 1 and p.s["offer"]; assert 20 * 3600 <= p.up.next - p.t <= 28 * 3600
        await p.up.step(night); assert p.s["phase"] == "idle"; await p.up.request("set", auto=True); await p.up.step(day); assert p.s["phase"] == "idle"                       # allowed, but not automatic, and not by day
        p.c.status = {"active": True}; await p.up.step(night); p.c.status = {}; p.t += 1700; await p.up.step(night); assert p.s["phase"] == "idle"; p.t += 200; await p.up.step(night); assert p.s["phase"] == "ready"
        p.c.status = {"active": True}; await p.up.step(night); assert p.s["phase"] == "ready"; p.c.status = {}; p.t += 1801; await p.up.step(night); assert p.s["phase"] == "restarting"
    panel(dev, f)
def test_schedule_waits_longer_after_failures_and_skips_bad_versions(dev, made, monkeypatch):
    import datetime as dt; monkeypatch.setattr(updates.random, "random", lambda: 0); monkeypatch.setattr(updates.random, "uniform", lambda a, b: 1)
    async def f(p):
        await p.up.request("set", enabled=True, auto=True); dev.web.error = "offline"; waits = []
        for _ in range(7): p.up.next = 0; await p.up.step(); waits.append(round((p.up.next - p.t) / 3600))
        assert waits == [1, 2, 4, 8, 16, 24, 24]; dev.web.error = None; dev.web.offer(made.new); dev.u.log["bad"] = {"1.7.0": 2}; p.up.next = 0; await p.up.step(); assert p.s["offer"]["skip"]; await p.up.step(dt.datetime(2027, 1, 1, 3)); assert p.s["phase"] == "idle"
    panel(dev, f)

# --- Settings across versions, installation without two slots --------------------------------
def test_settings_survive_update_and_rollback(tmp_path):
    p = tmp_path/"config.json"; assert ver.keep_config(p, "1.6.0") is False; p.write_text('{"a": 1}'); ver.keep_config(p, "1.6.0"); assert ver.keep_config(p, "1.7.0") is True; p.write_text('{"a": 2, "new": 1}')
    assert ver.keep_config(p, "1.7.0") is False and json.loads(p.read_text())["a"] == 2; ver.keep_config(p, "1.6.0"); assert json.loads(p.read_text()) == {"a": 1} and json.loads((tmp_path/"config.1.7.0.json").read_text())["a"] == 2
    for v in ("1.7.0", "1.8.0", "1.9.0", "2.0.0", "2.1.0"): ver.keep_config(p, v)
    assert len(list(tmp_path.glob("config.*.json"))) == ver.KEEP and all(f.stat().st_mode & 0o77 == 0 for f in tmp_path.glob("config.*.json"))
def test_ordinary_installation_only_explains(tmp_path):
    c = pc.Control(tmp_path/"c.json", str(tmp_path/"no.sock")); assert c.public()["update"] == {"managed": False, "version": ver.VERSION, "confirm": None}
    async def go():
        async with TestClient(TestServer(pc.make_app(c, background=False))) as cl: r = await cl.post("/api/update", json={"op": "enable", "on": True}); assert r.status == 400 and (await r.json())["code"] == "update.error.unreachable"
    asyncio.run(go())
def test_no_key_of_a_test_in_the_repo():
    for f in (S/"keys").iterdir(): assert f.name in ("README.md", "update.pub", "backup.pub") and "PRIVATE" not in f.read_text() and (f.name == "README.md" or f.read_text().split()[2].startswith("pisurround-"))

# --- Steps of the release workflow -----------------------------------------------------------
def test_sign_and_assets(made, tmp_path):
    import zipfile; sw = tmp_path/"sw"; shutil.copytree(S/"release", sw/"release"); shutil.copytree(S/"image", sw/"image"); shutil.copytree(S/"homeassistant", sw/"homeassistant"); (sw/"keys").mkdir(); out = tmp_path/"out"; shutil.copytree(made.d/"m-1.7.0", out/"update"); (out/"PiSurround.img.xz").write_bytes(b"x")
    def sign(key): return subprocess.run(["bash", sw/"release/sign.sh", out, tmp_path/"work"], env={**os.environ, "KEY": key}, capture_output=True, text=True)
    def assets(*a): return subprocess.run([sys.executable, sw/"release/assets.py", *map(str, a)], check=True, capture_output=True, text=True).stdout
    good = (made.d/"good").read_text(); r = sign(good); assert r.returncode == 0 and "::warning::" in r.stdout and not (out/"pisurround-update.psu").exists()       # no public key in the repo
    shutil.copy(made.d/"good.pub", sw/"keys/update.pub"); r = sign(""); assert r.returncode == 0 and "::warning::" in r.stdout; assert "no signature" in assets("finish", out, "1.7.0", FP, "yes"); assert assets("needed", out/"release.json", FP) == "yes\n"
    assert sign((made.d/"evil").read_text()).returncode != 0; r = sign(good); assert r.returncode == 0 and "Valid: 1.7.0" in r.stdout, r.stderr; assert not (tmp_path/"work/key").exists() and "PRIVATE" not in r.stdout + r.stderr
    n = assets("finish", out, "1.7.0", FP, "yes"); assert "psu" in n and "Nothing changed" not in n; assert assets("needed", out/"release.json", FP) == "no\n" and assets("needed", out/"release.json", "0" * 64) == "yes\n" and assets("needed", out/"none", FP) == "yes\n"
    assert "those of version 1.7.0" in assets("finish", out, "1.7.1", FP, "no") and json.loads(zipfile.ZipFile(out/"pisurround-homeassistant.zip").read("pisurround/manifest.json"))["version"] == "1.7.1"; assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out, capture_output=True).returncode == 0
