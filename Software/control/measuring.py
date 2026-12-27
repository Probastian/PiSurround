"""Measuring the room with a phone: plays the signal, takes the recording, keeps the proposal until somebody applies it.

Browsers only allow the microphone on https pages. So while somebody measures, and only then, a second small server with
a certificate made on this device listens on its own port. It offers the measuring page and nothing else."""
import asyncio, json, os, re, ssl, time
from pathlib import Path
from aiohttp import web
import calibration as cal
import i18n
from i18n import Err

PORT = int(os.environ.get("PISURROUND_TLS_PORT", "8443"))
IDLE = 20 * 60                                                   # s until the https server closes by itself
CERT_DAYS = 800                                                  # Apple devices refuse more than 825
STATIC = Path(__file__).parent / "static"
DEMO = os.environ.get("PISURROUND_DEMO_ROOM")                    # demo only: program that writes a recording from an invented room

class Measuring:
    def __init__(self, ctl):
        self.ctl, self.playing, self.busy, self.level, self.places, self.reference = ctl, None, False, -36, [], None
        self.xover = None; self.hiccup = False; self.problem = None; self.stop_ = None; self.runner = None; self.idle = None; self.used = 0; self.back = "/"; self.cache = None, None; self.lock = asyncio.Lock()

    # --- state
    def limit(self): return min(cal.LEVELS[1], self.ctl.cfg["max_db"])
    def proposal(self):
        if not self.places: return None
        key = [id(p) for p in self.places], self.xover, self.reference, json.dumps(self.ctl.cfg["room"])
        if key != self.cache[0]: self.cache = key, cal.propose(self.places, self.xover, self.reference, self.ctl.cfg["room"])
        return self.cache[1]
    def public(self):
        return {"state": "playing" if self.playing else "analyzing" if self.busy else "idle", "channel": (self.playing or {}).get("channel"), "level": min(self.level, self.limit()),
                "limits": [cal.LEVELS[0], self.limit()], "places": len(self.places), "max_places": cal.MAX_POSITIONS, "problem": self.problem, "proposal": self.proposal(), "demo": bool(DEMO)}

    # --- sound
    async def play(self, level, tell):
        """Plays the measuring signal once. It hangs on a connection of its own: if that breaks, the engine falls silent."""
        c = self.ctl
        if self.playing or self.busy: raise Err("measure.error.busy")
        if isinstance(level, bool) or not isinstance(level, (int, float)) or not cal.LEVELS[0] <= level <= self.limit(): raise Err("error.range", low=cal.LEVELS[0], high=self.limit())
        if self.places and self.xover != self.crossover(): self.places = []        # another crossover, the old positions don't match any more
        await c.testtone("off"); self.level = level; self.problem = None; self.playing = {"channel": None}; self.stop_ = asyncio.Event(); w = None
        try:
            try: r, w = await asyncio.wait_for(asyncio.open_unix_connection(c.engine.path), 2)
            except (OSError, asyncio.TimeoutError): raise Err("measure.error.engine")
            async def say(line): w.write(line.encode() + b"\n"); await w.drain(); a = await asyncio.wait_for(r.readline(), 2); return json.loads(a) if a else {"ok": False}
            self.xover = self.crossover(); a = await say(f"measure start {level}")
            for _ in range(5):                                   # the previous one may still be fading out
                if a.get("error") == "busy": await asyncio.sleep(.1); a = await say(f"measure start {level}")
            if not a["ok"]: raise Err("measure.error.busy" if a.get("error") == "busy" else "measure.error.output")
            first = a["xruns"]; end = time.monotonic() + a["total"] + 8; self.hiccup = False
            while a["running"]:
                await tell(a)
                if a["channel"] != self.playing["channel"]: self.playing["channel"] = a["channel"]; await c.broadcast()
                if self.stop_.is_set(): raise Err("measure.error.stopped")
                if time.monotonic() > end or not a["out_open"]: raise Err("measure.error.output")
                try: await asyncio.wait_for(self.stop_.wait(), .2)
                except asyncio.TimeoutError: pass
                a = await say("measure")
                if not a["ok"]: raise Err("measure.error.engine")
            self.hiccup = a["xruns"] != first
        except (OSError, asyncio.TimeoutError, ValueError) as e:
            if isinstance(e, (Err, ConnectionResetError)): raise
            raise Err("measure.error.engine")
        finally:
            if w: w.close()
            self.playing = None; await c.broadcast()
    def crossover(self): c = self.ctl.cfg; return c["profiles"][c["profile"]]["crossover"]

    # --- recording
    async def take(self, data, more=False, processed=False):
        if self.playing or self.busy: raise Err("measure.error.busy")
        self.busy = True; self.problem = None; await self.ctl.broadcast()
        try:
            if self.xover is None: raise cal.reject("not_found")
            if self.hiccup: raise cal.reject("hiccup")
            place = cal.judge(await cal.analyze(data, self.xover), self.xover, processed)
            self.places = [*self.places, place][:cal.MAX_POSITIONS] if more and self.places else [place]
            try: self.proposal()
            except Err: self.reference = None                    # the typed distance can't belong to this position
        except Err as e: self.problem = {"code": e.code, "text": e.text()}; raise
        finally: self.busy = False; await self.ctl.broadcast()

    async def simulate(self):
        """Demo: an invented room instead of a microphone."""
        p = await asyncio.create_subprocess_exec(*DEMO.split(), str(self.xover), str(self.level), str(len(self.places)), json.dumps(self.ctl.cfg["room"]), stdout=asyncio.subprocess.PIPE)
        out, _ = await p.communicate(); return out

    # --- result
    async def apply(self):
        p = self.proposal(); c = self.ctl
        if not p: raise Err("measure.error.nothing")
        old = c.cfg["calibration"]; new = {"on": True, "filters_on": True, "date": int(time.time()), **p, "previous": {k: v for k, v in old.items() if k != "previous"} if old else None}
        if not cal.check(new): raise Err("measure.error.nothing")
        c.cfg = {**c.cfg, "calibration": new}; self.places = []; self.problem = None; await c.push()
    async def undo(self):
        c = self.ctl; now = c.cfg["calibration"]
        if not now: raise Err("measure.error.nothing")
        old = now.get("previous"); c.cfg = {**c.cfg, "calibration": {**old, "previous": None} if old and cal.check(old) else None}; await c.push()

    # --- https, only while measuring
    def certificate(self):
        """Self-signed, made on this device, valid for nothing else. The key never leaves the folder of this service."""
        d = self.ctl.path.parent / "tls"; key, crt, stamp = d / "key.pem", d / "cert.pem", d / "made"; now = time.time()
        try: made = float(stamp.read_text())
        except (OSError, ValueError): made = 0
        if key.exists() and crt.exists() and made - 86400 < now < made + (CERT_DAYS - 30) * 86400: return crt, key
        import subprocess, socket
        d.mkdir(mode=0o700, parents=True, exist_ok=True); os.chmod(d, 0o700); name = socket.gethostname().split(".")[0]; name = name if re.fullmatch(r"[A-Za-z0-9-]{1,63}", name) else "pisurround"
        for f in (key, crt): f.unlink(missing_ok=True)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-sha256", "-days", str(CERT_DAYS), "-subj", f"/CN={name}.local", "-addext", f"subjectAltName=DNS:{name}.local,DNS:pisurround.local",
                        "-addext", "extendedKeyUsage=serverAuth", "-addext", "basicConstraints=critical,CA:FALSE", "-keyout", str(key), "-out", str(crt)], check=True, capture_output=True, timeout=60, umask=0o077)
        os.chmod(key, 0o600); stamp.write_text(str(now)); return crt, key

    async def open(self):
        async with self.lock:
            self.used = time.monotonic()
            if self.runner: return
            try:
                crt, key = await asyncio.get_running_loop().run_in_executor(None, self.certificate); cx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); cx.minimum_version = ssl.TLSVersion.TLSv1_2; cx.load_cert_chain(crt, key)
                r = web.AppRunner(self.app(), access_log=None); await r.setup()
                try: await web.TCPSite(r, None, PORT, ssl_context=cx).start()
                except OSError: await r.cleanup(); raise
            except Exception as e: print("Measuring page:", e); raise Err("measure.error.https")
            self.runner = r; self.idle = asyncio.create_task(self.watch())
    async def watch(self):
        while time.monotonic() - self.used < IDLE or self.playing or self.busy: await asyncio.sleep(15)
        self.idle = None; await self.close()
    async def close(self):
        if self.stop_: self.stop_.set()
        if self.idle: self.idle.cancel(); self.idle = None
        r, self.runner = self.runner, None
        if r: await r.cleanup()

    def app(self):
        @web.middleware
        async def guard(req, handler):
            o = req.headers.get("Origin"); self.used = time.monotonic()
            if o and o.split("//")[-1] != req.host: raise web.HTTPForbidden()
            if req.method != "GET" and req.content_type != ("audio/wav" if req.path == "/api/measure/recording" else "application/json"): raise web.HTTPUnsupportedMediaType()
            try: return await handler(req)
            except Err as e: return web.json_response({"ok": False, "error": e.text(), "code": e.code}, status=400)
            except (ValueError, KeyError, TypeError, AttributeError): return web.json_response({"ok": False, "error": i18n.t("error.request"), "code": "error.request"}, status=400)
        a = web.Application(middlewares=[guard], client_max_size=65536); a.add_routes(self.routes(page="/"))
        async def lang(r):
            if r.match_info["code"] not in i18n.CODES: raise web.HTTPNotFound()
            return web.FileResponse(i18n.DIR / f"{r.match_info['code']}.json", headers={"Cache-Control": "no-cache"})
        a.add_routes([web.get("/lang/{code}.json", lang)]); return a

    def routes(self, page="/measure"):
        ok = lambda: web.json_response({"ok": True})
        def file(name):
            async def f(r): return web.FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})
            return f
        async def state(r): return web.json_response({**self.public(), "language": self.ctl.cfg["language"], "back": self.back})
        async def open_(r):
            d = await r.json(); host = r.host.rsplit(":", 1)[0] if re.search(r":\d+$", r.host) else r.host; self.places = [] if d.get("fresh") else self.places
            if not re.fullmatch(r"[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\]", host): raise Err("error.request")
            self.back = f"http://{r.host}/#" + ("wizard" if d.get("wizard") else "calibration"); self.problem = None
            if d.get("here"): return web.json_response({"ok": True, "url": "/measure"})          # this page may already use the microphone (localhost)
            await self.open(); return web.json_response({"ok": True, "url": f"https://{host}:{PORT}/"})
        async def play(r):
            d = await r.json(); s = web.StreamResponse(headers={"Content-Type": "application/x-ndjson", "Cache-Control": "no-store"})
            async def tell(a):                                   # this answer lasts as long as the sound; if the phone disappears, the sound stops
                if not s.prepared: await s.prepare(r)
                if r.transport is None or r.transport.is_closing(): raise ConnectionResetError
                await s.write(json.dumps({k: a[k] for k in ("pos", "total", "channel")}).encode() + b"\n")
            try: await self.play(d["level"], tell); end = {"done": True}
            except Err as e:
                if not s.prepared: raise
                end = {"error": e.text(), "code": e.code}
            except ConnectionResetError: return s
            try: await s.write(json.dumps(end).encode() + b"\n"); await s.write_eof()
            except ConnectionResetError: pass
            return s
        async def stop(r):
            if self.stop_: self.stop_.set()
            return ok()
        async def recording(r):
            if self.playing or self.busy: raise Err("measure.error.busy")
            if (r.content_length or 0) > cal.MAX_UPLOAD: raise cal.reject("long")
            data = bytearray()
            async for part in r.content.iter_chunked(1 << 16):
                data += part
                if len(data) > cal.MAX_UPLOAD: raise cal.reject("long")
            await self.take(data, r.query.get("place") == "more", r.query.get("processed") == "1"); return web.json_response({"ok": True, "places": len(self.places)})
        async def simulate(r):
            if not DEMO or self.xover is None: raise web.HTTPNotFound()
            await self.take(await self.simulate(), (await r.json()).get("place") == "more"); return web.json_response({"ok": True, "places": len(self.places)})
        async def reference(r):
            d = await r.json(); v = None
            if d.get("distance") is not None:
                if d.get("channel") not in cal.SATS or isinstance(d["distance"], bool) or not isinstance(d["distance"], (int, float)) or not .2 <= d["distance"] <= 20: raise Err("error.range", low=.2, high=20)
                v = {"channel": d["channel"], "distance": d["distance"]}
            old, self.reference = self.reference, v
            try: self.proposal()
            except Err: self.reference = old; raise
            await self.ctl.broadcast(); return ok()
        async def apply(r): await self.apply(); return ok()
        async def undo(r): await self.undo(); return ok()
        async def discard(r): self.places = []; self.problem = None; await self.ctl.broadcast(); return ok()
        p = "/api/measure"
        both = [web.get(page, file("measure.html")), web.get("/measure.js", file("measure.js")), web.get(p, state), web.post(p + "/play", play), web.post(p + "/stop", stop), web.post(p + "/recording", recording), web.post(p + "/simulate", simulate)]
        return both if page == "/" else both + [web.get("/room.js", file("room.js")), web.post(p + "/open", open_), web.post(p + "/reference", reference), web.post(p + "/apply", apply), web.post(p + "/undo", undo), web.post(p + "/discard", discard)]
