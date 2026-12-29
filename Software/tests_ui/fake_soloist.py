"""Real loader without Spotify: it "loads" a player, and the simulated player logs in after a moment. Usage: fake_soloist.py FOLDER PORT"""
import asyncio, importlib.machinery, importlib.util, json, os, sys, time
from pathlib import Path
from aiohttp import web
T = Path(sys.argv[1]); D = T/"soloist"; I = Path(__file__).resolve().parent.parent/"image"; sys.dont_write_bytecode = True
for k, n in (("SOLOIST_RUN", "run"), ("SOLOIST_DATA", "data"), ("SPOTIFY_RUN", "player")): (D/n).mkdir(parents=True, exist_ok=True); os.environ["PISURROUND_" + k] = str(D/n)
l = importlib.machinery.SourceFileLoader("soloist", str(I/"pisurround-soloist")); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("soloist", l)); l.exec_module(m)
class Fake(m.Loader):
    async def fetch(self):
        for p in range(0, 96, 5): self.show("loading", p); await asyncio.sleep(.15)
        self.file.write_bytes(b"x"); self.log["checked"] = int(time.time()); (D/"player/build").write_text(str(int(time.time()) - 86400)); return True
async def main():
    f = Fake()
    async def ws(r):
        if not (D/"run/ready").exists(): raise web.HTTPServiceUnavailable()
        s = web.WebSocketResponse(); await s.prepare(r); await s.send_json({"type": "auth_state", "logged_in": False}); await asyncio.sleep(3); await s.send_json({"type": "auth_state", "logged_in": True})
        while (D/"run/ready").exists(): await asyncio.sleep(.2)
        await s.close(); return s
    app = web.Application(); app.add_routes([web.get("/", ws)]); r = web.AppRunner(app); await r.setup(); await web.TCPSite(r, "127.0.0.1", int(sys.argv[2])).start()
    await asyncio.start_unix_server(f.serve, str(T/"soloist.sock"), limit=1 << 16); await f.watch()
asyncio.run(main())
