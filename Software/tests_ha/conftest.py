import asyncio, os, subprocess, sys, time
from pathlib import Path
import pytest
from pytest_socket import enable_socket, socket_allow_hosts
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/"homeassistant"))

@pytest.fixture(autouse=True)
def custom(enable_custom_integrations, socket_enabled):
    socket_allow_hosts(["127.0.0.1", "127.0.0.2", "::1"], allow_unix_socket=True)
    import homeassistant.loader as l, custom_components
    p = str(ROOT/"homeassistant/custom_components")
    if p not in custom_components.__path__: custom_components.__path__.insert(0, p) if isinstance(custom_components.__path__, list) else setattr(custom_components, "__path__", [p, *custom_components.__path__])
    yield

@pytest.fixture(autouse=True)
async def core(hass):
    """Always there in reality. The assistant, which voice depends on, needs it."""
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, "homeassistant", {})

class Device:
    """Real engine (without a sound card) plus the real control service as separate processes."""
    def __init__(self, d, port):
        self.d, self.port, self.p = d, port, []
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s: s.bind(("127.0.0.1", 0)); self.meta = s.getsockname()[1]
    def start(self):
        env = {**os.environ, "PISURROUND_DRY": "1", "PISURROUND_CONFIG": str(self.d/"c.json"), "PISURROUND_SOCKET": str(self.d/"e.sock"), "PISURROUND_PORT": str(self.port), "PISURROUND_META_PORT": str(self.meta), "PISURROUND_BUSCTL": "/nonexistent", "PISURROUND_UPDATE_SOCKET": str(self.d/"update.sock"), "PISURROUND_MEDIA_SOCKET": str(self.d/"media.sock"), "PISURROUND_ANNOUNCE_SOCKET": str(self.d/"announce.sock")}
        self.p = [subprocess.Popen([ROOT/"engine/pisurroundd", "-i", "null", "-a", "null", "-s", "null", "-b", "null", "-o", "null", "-S", self.d/"e.sock"], env=env, stderr=subprocess.DEVNULL),
                  subprocess.Popen(["/usr/local/bin/python3", ROOT/"control/pisurround_control.py"], env=env, stdout=subprocess.DEVNULL), *self.more(env)]
        import urllib.request, json
        for _ in range(100):
            try:
                if json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/state", timeout=1))["online"]: return
            except OSError: pass
            time.sleep(.1)
        raise RuntimeError("device doesn't start")
    def more(self, env): return []
    def stop(self):
        for p in self.p: p.terminate()
        for p in self.p: p.wait(10)
        self.p = []

@pytest.fixture
def device(tmp_path):
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    d = Device(tmp_path, port); d.start(); yield d; d.stop()

@pytest.fixture
def image(tmp_path):
    """Like the ready-made image: with an update service (without GitHub and without a card)."""
    import json, socket, urllib.request
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    # Its clock starts at zero, like a device that was just switched on (as in tests_ui/serve.py). Otherwise the uptime of this computer would count, and after an hour the knob is needed
    fresh = "import runpy, sys, time; t = time.monotonic; z = t(); time.monotonic = lambda: t() - z; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
    d = Device(tmp_path, port); d.more = lambda env: [subprocess.Popen(["/usr/local/bin/python3", "-c", fresh, ROOT/"tests_ui/fake_update.py", tmp_path], env=env)]; d.start()
    for _ in range(100):
        if json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1))["update"]["managed"]: break
        time.sleep(.1)
    yield d; d.stop()
