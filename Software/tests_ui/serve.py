"""Runs the web interface with simulated Wi-Fi and updates, for looking at it or taking pictures. Usage: python3 tests_ui/serve.py [port], then open http://localhost:PORT"""
import os, subprocess, sys, tempfile, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent; T = Path(tempfile.mkdtemp()); n = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
env = {**os.environ, "PISURROUND_DRY": "1", "PISURROUND_CONFIG": str(T/"c.json"), "PISURROUND_SOCKET": str(T/"e.sock"), "PISURROUND_PORT": str(n), "PISURROUND_NET_SOCKET": str(T/"net.sock"), "PISURROUND_META_PORT": str(n + 1000), "PISURROUND_TLS_PORT": str(n + 2000),
       "PISURROUND_UPDATE_SOCKET": str(T/"update.sock"), "PISURROUND_ANALYZE": str(R/"engine/pisurround-analyze"), "PISURROUND_DEMO_ROOM": f"{sys.executable} {R/'demo/simulate.py'} {R/'engine/pisurround-offline'}"}
ps = [subprocess.Popen([sys.executable, R/"tests_ui/fake_net.py", T]), subprocess.Popen([sys.executable, R/"tests_ui/fake_update.py", T]), subprocess.Popen([R/"engine/pisurroundd", *"-i null -a null -s null -b null -o null -S".split(), T/"e.sock"], env=env, stderr=subprocess.DEVNULL), subprocess.Popen([sys.executable, R/"control/pisurround_control.py"], env=env)]
try: ps[-1].wait()
except KeyboardInterrupt: pass
finally: [p.terminate() for p in ps]
