"""The PiSurround update file: format, signature check and unpacking. Standard library plus the system's libcrypto, nothing else.

    MAGIC | u32 length | manifest (JSON) | u32 length | SSH signatures | boot.xz | root.xz

Everything before boot.xz is the "head". It is also published on its own, so a device can look for updates without loading the whole file.
The signature covers the exact bytes of the manifest, the manifest holds a SHA-256 of every compressed megabyte: nothing unverified is ever unpacked."""
import base64, ctypes, ctypes.util, hashlib, json, lzma, re, struct

MAGIC = b"PISURROUND-UPDATE-1\n"; NAMESPACE = "pisurround-update"
CHUNK = 1 << 20; HEAD_MAX = 256 * 1024
LIMITS = {"boot": 48 << 20, "root": 640 << 20}             # size of a slot, see build.sh
MODELS = ("raspberrypi,3-model-b", "raspberrypi,3-model-b-plus", "raspberrypi,4-model-b")

class Refused(ValueError):
    """Why an update isn't accepted, as a code that the control service translates (update.error.*)."""

def version(v):
    """Sort key. '1.6.0-dev+abc' comes before '1.6.0'."""
    m = re.fullmatch(r"(\d{1,5})\.(\d{1,5})\.(\d{1,5})(-dev)?(\+[0-9A-Za-z.]{1,40})?", v if isinstance(v, str) else "")
    if not m: raise Refused("format")
    return int(m[1]), int(m[2]), int(m[3]), 0 if m[4] else 1

# --- Signature: what "ssh-keygen -Y sign" writes ------------------------------
def _s(b): return struct.pack(">I", len(b)) + b
def _take(b):
    if len(b) < 4: raise Refused("signature")
    n = struct.unpack(">I", b[:4])[0]
    if n > len(b) - 4: raise Refused("signature")
    return b[4:4 + n], b[4 + n:]
def read_keys(text):
    """Public Ed25519 keys, one per line as in id_ed25519.pub."""
    out = []
    for l in text.splitlines():
        p = l.split()
        if len(p) < 2 or p[0] != "ssh-ed25519": continue
        try: kind, rest = _take(base64.b64decode(p[1], validate=True)); key, rest = _take(rest)
        except ValueError: continue
        if kind == b"ssh-ed25519" and len(key) == 32 and not rest: out.append(key)
    return out
def ed25519(key, sig, data):
    try: c = ctypes.CDLL("libcrypto.so.3")
    except OSError: c = ctypes.CDLL(ctypes.util.find_library("crypto"))          # tests on other systems
    p = ctypes.c_void_p
    for f, r, a in (("EVP_PKEY_new_raw_public_key", p, [ctypes.c_int, p, ctypes.c_char_p, ctypes.c_size_t]), ("EVP_MD_CTX_new", p, []), ("EVP_DigestVerifyInit", ctypes.c_int, [p] * 5),
                    ("EVP_DigestVerify", ctypes.c_int, [p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]), ("EVP_MD_CTX_free", None, [p]), ("EVP_PKEY_free", None, [p])):
        q = getattr(c, f); q.restype, q.argtypes = r, a
    k = c.EVP_PKEY_new_raw_public_key(1087, None, key, 32); m = c.EVP_MD_CTX_new()            # 1087 = NID_ED25519
    try: return bool(k and m) and len(sig) == 64 and c.EVP_DigestVerifyInit(m, None, None, None, k) == 1 and c.EVP_DigestVerify(m, sig, 64, data, len(data)) == 1
    finally: c.EVP_MD_CTX_free(m); c.EVP_PKEY_free(k)
def signed(data, armor, keys):
    """True if one of the signatures is valid and comes from one of the keys."""
    for block in re.findall(r"-----BEGIN SSH SIGNATURE-----([A-Za-z0-9+/=\s]+)-----END SSH SIGNATURE-----", armor)[:4]:
        try:
            b = base64.b64decode("".join(block.split()), validate=True)
            if b[:10] != b"SSHSIG\0\0\0\1": continue
            pub, b = _take(b[10:]); space, b = _take(b); reserved, b = _take(b); algo, b = _take(b); sig, b = _take(b)
            kind, key = _take(pub); key, more = _take(key); sk, sv = _take(sig); sv, tail = _take(sv)
        except ValueError: continue
        if b or more or tail or kind != b"ssh-ed25519" or sk != b"ssh-ed25519" or key not in keys or space != NAMESPACE.encode() or algo not in (b"sha256", b"sha512"): continue
        if ed25519(key, sv, b"SSHSIG" + _s(space) + _s(reserved) + _s(algo) + _s(hashlib.new(algo.decode(), data).digest())): return True
    return False

