"""Network helper of the image with a simulated radio: decisions, input checks, no passwords leaking out."""
import asyncio, importlib.machinery, importlib.util, json, os, re, struct, sys
import pytest
HERE = os.path.dirname(__file__); sys.path.insert(0, os.path.join(HERE, "..", "control"))
def load(tmp):
    os.environ.update(PISURROUND_NET_RUN=str(tmp/"run"), PISURROUND_NET_DATA=str(tmp/"data"), PISURROUND_NETWORKD=str(tmp/"nd"))
    sys.dont_write_bytecode = True
    l = importlib.machinery.SourceFileLoader("pnet", os.path.join(HERE, "../image/pisurround-net")); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("pnet", l)); l.exec_module(m); return m

class FakeRadio:
    """Knows one Wi-Fi "Home" with the password "secret123"."""
    dev = "wlan0"
    def __init__(self, m, clock): self.m, self.t, self.log, self.events, self.eth, self.kind, self.range, self.guest, self.names, self.boots = m, clock, [], [], None, None, True, False, [], 0
    def present(self): return True
    def address(self, dev=None): return {"sta": "192.168.1.50", "ap": self.m.ADDR}.get(self.kind)
    def ethernet(self): return self.eth
    async def scan(self, ap): self.log.append("scan"); return None if ap else [{"ssid": "Home", "signal": 80, "secure": True, "ok": True}]
    async def country(self, cc): self.log.append(cc)
    async def awake(self): self.log.append("awake")
    async def stop(self): self.kind = None
    async def start(self, conf, network):
        self.conf = conf; self.kind = None; self.events = []
        if "mode=2" in conf: self.kind = "ap"; self.log.append("ap"); assert "DHCPServer=yes" in network
        else:
            self.log.append("sta"); assert "DHCP=yes" in network
            if not self.range or b"Home".hex() not in conf: self.events = ["<3>CTRL-EVENT-NETWORK-NOT-FOUND "] * 3
            elif self.m.derive("Home", "secret123") in conf: self.kind = "sta"; self.events = ["<3>CTRL-EVENT-CONNECTED - Connection to aa completed"]
            else: self.events = ['<3>CTRL-EVENT-SSID-TEMP-DISABLED id=0 ssid="Home" auth_failures=1 duration=10 reason=WRONG_KEY']
        return True
    def alive(self): return True
    async def carrier(self): return self.kind == "sta" and self.range
    async def guests(self): return self.guest
    def nameservers(self): return ["192.168.1.1"] if self.kind == "sta" else []
    async def renamed(self, n): self.names.append(n)
    async def reboot(self): self.boots += 1

class Rig:
    def __init__(self, tmp, monkeypatch):
        self.m = load(tmp); self.now = 1000.; self.tmp = tmp; real = asyncio.sleep
        async def fast(s): self.now += s; await real(0)
        monkeypatch.setattr(self.m.asyncio, "sleep", fast); self.boot()
        monkeypatch.setattr(self.m.Net, "open_dns", lambda s: None)
    def boot(self): self.r = FakeRadio(self.m, lambda: self.now); self.n = self.m.Net(self.r, lambda: self.now)
    async def op(self, op, **a): r = await getattr(self.n, "op_" + op)(a); await self.settle(); return r
    async def settle(self):
        if self.n.job: await self.n.job
    async def run(self, s):
        end = self.now + s
        while self.now < end: self.now += 1; await self.n.tick()
def go(f, tmp, mp): asyncio.run(f(Rig(tmp, mp)))

def test_first_boot_opens_hotspot_and_good_password_joins(tmp_path, monkeypatch):
    async def f(r):
        await r.run(1); s = r.n.state(); assert s["mode"] == "hotspot" and s["hotspot"] == {"ssid": r.n.cfg["name"], "password": "pisurround", "address": "10.51.0.1"} and r.r.log[0] == "scan"
        assert (await r.op("scan"))["networks"][0]["ssid"] == "Home"                      # list from before the hotspot
        await r.op("wifi", ssid="Home", password="secret123"); s = r.n.state(); assert (s["mode"], s["ssid"], s["ip"], s["hotspot"], s["error"]) == ("station", "Home", "192.168.1.50", None, None)
        f = tmp_path/"data/net.json"; assert "secret123" not in f.read_text() and f.stat().st_mode & 0o777 == 0o600
        assert (tmp_path/"run/resolv.conf").read_text() == "nameserver 192.168.1.1\n"
        r.boot(); await r.run(1); assert r.n.mode == "station" and "awake" in r.r.log and "ap" not in r.r.log         # next boot: straight to the Wi-Fi
    go(f, tmp_path, monkeypatch)
