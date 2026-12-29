"""Debug mode: debug.txt was on the card when the device was switched on. Then everything that otherwise needs somebody at the device works in the
web interface, too. From here it can only be switched off, never on. See docs/diagnosis.md."""
import asyncio, os, stat
from pathlib import Path
from i18n import Err

REQUESTS = Path(os.environ.get("PISURROUND_REQUESTS", "/run/pisurround-control"))
FLAG = Path(os.environ.get("PISURROUND_DEBUG", "/run/pisurround-debug/on"))
WAIT = 10                        # seconds for image/pisurround-diagnose to delete debug.txt and then the flag

def on(path=None, owner=0):
    """Only root can say so (image/pisurround-diagnose), in a folder this service can't write to. Checked at every request."""
    path = Path(path or FLAG)
    try: folder, file = os.lstat(path.parent), os.lstat(path)
    except OSError: return False
    return stat.S_ISDIR(folder.st_mode) and stat.S_ISREG(file.st_mode) and all(s.st_uid == owner and not s.st_mode & 0o022 for s in (folder, file))
def ask(what):
    """systemd waits for exactly these file names."""
    try: (REQUESTS / what).touch()
    except OSError: raise Err("debug.error.failed") from None

async def web(ctl, d):
    op = d.get("op")
    if op not in ("off", "poweroff", "reset"): raise Err("error.unknown", field="op")
    if not on(): raise Err("debug.error.device_only")
    if op == "poweroff": ask("poweroff")
    elif op == "reset": await ctl.net.request("reset")
    else:
        ask("debug-off"); end = asyncio.get_running_loop().time() + WAIT
        while on():
            if asyncio.get_running_loop().time() > end: raise Err("debug.error.card")
            await asyncio.sleep(.2)
        ctl.update.tickets = {}                          # permissions that nobody confirmed at the device end with it
        await ctl.broadcast()
