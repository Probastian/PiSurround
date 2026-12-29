"""Updates from the point of view of the control service: confirmation at the device, the nightly schedule and the way of an uploaded file to the
update service. Checking and writing happens over there (image/pisurround-update). Without that service, state stays None: nothing is updated from here."""
import asyncio, datetime, json, os, random, secrets, time
import debug
from i18n import DEFAULT, Err, t, table
from netclient import Net
from version import VERSION

SOCKET = os.environ.get("PISURROUND_UPDATE_SOCKET", "/run/pisurround-update/update.sock")
ASK = 60                         # how long the question stays on the display
TICKET = 600                     # how long a confirmed upload may wait for its file
NIGHT = range(3, 5)              # hours in which automatic updates may restart the device
QUIET = 1800                     # and only if nothing has played for so long
WHAT = ("enable", "auto", "upload", "downgrade")

class Updates(Net):
    prefix = "update.error."
    def __init__(self, ctl, path=SOCKET, clock=time.monotonic):
        super().__init__(ctl, path); self.clock = clock; self.question = None; self.tickets = {}; self.no = 0; self.locked = 0; self.jobs = set(); self.sound = clock(); self.next = clock() + random.uniform(600, 3600); self.fails = 0
    def hello(self): pass
    def changed(self, old): pass
    def public(self):
        q = self.question; base = {"managed": bool(self.state), "version": VERSION, "confirm": {"what": q["what"], "code": q["code"]} if q and q["what"] in WHAT else None}
        return {**base, **self.state} if self.state else base
    async def withdraw(self, what):
        """The question on the display isn't needed any more."""
        if self.question and self.question["what"] == what: self.question = None; self.c.front.menu.sleep(); await self.c.broadcast()
    def display(self): return self.c.front.dev is not None

    # --- Confirmation at the device ---------------------------------------
    async def confirm(self, what, action):
        """The web interface has no password. So whatever weakens the protection needs somebody standing in front of the device,
        or a file on the card: updates.txt for one hour, debug.txt until it is switched off."""
        if (self.state or {}).get("allowed") or debug.on(): await action(); return {"done": True}
        if not self.display(): raise Err("update.error.no_display")
        if self.clock() < self.locked: raise Err("update.error.locked")
        if self.question: raise Err("update.error.asking")
        self.question = {"what": what, "code": f"{secrets.randbelow(900) + 100}", "action": action, "since": self.clock()}
        self.c.front.menu.ask(t("update.ask." + what), t("update.ask.how", code=self.question["code"]), ASK); await self.c.broadcast(); return {"confirm": self.question["code"]}
    async def answer(self, yes):
        """From the menu knob, or no answer at all."""
        q, self.question = self.question, None
        if not q: return
        if yes and self.clock() - q["since"] < 1: self.question = q; return False            # that press was meant for something else
        if yes:
            self.no = 0
            try: await q["action"]()
            except ValueError as e: print("Update:", e)
        else:
            self.no += 1
            if self.no >= 3: self.no = 0; self.locked = self.clock() + 600          # nobody gets worn down with questions
        await self.c.broadcast(); return True

    # --- Requests from the browser and Home Assistant ----------------------
    def later(self, job):
        async def go():
            try: await job
            except ValueError as e: print("Update:", e)
        k = asyncio.ensure_future(go()); self.jobs.add(k); k.add_done_callback(self.jobs.discard)
    async def install(self, version):
        await self.request("install", timeout=3600, version=version); await self.request("restart")
    async def web(self, d):
        op, on = d.get("op"), d.get("on")
        if not self.state: raise Err("update.error.unreachable")
        if op in ("enable", "auto"):
            if not isinstance(on, bool): raise Err("error.value", field="on")
            args = {"enabled": on} if op == "enable" else {"auto": on}
            if op == "auto" and on and not self.state["enabled"]: raise Err("update.error.disabled")
            if op == "enable" and on and not self.state["available"]: raise Err("update.error.no_key")
            async def go(): await self.request("set", **args)
            if on and not self.state[next(iter(args))]: return await self.confirm(op, go)
            await go(); return {}
        if op == "cancel":
            if self.question: await self.withdraw(self.question["what"] if self.question["what"] in WHAT else None)
            await self.request("cancel"); return {}
        if not self.state["enabled"]: raise Err("update.error.disabled")
        if op == "check": await self.request("check", timeout=120); return {}
        if op == "install":
            o = self.state.get("offer")
            if not o or d.get("version") not in (None, o["version"]): raise Err("update.error.changed")
            if self.state["trial"]: raise Err("update.error.trial")
            self.later(self.install(o["version"])); return {}
        if op in ("upload", "downgrade"):
            k = secrets.token_urlsafe(18)
            async def go(): self.tickets = {k: (op, self.clock() + TICKET)}
            return {"ticket": k, **await self.confirm(op, go)}
        raise Err("error.unknown", field="op")
    async def receive(self, ticket, size, chunks):
        """Passes the file on without storing it. The ticket is good for exactly one try."""
        what, until = self.tickets.pop(ticket, (None, 0)) if isinstance(ticket, str) else (None, 0)
        if self.clock() >= until: raise Err("update.error.ticket")
        try: r, w = await asyncio.open_unix_connection(self.path, limit=262144)
        except OSError: raise Err("update.error.unreachable")
        async def result():
            while line := await r.readline():
                m = json.loads(line)
                if "ok" in m or "go" in m: return m
            return {"ok": False}
        def check(a):
            if not a.get("ok") and not a.get("go"): k = f"update.error.{a.get('error')}"; raise Err(k if k in table(DEFAULT) else "update.error.failed")
        try:
            w.write((json.dumps({"op": "upload", "size": size, "downgrade": what == "downgrade", "id": 1}) + "\n").encode()); check(await asyncio.wait_for(result(), 20))
            end = asyncio.ensure_future(result())
            async for c in chunks:
                if end.done(): break
                try: w.write(c); await w.drain()
                except OSError: break
            check(await asyncio.wait_for(end, 600))
        except (OSError, asyncio.TimeoutError): raise Err("update.error.timeout") from None
        finally: w.close()
        self.later(self.request("restart"))

    # --- Schedule ----------------------------------------------------------
    def playing(self): return bool(self.c.status.get("active") or self.c.test or not self.c.cfg["setup"]["done"])
    async def step(self, now=None):
        """Once a minute: look for a new version about once a day, install at night while it's quiet."""
        c = self.clock(); s = self.state
        if self.playing(): self.sound = c
        if not s or not s["enabled"] or not s["repo"] or s["phase"] not in ("idle", "ready"): return
        if c >= self.next and s["phase"] == "idle":
            try: await self.request("check", timeout=120); self.fails = 0; self.next = c + random.uniform(20, 28) * 3600
            except ValueError: self.fails += 1; self.next = c + min(24, 2 ** (self.fails - 1)) * 3600 * random.uniform(.8, 1.2)
            return
        o = s["offer"]; now = now or datetime.datetime.now()
        if not s["auto"] or s["trial"] or now.hour not in NIGHT or c - self.sound < QUIET: return
        if s["phase"] == "ready": await self.request("restart")
        elif o and not o["skip"] and random.random() < .05: await self.request("install", timeout=3600, version=o["version"])       # 5 % a minute: not every device at once
    async def auto(self):
        while True:
            await asyncio.sleep(60)
            try: await self.step()
            except ValueError as e: print("Update:", e)