def test_wrong_password_returns_to_hotspot_and_keeps_old_network(tmp_path, monkeypatch):
    async def f(r):
        await r.run(1); await r.op("wifi", ssid="Home", password="wrong-wrong"); s = r.n.state()
        assert s["mode"] == "hotspot" and s["error"] == {"code": "password", "ssid": "Home"} and s["saved"] is None
        await r.op("wifi", ssid="Home", password="secret123"); await r.op("wifi", ssid="Neighbour", password="something"); s = r.n.state()
        assert (s["mode"], s["ssid"], s["error"]) == ("station", "Home", {"code": "missing", "ssid": "Neighbour"})
    go(f, tmp_path, monkeypatch)
def test_lost_wifi_falls_back_after_a_while_and_returns(tmp_path, monkeypatch):
    async def f(r):
        await r.run(1); await r.op("wifi", ssid="Home", password="secret123"); await r.op("finish"); r.r.range = False; await r.run(100); assert r.n.mode == "station"
        await r.run(40); assert r.n.mode == "hotspot" and r.n.state()["error"]["code"] == "lost"
        r.r.guest = True; r.r.range = True; await r.run(400); assert r.n.mode == "hotspot"     # don't kick anyone out
        r.r.guest = False; await r.run(100); assert r.n.mode == "station"
        r.boot(); r.r.range = False; await r.run(60); assert "ap" not in r.r.log; await r.run(100); assert r.n.mode == "hotspot"
    go(f, tmp_path, monkeypatch)
def test_cable_only(tmp_path, monkeypatch):
    async def f(r):
        r.r.eth = "192.168.1.9"; await r.run(5); assert r.n.mode == "hotspot"                  # not set up yet
        await r.op("finish"); await r.run(2); assert r.n.mode == "off"; await r.run(50); assert r.n.mode == "off"
        await r.op("hotspot", on=True); assert r.n.mode == "hotspot"; await r.run(600); assert r.n.mode == "hotspot"; await r.run(400); assert r.n.mode == "off"
        r.r.eth = None; await r.run(3); assert r.n.mode == "hotspot"
        with pytest.raises(r.m.Bad): await r.op("hotspot", on=False)
    go(f, tmp_path, monkeypatch)
def test_bad_input_is_refused_and_nothing_can_be_injected(tmp_path, monkeypatch):
    async def f(r):
        await r.run(1); before = json.dumps(r.n.cfg)
        for op, a in (("wifi", {"ssid": "", "password": "12345678"}), ("wifi", {"ssid": "x" * 33}), ("wifi", {"ssid": "a\nb", "password": "12345678"}), ("wifi", {"ssid": "a", "password": "short"}), ("wifi", {"ssid": ["a"]}),
                      ("region", {"country": "de"}), ("region", {"timezone": "../../etc/passwd"}), ("region", {"timezone": "Europe/Nowhere"}), ("name", {"name": 'x"\nY=1'}), ("name", {"name": "$(reboot)"}), ("hotspot", {"on": 1}), ("hotspot_password", {"password": "short"})):
            with pytest.raises(r.m.Bad): await r.op(op, **a)
        assert json.dumps(r.n.cfg) == before
        c = r.m.wpa_conf("sta", "DE", '"}\nnetwork={', "ab" * 32); assert c.count("network={") == 1 and '"' not in c
        await r.op("region", country="AT", timezone="Europe/Vienna"); assert os.readlink(tmp_path/"data/localtime") == "/usr/share/zoneinfo/Europe/Vienna"
        await r.op("name", name="Küche Süd"); await r.op("name", name="Küche Süd"); await asyncio.sleep(0); assert (tmp_path/"data/name.env").read_text() == 'NAME="Küche Süd"\n' and r.r.names == ["Küche Süd"]
    go(f, tmp_path, monkeypatch)

def test_every_device_gets_its_own_lasting_hotspot_name(tmp_path, monkeypatch):
    async def f(r):
        names = set()
        for i in range(12):
            monkeypatch.setattr(r.m, "DATA", tmp_path/f"d{i}"); r.boot(); a = r.n.cfg["name"]; names.add(a); assert re.fullmatch(r"PiSurround-[A-Z0-9]{4}", a) and not set(a[11:]) & set("01258BGIOQSZ")
            r.boot(); assert r.n.cfg["name"] == a                                               # the same after a restart
            await r.run(1); assert f"ssid={a.encode().hex()}" in r.r.conf and r.n.state()["hotspot"]["ssid"] == a; await r.op("region", country="AT"); r.boot(); assert r.n.cfg["name"] == a
        assert len(names) >= 11
    go(f, tmp_path, monkeypatch)

