"""Echter Netzwerk-Helfer mit nachgebautem Funkchip, damit der Assistent ohne Pi bedienbar ist. Aufruf: fake_net.py ORDNER"""
import asyncio, sys
from pathlib import Path
T = Path(sys.argv[1]); sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"tests"))
import test_net as t
m = t.load(T); m.Net.open_dns = lambda s: None
class Radio(t.FakeRadio):
    async def scan(self, ap):
        await asyncio.sleep(.2); return [{"ssid": "Zuhause", "signal": 80, "secure": True, "ok": True}, {"ssid": "Ein ziemlich langer Name 2,4 GHz", "signal": 55, "secure": True, "ok": True}, {"ssid": "Cafe", "signal": 30, "secure": False, "ok": True}, {"ssid": "Neubau", "signal": 60, "secure": True, "ok": False}]
async def main():
    n = m.Net(Radio(m, None)); srv = await asyncio.start_unix_server(n.serve, str(T/"net.sock"))
    while True: await n.tick(); await asyncio.sleep(.3)
asyncio.run(main())
