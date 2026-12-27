#!/usr/bin/env python3
"""Small helpers of the release workflow.

  assets.py needed RELEASE.json FINGERPRINT          "yes" if image and update have to be built again
  assets.py finish FOLDER VERSION FINGERPRINT BUILT  adds Home Assistant integration, release.json and checksums, prints the end of the release notes"""
import hashlib, json, sys, zipfile
from pathlib import Path
S = Path(__file__).resolve().parent.parent; HA = S / "homeassistant/custom_components/pisurround"

def needed(file, fingerprint):
    try: old = json.loads(Path(file).read_text()); same = old["fingerprint"] == fingerprint and (old["signed"] or not any((S / "keys").glob("*.pub")))
    except (OSError, ValueError, KeyError, TypeError): same = False
    return "no" if same else "yes"
def homeassistant(target, version):
    """For config/custom_components. Always the same bytes for the same content."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p for p in HA.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            d = f.read_bytes()
            if f.name == "manifest.json": d = (json.dumps({**json.loads(d), "version": version}, indent=2) + "\n").encode()
            i = zipfile.ZipInfo(f"pisurround/{f.relative_to(HA)}", (2026, 1, 1, 0, 0, 0)); i.external_attr = 0o644 << 16; i.compress_type = zipfile.ZIP_DEFLATED; z.writestr(i, d)
def finish(folder, version, fingerprint, built):
    o = Path(folder); homeassistant(o / "pisurround-homeassistant.zip", version); info = o / "release.json"; signed = (o / "pisurround-update.manifest").exists()
    if built == "yes": info.write_text(json.dumps({"device_version": version, "fingerprint": fingerprint, "signed": signed}) + "\n")
    device = json.loads(info.read_text())["device_version"]; text = "\n---\n"
    if device != version: text += f"**Nothing changed for the device.** Image and update are those of version {device}, installed devices stay as they are.\n\n"
    text += "| File | What for |\n|---|---|\n| `PiSurround.img.xz` | New card: write it with Raspberry Pi Imager |\n"
    text += "| `pisurround-update.psu` | Update an installed device from a file, under Setup > Updates |\n" if signed else ""
    text += "| `pisurround-homeassistant.zip` | Home Assistant integration, unpack into `config/custom_components` |\n"
    if not signed: text += "\nThis release has no signature, so devices can't install it over the network.\n"
    files = [f for f in sorted(o.iterdir()) if f.is_file() and f.name != "SHA256SUMS"]
    (o / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files)); return text

if __name__ == "__main__":
    if sys.argv[1:2] == ["needed"]: print(needed(*sys.argv[2:]))
    elif sys.argv[1:2] == ["finish"]: print(finish(*sys.argv[2:]), end="")
    else: sys.exit(__doc__)
