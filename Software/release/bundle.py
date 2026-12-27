#!/usr/bin/env python3
"""Makes the update file (OTA bundle) out of the two partition images. The format is described in image/updatefile.py.

  bundle.py payload BOOT.img ROOT.img OUTDIR   compress and write manifest.json (build.sh does this, no key needed)
  bundle.py join OUTDIR TARGET SIGNATURE...    manifest + signatures + payload -> TARGET.psu and TARGET.manifest
  bundle.py verify FILE KEY.pub...             check a finished file completely, exactly like the device does
Environment for "payload": PISURROUND_VERSION, PISURROUND_FINGERPRINT, PISURROUND_NOTES (file with the changelog), PISURROUND_MIN_VERSION."""
import datetime, hashlib, json, os, subprocess, sys
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "image"))
import updatefile as u

SLOT = b"root=PARTUUID=50530001-05"           # in cmdline.txt; the installer changes the last digit for the other slot

def sha(p):
    with open(p, "rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()
def part(img, out):
    subprocess.run(["xz", "-6", "-T0", "--check=crc32", "-c", str(img)], stdout=open(out, "wb"), check=True)
    with open(out, "rb") as f: chunks = [hashlib.sha256(c).hexdigest() for c in iter(lambda: f.read(u.CHUNK), b"")]
    return {"size": Path(img).stat().st_size, "sha256": sha(img), "packed": Path(out).stat().st_size, "chunks": chunks}
def payload(boot, root, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); b = Path(boot).read_bytes(); assert b.count(SLOT) == 1, "cmdline.txt must contain the slot exactly once"
    notes = os.environ.get("PISURROUND_NOTES", ""); notes = Path(notes).read_text() if notes else ""
    m = {"format": 1, "name": "pisurround", "channel": "stable", "version": os.environ["PISURROUND_VERSION"], "min_version": os.environ.get("PISURROUND_MIN_VERSION", "1.6.0-dev"), "date": datetime.date.today().isoformat(),
         "hardware": list(u.MODELS), "fingerprint": os.environ["PISURROUND_FINGERPRINT"], "notes": notes[:20000], "slot_at": b.index(SLOT) + len(SLOT) - 1, "boot": part(boot, out / "boot.xz"), "root": part(root, out / "root.xz")}
    d = json.dumps(m, ensure_ascii=False, separators=(",", ":")).encode()
    if "-" not in m["version"]: u.check_manifest(d)                  # a development build has no valid release version, and nobody signs it
    (out / "manifest.json").write_bytes(d)
def join(src, target, *sigs):
    src = Path(src); head = u.pack_head((src / "manifest.json").read_bytes(), b"".join(Path(s).read_bytes() for s in sigs)); u.head_size(head)
    Path(target + ".manifest").write_bytes(head)
    with open(target + ".psu", "wb") as f:
        f.write(head)
        for p in ("boot.xz", "root.xz"):
            with open(src / p, "rb") as g:
                while c := g.read(u.CHUNK): f.write(c)
def verify(file, *pubs):
    keys = u.read_keys("\n".join(Path(p).read_text() for p in pubs))
    with open(file, "rb") as f:
        n = u.head_size(f.read(u.HEAD_MAX)) or 0; f.seek(0); m = u.read_head(f.read(n), keys)
        for k in ("boot", "root"):
            x = u.Unpack(m[k], lambda d: None)
            while x.left(): x.feed(f.read(min(u.CHUNK, x.left())) or sys.exit("too short"))
            x.finish()
        assert not f.read(1), "data after the end"
    print("Valid:", m["version"], m["fingerprint"][:12])

if __name__ == "__main__":
    cmd = {"payload": payload, "join": join, "verify": verify}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if not cmd: sys.exit(__doc__)
    cmd(*sys.argv[2:])
