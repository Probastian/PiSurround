"""Real update service without a card and without GitHub: it "finds" version 9.9.0 and pretends to install it. Usage: fake_update.py FOLDER"""
import asyncio, importlib.machinery, importlib.util, json, os, sys, time
from pathlib import Path
T = Path(sys.argv[1]); D = T/"update"; I = Path(__file__).resolve().parent.parent/"image"; sys.path.insert(0, str(I)); sys.dont_write_bytecode = True
for n in ("run", "data", "etc"): (D/n).mkdir(parents=True, exist_ok=True); os.environ["PISURROUND_UPDATE_" + n.upper()] = str(D/n)
(D/"etc/pisurround-update-keys").write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + "A" * 43 + " nobody has the other half\n")
(D/"etc/pisurround-release").write_text(json.dumps({"version": "1.6.0", "fingerprint": "0" * 64, "repo": "example/pisurround"}))
(D/"run/slot.json").write_text(json.dumps({"slot": "A", "boot": "", "root": "", "trial": False, "allowed": True, "default": 2}))
l = importlib.machinery.SourceFileLoader("upd", str(I/"pisurround-update")); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("upd", l)); l.exec_module(m)
NOTES = "### New\n- **oled:** Show the version (1234567)\n- Look for updates and install them from the browser (1234568)\n\n### Fixed\n- Everything else (1234569)\n"
class Fake(m.Updater):
    async def op_check(self, d):
        self.need(); self.show("checking"); await asyncio.sleep(.3); self.offer = {"version": "9.9.0", "date": "2027-01-15", "notes": NOTES, "size": 91_000_000}; self.log["checked"] = int(time.time()); self.show("idle"); return {}
    async def op_install(self, d):
        self.need(slot=True)
        for p in range(0, 101, 10): self.show("installing", p); await asyncio.sleep(.15)
        self.log["pending"] = {"version": "9.9.0", "slot": "B"}; self.show("ready", 100); return {}
    async def op_restart(self, d): await asyncio.sleep(.5); self.rel["version"] = "9.9.0"; self.offer = None; self.log["last"] = {"version": "9.9.0", "ok": True}; self.log["pending"] = None; self.show("idle"); return {}
async def main(): await asyncio.start_unix_server(Fake().serve, str(T/"update.sock"), limit=1 << 19); await asyncio.Event().wait()
asyncio.run(main())