SCAN = """BSS aa:bb:cc:dd:ee:01(on wlan0)
\tfreq: 2437
\tcapability: ESS Privacy ShortSlotTime (0x0411)
\tsignal: -48.00 dBm
\tSSID: Caf\\xc3\\xa9 Mia
\tRSN:\t * Version: 1
\t\t * Authentication suites: PSK SAE
BSS aa:bb:cc:dd:ee:02(on wlan0)
\tcapability: ESS Privacy (0x0411)
\tsignal: -70.00 dBm
\tSSID: Only3
\tRSN:\t * Version: 1
\t\t * Authentication suites: SAE
BSS aa:bb:cc:dd:ee:03(on wlan0)
\tcapability: ESS (0x0401)
\tsignal: -60.00 dBm
\tSSID: Open
BSS aa:bb:cc:dd:ee:04(on wlan0)
\tsignal: -30.00 dBm
\tSSID: 
BSS aa:bb:cc:dd:ee:05(on wlan0)
\tcapability: ESS Privacy (0x0411)
\tsignal: -80.00 dBm
\tSSID: Caf\\xc3\\xa9 Mia
\tRSN:\t * Version: 1
\t\t * Authentication suites: PSK
"""
def test_scan_list(tmp_path):
    n = load(tmp_path).parse_scan(SCAN); assert [(x["ssid"], x["signal"], x["secure"], x["ok"]) for x in n] == [("Café Mia", 100, True, True), ("Open", 80, False, True), ("Only3", 60, True, False)]
def test_captive_dns(tmp_path):
    m = load(tmp_path); q = lambda t: b"\x12\x34\x01\x00\0\1\0\0\0\0\0\0\7captive\5apple\3com\0" + struct.pack(">HH", t, 1)
    a = m.dns_reply(q(1)); assert a[:2] == b"\x12\x34" and a[6:8] == b"\0\1" and a[-4:] == bytes([10, 51, 0, 1]); assert m.dns_reply(q(28))[6:8] == b"\0\0"
    for bad in (b"", b"\0" * 12, q(1)[:-3], q(1)[:12] + b"\xc0\x0c\0\1\0\1", a): assert m.dns_reply(bad) is None

def test_web_api_hides_password_and_redirects_phones(tmp_path, monkeypatch):
    import pisurround_control as pc, netclient; from aiohttp.test_utils import TestClient, TestServer
    async def f(r):
        await r.run(1); sock = str(tmp_path/"n.sock"); srv = await asyncio.start_unix_server(r.n.serve, sock)
        monkeypatch.setattr(r.m, "OPS", r.m.OPS); c = pc.Control(tmp_path/"c.json", str(tmp_path/"no.sock")); c.net.path = sock; t = asyncio.create_task(c.net.run())
        async with TestClient(TestServer(pc.make_app(c, background=False))) as cl:
            for _ in range(200):
                await asyncio.get_running_loop().run_in_executor(None, lambda: None)
                if c.net.state: break
            assert c.front.menu.scene() == ("hotspot", r.n.cfg["name"], "pisurround", "10.51.0.1"); s = await (await cl.get("/api/state")).json()
            assert s["net"]["mode"] == "hotspot" and s["net"]["hotspot"] == {"ssid": r.n.cfg["name"], "address": "10.51.0.1"} and s["config"]["setup"] == {"done": False, "step": "language"}
            x = await cl.get("/generate_204", headers={"Host": "connectivitycheck.gstatic.com"}, allow_redirects=False); assert x.status == 302 and x.headers["Location"] == "http://10.51.0.1/#wizard"
            assert (await cl.get("/", headers={"Host": "pisurround.local"}, allow_redirects=False)).status == 200 and (await cl.get("/nothing")).status == 404
            async def net(op, host=None, **a): q = await cl.post("/api/net", json={"op": op, **a}, headers={"Host": host} if host else {}); return q.status, await q.text()
            assert (await net("scan"))[0] == 200; assert (await net("reset"))[0] == 400 and (await net("name", name="x"))[0] == 400     # not from the browser
            assert (await net("scan", host="evil.example.com"))[0] == 403; st, b = await net("wifi", ssid="Home", password="short"); assert st == 400 and "8 to 63" in b and json.loads(b)["code"] == "net.error.wifi_password"
            assert (await net("wifi", ssid="Home", password="secret123"))[0] == 200; await r.settle(); assert "secret123" not in json.dumps(r.n.state()) and r.m.derive("Home", "secret123") not in json.dumps(r.n.state())
        t.cancel(); srv.close()
    go(f, tmp_path, monkeypatch)
