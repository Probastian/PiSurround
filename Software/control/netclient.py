"""Connection to the network helper (only in the ready-made image). Without the helper, state stays None and the interface
shows nothing of it. The helper has root rights and only knows a fixed list of requests, see image/pisurround-net."""
import asyncio, ipaddress, json, os, re
from i18n import DEFAULT, Err, table

SOCKET = os.environ.get("PISURROUND_NET_SOCKET", "/run/pisurround-net/net.sock")
WEB = ("scan", "wifi", "forget", "hotspot", "hotspot_password", "region", "finish")      # allowed from the browser
OWN_NAMES = re.compile(r"[a-z0-9-]+(\.(local|lan|home|internal|fritz\.box|home\.arpa|localdomain))?", re.I)

class Net:
    prefix = "net.error."
    def __init__(self, ctl, path=SOCKET): self.c, self.path, self.state, self.w, self.wait, self.n = ctl, path, None, None, {}, 0
    async def request(self, op, timeout=20, **args):
        if not self.w: raise Err(self.prefix + "unreachable")
        self.n += 1; k = self.n; f = self.wait[k] = asyncio.get_running_loop().create_future()
        try:
            self.w.write((json.dumps({**args, "op": op, "id": k}) + "\n").encode()); await self.w.drain()
            a = await asyncio.wait_for(f, timeout)
        except (OSError, asyncio.TimeoutError): raise Err(self.prefix + "timeout")
        finally: self.wait.pop(k, None)
        if not a.get("ok"): k = f"{self.prefix}{a.get('error')}"; raise Err(k if k in table(DEFAULT) else self.prefix + "failed")
        return a
    async def run(self):
        while True:
            try:
                r, self.w = await asyncio.open_unix_connection(self.path, limit=262144)
                self.hello()
                while line := await r.readline():
                    m = json.loads(line)
                    if "state" in m:
                        if m["state"] != self.state: old, self.state = self.state, m["state"]; self.changed(old); await self.c.broadcast()
                    elif m.get("id") in self.wait and not self.wait[m["id"]].done(): self.wait[m["id"]].set_result(m)
            except (OSError, ValueError): pass
            finally:
                if self.w: self.w.close()
                self.w = None
                for f in self.wait.values():
                    if not f.done(): f.set_result({"ok": False})
            await asyncio.sleep(1 if self.state is None else .3)
    def hello(self): self.w.write((json.dumps({"op": "name", "name": self.c.cfg["name"], "id": 0}) + "\n").encode())
    def changed(self, old): self.c.front.menu.net_changed(old, self.state)
    def public(self):
        """For browser and Home Assistant: without the hotspot password."""
        if not self.state: return None
        s = {k: v for k, v in self.state.items() if k != "hotspot"}
        s["hotspot"] = {k: v for k, v in self.state["hotspot"].items() if k != "password"} if self.state.get("hotspot") else None
        return s
    def foreign(self, host):
        """In the hotspot, phones ask for other sites to look for internet access. Those requests end up at the setup wizard."""
        h = (self.state or {}).get("hotspot")
        if not h: return None
        return None if own_host(host) else f"http://{h['address']}/#wizard"

def own_host(host):
    """Only addresses a device on a home network can have. Protects the network requests from other websites using DNS rebinding."""
    name = re.sub(r":\d+$", "", host or "").strip("[]")
    try: ipaddress.ip_address(name); return True
    except ValueError: return bool(OWN_NAMES.fullmatch(name))
