"""Version of this software, and what happens to the settings when it changes.

The version isn't written down in the code: the release sets it from the Git tag, build.sh and install.sh put it into version.txt."""
import os, re
from pathlib import Path

try: VERSION = (Path(__file__).parent / "version.txt").read_text().strip() or "0.0.0-dev"
except OSError: VERSION = "0.0.0-dev"
KEEP = 3                         # settings of this many older versions are kept

def order(v):
    m = re.match(r"(\d+)\.(\d+)\.(\d+)(-dev)?", v); return (*map(int, m.group(1, 2, 3)), 0 if m[4] else 1) if m else (0, 0, 0, 0)
def copy(a, b):
    t = b.with_name(b.name + ".tmp"); fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(a.read_bytes()); f.flush(); os.fsync(f.fileno())
    os.replace(t, b)
def keep_config(path, now=VERSION):
    """Call before the settings are read. After an update, the settings of the old version stay next to the new ones.
    If an older version runs again (rollback), it gets back exactly the file it wrote itself, not one it may not understand. True if the version changed."""
    path = Path(path); mark = path.with_name("config.version"); saved = lambda v: path.with_name(f"config.{re.sub(r'[^0-9A-Za-z.+-]', '', v)}.json")
    try:
        old = mark.read_text().strip() if mark.exists() else None
        if old == now or not path.exists():
            if old != now and path.parent.is_dir(): mark.write_text(now)
            return False
        if old:
            copy(path, saved(old))
            if order(now) < order(old) and saved(now).exists(): copy(saved(now), path); print(f"Back from {old}: using the settings of {now}")
            for f in sorted(path.parent.glob("config.*.json"), key=lambda f: f.stat().st_mtime, reverse=True)[KEEP:]: f.unlink()
        mark.write_text(now); return bool(old)
    except OSError as e: print("Settings not backed up:", e); return False
