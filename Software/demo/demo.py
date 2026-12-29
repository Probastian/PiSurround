"""PiSurround on a computer: the real control service and engine, plus a page with a virtual front panel.

Port 8085: the web interface, as on the device. Port 8086: display and knobs next to it.
Simulated: the Wi-Fi radio (network "Home", password "secret123"), three Bluetooth devices, what is playing, and a living room for measuring with the phone. There is no sound output."""
import asyncio, base64, os, shutil, subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parent.parent; D = Path("/data") if Path("/data").is_dir() else Path(tempfile.mkdtemp()); T = Path(tempfile.mkdtemp())
os.environ.update(PISURROUND_DRY="1", PISURROUND_CONFIG=str(D/"config.json"), PISURROUND_SOCKET=str(T/"engine.sock"), PISURROUND_NET_SOCKET=str(T/"net.sock"),
                  PISURROUND_REQUESTS=str(T), PISURROUND_BUSCTL=str(R/"tests_ui/fake_bluez.py"), PISURROUND_FAKE_BLUEZ=str(T), PISURROUND_META_PORT="5599", PISURROUND_ANALYZE=str(T/"engine/pisurround-analyze"),
                  PISURROUND_DEMO_ROOM=f"{sys.executable} {R/'demo/simulate.py'} {T/'engine/pisurround-offline'}")
sys.path.insert(0, str(R/"control"))
from aiohttp import web
import pisurround_control as pc

class Panel:
    """Stands in for the OLED driver and keeps the last picture."""
    mode, size = "1", (128, 32)
    def __init__(self): self.on, self.bits, self.level = False, bytes(512), 255
    def contrast(self, v): self.level = v
    def show(self): self.on = True
    def hide(self): self.on = False
    def clear(self): self.bits = bytes(512)
    def display(self, im): self.bits = im.tobytes()

PLAY = {"nothing": {}, "tv": {"tv_format": "dolby_digital"}, "spotify": {}}
SONG = {"title": "Northern Light", "artist": "Example Band", "album": "Example Album"}

async def main():
    b = T/"engine"; shutil.copytree(R/"engine", b, ignore=shutil.ignore_patterns("pisurroundd", "pisurround-offline", "pisurround-analyze"))
    subprocess.run(["make", "-s", "-C", str(b), "all", "CFLAGS=-O2 -ffast-math -fno-finite-math-only"], check=True)
    procs = [subprocess.Popen([str(b/"pisurroundd"), *"-i null -a null -s null -b null -o null -S".split(), os.environ["PISURROUND_SOCKET"]], stderr=subprocess.DEVNULL),
             subprocess.Popen([sys.executable, str(R/"tests_ui/fake_net.py"), str(T)])]
    ctl = pc.Control(); panel = Panel(); ctl.front.opener = lambda: panel; playing = "nothing"; heard = "tv"
    send, song = ctl.engine.send, ctl.now.current
    async def fake(*a, **k):
        """Switches like the engine, only that nothing really plays."""
        nonlocal heard
        r = await send(*a, **k)
        if a and a[0] == "status" and r:
            on = [playing] if playing != "nothing" else []
            heard = r[0]["source"] if not r[0]["auto"] else on[0] if on else heard
            r = [{**r[0], **PLAY[playing], "source": heard, "active": heard in on, "playing": on}, *r[1:]]
        return r
    ctl.engine.send = fake; ctl.now.current = lambda: SONG if playing == heard == "spotify" else song()
    knob = {"menu": {"left": lambda: ctl.front.menu.turn(-1), "right": lambda: ctl.front.menu.turn(1), "press": ctl.front.menu.press, "long": ctl.front.menu.long},
            "volume": {"left": lambda: ctl.action("volume_down"), "right": lambda: ctl.action("volume_up"), "press": lambda: ctl.action("mute"), "long": lambda: ctl.action("next_profile")}}
    async def page(r): return web.FileResponse(Path(__file__).parent/"index.html", headers={"Cache-Control": "no-cache"})
    async def ws(r):
        nonlocal playing
        o = r.headers.get("Origin", "")
        if o.split("//")[-1] != r.host: raise web.HTTPForbidden()
        s = web.WebSocketResponse(heartbeat=20); await s.prepare(r)
        async def pictures():
            last = None
            while True:
                now = {"on": panel.on, "level": panel.level, "bits": base64.b64encode(panel.bits).decode(), "playing": playing}
                if now != last: await s.send_json(now); last = now
                await asyncio.sleep(.03)
        t = asyncio.create_task(pictures())
        try:
            async for m in s:
                d = m.json()
                if d.get("play") in PLAY: playing = d["play"]
                elif (f := knob.get(d.get("knob"), {}).get(d.get("do"))): await f()
        finally: t.cancel()
        return s
    front = web.Application(); front.add_routes([web.get("/", page), web.get("/ws", ws)]); runners = []
    for app, port in ((pc.make_app(ctl), 8085), (front, 8086)):
        n = web.AppRunner(app, access_log=None); await n.setup(); await web.TCPSite(n, "0.0.0.0", port).start(); runners.append(n)
    print("Ready. Wi-Fi in the wizard: \"Home\" with the password \"secret123\". Ctrl+C stops the demo.", flush=True)
    import signal; end = asyncio.Event()
    for g in (signal.SIGINT, signal.SIGTERM): asyncio.get_running_loop().add_signal_handler(g, end.set)
    try: await end.wait()
    finally:
        for n in runners: await n.cleanup()
        for p in procs: p.terminate()
asyncio.run(main())
