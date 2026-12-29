"""Runs the web interface with simulated Wi-Fi, updates and Spotify, for looking at it or taking pictures. Usage: python3 tests_ui/serve.py [port] [debug], then open http://localhost:PORT
debug: as if debug.txt was on the card"""
import os, signal, subprocess, sys, tempfile, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent; T = Path(tempfile.mkdtemp()); n = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
# The update service starts its clock at zero, like a device that was just switched on. An hour later it would ask for a press on the knob, which is missing here.
FRESH = "import runpy, sys, time; t = time.monotonic; z = t(); time.monotonic = lambda: t() - z; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
env = {**os.environ, "PISURROUND_DRY": "1", "PISURROUND_CONFIG": str(T/"c.json"), "PISURROUND_SOCKET": str(T/"e.sock"), "PISURROUND_PORT": str(n), "PISURROUND_NET_SOCKET": str(T/"net.sock"), "PISURROUND_META_PORT": str(n + 1000), "PISURROUND_TLS_PORT": str(n + 2000),
       "PISURROUND_UPDATE_SOCKET": str(T/"update.sock"), "PISURROUND_SOLOIST_SOCKET": str(T/"soloist.sock"), "PISURROUND_SOLOIST_WS": f"http://127.0.0.1:{n + 3000}", "PISURROUND_REQUESTS": str(T), "PISURROUND_BUSCTL": str(R/"tests_ui/fake_bluez.py"), "PISURROUND_FAKE_BLUEZ": str(T), "PISURROUND_NEARBY": "5C:17:CF:44:55:66",
       **({"PISURROUND_DEBUG": "/usr/bin/env"} if "debug" in sys.argv[2:] else {}),              # any file that belongs to root will do
        "PISURROUND_ANALYZE": str(R/"engine/pisurround-analyze"), "PISURROUND_DEMO_ROOM": f"{sys.executable} {R/'demo/simulate.py'} {R/'engine/pisurround-offline'}"}
ps = [subprocess.Popen([sys.executable, R/"tests_ui/fake_net.py", T]), subprocess.Popen([sys.executable, R/"tests_ui/fake_soloist.py", T, str(n + 3000)]), subprocess.Popen([sys.executable, "-c", FRESH, R/"tests_ui/fake_update.py", T]), subprocess.Popen([R/"engine/pisurroundd", *"-i null -a null -s null -b null -o null -S".split(), T/"e.sock"], env=env, stderr=subprocess.DEVNULL), subprocess.Popen([sys.executable, R/"control/pisurround_control.py"], env=env)]
signal.signal(signal.SIGTERM, lambda *_: sys.exit())             # so that the helpers end, too
try: ps[-1].wait()
except KeyboardInterrupt: pass
finally: [p.terminate() for p in ps]
