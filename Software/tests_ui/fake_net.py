"""Real network helper with a simulated radio, so the wizard can be used without a Pi. Usage: fake_net.py FOLDER"""
import asyncio, sys
from pathlib import Path
T = Path(sys.argv[1]); sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"tests"))
import test_net as t
m = t.load(T); m.Net.open_dns = lambda s: None
class Radio(t.FakeRadio):
    async def scan(self, ap):
        await asyncio.sleep(.2); return [{"ssid": "Home", "signal": 80, "secure": True, "ok": True}, {"ssid": "A rather long network name 2.4 GHz", "signal": 55, "secure": True, "ok": True}, {"ssid": "Cafe", "signal": 30, "secure": False, "ok": True}, {"ssid": "Office", "signal": 60, "secure": True, "ok": False}]
async def main():
    n = m.Net(Radio(m, None)); srv = await asyncio.start_unix_server(n.serve, str(T/"net.sock"))
    while True: await n.tick(); await asyncio.sleep(.3)
asyncio.run(main())