# --- Head -----------------------------------------------------------------
def pack_head(manifest, armor): return MAGIC + _s(manifest) + _s(armor)
def head_size(b):
    """Length of the head as far as the first bytes tell, None if more bytes are needed."""
    if not MAGIC.startswith(b[:len(MAGIC)]): raise Refused("format")
    o = len(MAGIC)
    for _ in range(2):
        if len(b) < o + 4: return None
        o += 4 + struct.unpack(">I", b[o:o + 4])[0]
        if o > HEAD_MAX: raise Refused("format")
    return o
def read_head(b, keys):
    """Checks the signature first and only then looks at the content."""
    if head_size(b) != len(b): raise Refused("format")
    data, rest = _take(b[len(MAGIC):]); armor, _ = _take(rest)
    if not keys: raise Refused("no_key")
    if not signed(data, armor.decode("latin1"), keys): raise Refused("signature")
    return check_manifest(data)
def check_manifest(data):
    hexa = lambda v: isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
    size = lambda v, hi: isinstance(v, int) and not isinstance(v, bool) and 0 < v <= hi
    try:
        m = json.loads(data); ok = m["format"] == 1 and m["name"] == "pisurround" and m["channel"] == "stable" and hexa(m["fingerprint"]) and isinstance(m["notes"], str) and len(m["notes"]) <= 20000 and re.fullmatch(r"\d{4}-\d\d-\d\d", m["date"])
        ok = ok and isinstance(m["hardware"], list) and all(isinstance(h, str) for h in m["hardware"]) and version(m["version"])[3] == 1 and bool(version(m["min_version"]))
        for k in LIMITS:
            p = m[k]; ok = ok and size(p["size"], LIMITS[k]) and size(p["packed"], LIMITS[k]) and hexa(p["sha256"]) and len(p["chunks"]) == -(-p["packed"] // CHUNK) and all(map(hexa, p["chunks"]))
        ok = ok and size(m["slot_at"], m["boot"]["size"] - 1)
    except (ValueError, KeyError, TypeError, AttributeError): ok = False
    if not ok: raise Refused("format")
    return m
def total(m): return m["boot"]["packed"] + m["root"]["packed"]

def suitable(m, installed, models, downgrade=False):
    """Does it fit this device and this version?"""
    if not set(m["hardware"]) & set(models): raise Refused("hardware")
    if version(installed) < version(m["min_version"]): raise Refused("min_version")
    if version(m["version"]) < version(installed) and not downgrade: raise Refused("downgrade")

class Unpack:
    """Takes the compressed part in pieces of any size, checks each megabyte, then unpacks it to write()."""
    def __init__(self, part, write): self.p, self.write, self.buf, self.n, self.out, self.h, self.x = part, write, bytearray(), 0, 0, hashlib.sha256(), lzma.LZMADecompressor(lzma.FORMAT_XZ, memlimit=96 << 20)
    def left(self): return self.p["packed"] - self.n * CHUNK - len(self.buf) if self.n < len(self.p["chunks"]) else 0
    def feed(self, b):
        self.buf += b
        while self.buf and (len(self.buf) >= CHUNK or not self.left()):
            c = bytes(self.buf[:CHUNK]); del self.buf[:CHUNK]
            if self.n >= len(self.p["chunks"]) or hashlib.sha256(c).hexdigest() != self.p["chunks"][self.n]: raise Refused("damaged")
            self.n += 1
            try:
                while not self.x.eof:
                    d = self.x.decompress(c, CHUNK); c = b""; self.out += len(d)
                    if self.out > self.p["size"]: raise Refused("damaged")
                    if d: self.h.update(d); self.write(d)
                    if self.x.needs_input: break
            except lzma.LZMAError: raise Refused("damaged") from None
    def finish(self):
        if self.left() or self.out != self.p["size"] or not self.x.eof or self.h.hexdigest() != self.p["sha256"]: raise Refused("damaged")
