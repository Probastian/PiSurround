#!/usr/bin/env python3
"""Version numbers, changelog and "did anything change for the device?" from the Git history. See docs/releases.md.

  release.py plan            what the next release is, as key=value lines for GitHub Actions
  release.py notes [TAG]     changelog since the last release (or since TAG), Markdown
  release.py dev             version of a build from a checkout, e.g. 1.6.0-dev+c338123
  release.py fingerprint     changes exactly when the software on the device changes
  release.py check           is $TITLE a valid Conventional Commit? (commit messages of a pull request: one per line in $TITLES)
"""
import datetime, hashlib, os, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
FIRST = "1.5.0"                      # version before the first automatic release
TYPES = {"feat": "New", "fix": "Fixed", "perf": "Faster", "revert": "Undone", "refactor": "Under the hood", "docs": "Documentation", "build": "Under the hood", "ci": "Under the hood", "test": "Under the hood", "style": "Under the hood", "chore": "Under the hood"}
ORDER = ["Breaking changes", "New", "Fixed", "Faster", "Undone", "Other changes", "Documentation", "Under the hood"]
HEADER = re.compile(r"(?P<type>[a-z]+)(\((?P<scope>[^()\n]{1,40})\))?(?P<bang>!)?: (?P<text>\S.*)")
# What ends up on the device, or decides how it is built
DEVICE = ["Software/control", "Software/engine", "Software/image", "Software/keys", "Software/system", "Software/tools"]
NOT = re.compile(r"\.md$|/build-image\.sh$|/builder\.Dockerfile$")

def git(*a): return subprocess.run(["git", "-C", str(REPO), *a], check=True, capture_output=True, text=True).stdout
def key(v): return tuple(map(int, v.lstrip("v").split(".")))
def tags(*a): return sorted((t for t in git("tag", *a).split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)), key=key)

def parse(msg):
    """Commit message -> (level, section, text). Level: 2 breaking, 1 feature, 0 everything else, also messages in no format at all."""
    head, _, body = msg.strip().partition("\n"); m = HEADER.fullmatch(head.strip()); breaking = bool(re.search(r"(?m)^BREAKING[ -]CHANGE: ", body))
    if not m or m["type"] not in TYPES: return (2 if breaking else 0), ("Breaking changes" if breaking else "Other changes"), head.strip()
    breaking |= bool(m["bang"]); text = m["text"][0].upper() + m["text"][1:]
    if m["scope"]: text = f"**{m['scope']}:** {text}"
    return (2, "Breaking changes", text) if breaking else (int(m["type"] == "feat"), TYPES[m["type"]], text)
def bump(v, level):
    a, b, c = key(v); return [f"{a}.{b}.{c + 1}", f"{a}.{b + 1}.0", f"{a + 1}.0.0"][level]
def commits(since):
    raw = git("log", "--no-merges", "--format=%H%x1f%B%x1e", *([f"{since}..HEAD"] if since else ["HEAD"]))
    return [tuple(c.strip("\n").split("\x1f", 1)) for c in raw.split("\x1e") if c.strip()]
def level(cs): return max((parse(m)[0] for _, m in cs), default=0)

def next_version():
    """The tag is the only source of truth. Never lower than any existing tag, even after a rewritten history."""
    here, every = tags("--merged", "HEAD"), tags(); last = here[-1] if here else None
    return bump(every[-1] if every else FIRST, level(commits(last))), last
def notes(cs):
    out = {}
    for sha, m in cs: _, sec, text = parse(m); out.setdefault(sec, []).append(f"- {text} ({sha[:7]})")
    s = "\n\n".join(f"### {k}\n" + "\n".join(out[k]) for k in ORDER if k in out) or "No changes."
    return s.replace("@", "@\u200b") + "\n"                      # a release must not notify anybody by accident
def fingerprint(month=None):
    """Hash of all files that matter for the device, plus the month: so Ubuntu's security updates reach the devices too, with the first release of every month."""
    files = [l for l in git("ls-files", "-s", "--", *DEVICE).splitlines() if not NOT.search(l)]
    return hashlib.sha256("\n".join([month or f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m}", *files]).encode()).hexdigest()
def dev():
    try: v, _ = next_version(); return f"{v}-dev+{git('rev-parse', '--short=7', 'HEAD').strip()}{'.changed' if git('status', '--porcelain').strip() else ''}"
    except (OSError, subprocess.CalledProcessError): return bump(FIRST, 1) + "-dev"
def plan():
    done = tags("--contains", "HEAD")                            # this commit is already part of a release: nothing to do, e.g. when a run is repeated
    v, last = next_version(); return {"release": "no" if done else "yes", "version": v, "tag": f"v{v}", "previous": last or "", "fingerprint": fingerprint()}
def check(title, titles=()):
    """GitHub makes the squash commit from the title. Commits of the branch are only pointed out, a release never depends on them."""
    for t in titles:
        m = HEADER.fullmatch(t.strip())
        if t.strip() and not (m and m["type"] in TYPES): print("Not a Conventional Commit, will count as a patch:", t.strip()[:100])
    m = HEADER.fullmatch(title.strip())
    if not (m and m["type"] in TYPES): return f"The title must look like 'fix(oled): keep the display off'. Types: {', '.join(TYPES)}"

if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else ""
    if c == "plan": print("\n".join(f"{k}={v}" for k, v in plan().items()))
    elif c == "notes": here = tags("--merged", "HEAD"); print(notes(commits(sys.argv[2] if len(sys.argv) > 2 else here[-1] if here else None)), end="")
    elif c == "dev": print(dev())
    elif c == "fingerprint": print(fingerprint())
    elif c == "check": sys.exit(check(os.environ.get("TITLE", ""), os.environ.get("TITLES", "").splitlines()))
    else: sys.exit(__doc__)
