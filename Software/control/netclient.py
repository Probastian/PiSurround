"""Verbindung zum Netzwerk-Helfer (nur im fertigen Image). Fehlt der Helfer, bleibt state None und die Oberfläche
zeigt nichts davon. Der Helfer hat Root-Rechte und kennt nur eine feste Liste von Aufträgen, siehe image/pisurround-net."""
import asyncio, ipaddress, json, os, re

SOCKET = os.environ.get("PISURROUND_NET_SOCKET", "/run/pisurround-net/net.sock")
WEB = ("scan", "wifi", "forget", "hotspot", "hotspot_password", "region", "finish")      # aus dem Browser erlaubt
OWN_NAMES = re.compile(r"[a-z0-9-]+(\.(local|lan|home|internal|fritz\.box|home\.arpa|localdomain))?", re.I)

class Net:
    def __init__(self, ctl, path=SOCKET): self.c, self.path, self.state, self.w, self.wait, self.n = ctl, path, None, None, {}, 0
    async def request(self, op, **args):
        if not self.w: raise ValueError("Netzwerk-Dienst nicht erreichbar")
        self.n += 1; k = self.n; f = self.wait[k] = asyncio.get_running_loop().create_future()
        try:
            self.w.write((json.dumps({**args, "op": op, "id": k}) + "\n").encode()); await self.w.drain()
            a = await asyncio.wait_for(f, 20)
        except (OSError, asyncio.TimeoutError): raise ValueError("Netzwerk-Dienst antwortet nicht")
        finally: self.wait.pop(k, None)
        if not a.get("ok"): raise ValueError(a.get("error") or "Netzwerk-Fehler")
        return a
    async def run(self):
        while True:
            try:
                r, self.w = await asyncio.open_unix_connection(self.path, limit=262144)
                self.w.write((json.dumps({"op": "name", "name": self.c.cfg["name"], "id": 0}) + "\n").encode())
                while line := await r.readline():
                    m = json.loads(line)
                    if "state" in m:
                        if m["state"] != self.state: old, self.state = self.state, m["state"]; self.c.front.menu.net_changed(old, self.state); await self.c.broadcast()
                    elif m.get("id") in self.wait and not self.wait[m["id"]].done(): self.wait[m["id"]].set_result(m)
            except (OSError, ValueError): pass
            finally:
                if self.w: self.w.close()
                self.w = None
                for f in self.wait.values():
                    if not f.done(): f.set_result({"ok": False})
            await asyncio.sleep(1 if self.state is None else .3)
    def public(self):
        """Für Browser und Home Assistant: ohne das Hotspot-Passwort."""
        if not self.state: return None
        s = {k: v for k, v in self.state.items() if k != "hotspot"}
        s["hotspot"] = {k: v for k, v in self.state["hotspot"].items() if k != "password"} if self.state.get("hotspot") else None
        return s
    def foreign(self, host):
        """Im Hotspot fragt das Handy nach fremden Seiten, um Internet zu suchen. Diese Fragen landen beim Assistenten."""
        h = (self.state or {}).get("hotspot")
        if not h: return None
        return None if own_host(host) else f"http://{h['address']}/#assistent"

def own_host(host):
    """Nur Adressen, die ein Gerät im Heimnetz haben kann. Schützt die Netzwerk-Aufträge vor fremden Webseiten mit umgebogenem DNS."""
    name = re.sub(r":\d+$", "", host or "").strip("[]")
    try: ipaddress.ip_address(name); return True
    except ValueError: return bool(OWN_NAMES.fullmatch(name))
