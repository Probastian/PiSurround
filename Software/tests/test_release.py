"""Version numbers, changelog and fingerprint, in small throwaway Git repositories."""
import importlib.util, os, subprocess, sys
from pathlib import Path
import pytest
P = Path(__file__).resolve().parent.parent/"release/release.py"

class Repo:
    def __init__(self, d, monkeypatch):
        sp = importlib.util.spec_from_file_location("rel", P); self.r = importlib.util.module_from_spec(sp); sp.loader.exec_module(self.r); self.r.REPO = self.d = d
        for k, v in {"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@b", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@b", "GIT_CONFIG_GLOBAL": "/dev/null"}.items(): monkeypatch.setenv(k, v)
        self.git("init", "-q", "-b", "main")
    def git(self, *a): return subprocess.run(["git", "-C", str(self.d), *a], check=True, capture_output=True, text=True).stdout
    def commit(self, msg, file="README.md", text=None):
        f = self.d/file; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text or msg); self.git("add", "-A"); self.git("commit", "-q", "--allow-empty", "-m", msg)
    def next(self): return self.r.plan()["version"]
@pytest.fixture
def repo(tmp_path, monkeypatch): return Repo(tmp_path, monkeypatch)

@pytest.mark.parametrize("msg,level", [("feat: x", 1), ("feat(ui): x", 1), ("fix: x", 0), ("docs: x", 0), ("feat!: x", 2), ("refactor(api)!: x", 2), ("fix: x\n\nBREAKING CHANGE: y", 2), ("fix: x\n\nBREAKING-CHANGE: y", 2),
    ("Whatever I did today", 0), ("", 0), ("Feat: x", 0), ("feat:x", 0), ("wip: x", 0), ("fix: mentions BREAKING CHANGE: inline", 0), ("anything\n\nBREAKING CHANGE: y", 2), ("feat($(id)): `rm -rf` ${{ x }}", 0)])
def test_level(repo, msg, level): assert repo.r.parse(msg)[0] == level

def test_highest_bump_of_a_push_wins_and_the_tag_is_the_truth(repo):
    repo.commit("Start"); assert repo.next() == "1.5.1"; repo.commit("feat: a"); assert repo.next() == "1.6.0"
    repo.git("tag", "v1.6.0"); assert repo.r.plan()["release"] == "no"                        # running the same commit again does nothing
    repo.commit("docs: b"); repo.commit("nonsense"); assert repo.next() == "1.6.1"; repo.commit("feat: c"); repo.commit("fix: d"); assert repo.next() == "1.7.0"
    repo.commit("fix!: e"); p = repo.r.plan(); assert (p["version"], p["tag"], p["previous"], p["release"]) == ("2.0.0", "v2.0.0", "v1.6.0", "yes")
    repo.git("tag", "v2.0.0"); repo.git("tag", "junk"); repo.git("tag", "v9.9"); repo.commit("fix: f"); assert repo.next() == "2.0.1"
def test_numbers_are_compared_as_numbers_and_never_reused(repo):
    repo.commit("a"); repo.git("tag", "v1.9.0"); repo.commit("b"); repo.git("tag", "v1.10.0"); repo.commit("fix: c"); assert repo.next() == "1.10.1"
    repo.git("checkout", "-q", "-b", "x", "v1.9.0"); repo.commit("fix: d"); assert repo.next() == "1.10.1"          # an older line: still above everything that exists
def test_an_overtaken_commit_is_not_released_again(repo):
    repo.commit("a"); repo.commit("b"); repo.git("tag", "v1.5.1"); repo.git("checkout", "-q", "HEAD~1"); assert repo.r.plan()["release"] == "no"
def test_changelog(repo):
    repo.commit("a"); repo.git("tag", "v1.6.0"); repo.commit("feat(oled): show the version"); repo.commit("fix: thanks @someone"); repo.commit("typo"); repo.commit("ci: faster"); n = repo.r.notes(repo.r.commits("v1.6.0"))
    assert n.index("### New") < n.index("### Fixed") < n.index("### Other changes") < n.index("### Under the hood") and "- **oled:** Show the version (" in n and "@someone" not in n
    repo.git("tag", "v1.7.0"); assert repo.r.notes(repo.r.commits("v1.7.0")) == "No changes.\n"
def test_merge_commits_do_not_show_up(repo):
    repo.commit("a"); repo.git("tag", "v1.6.0"); repo.git("checkout", "-q", "-b", "f"); repo.commit("feat: x", "x"); repo.git("checkout", "-q", "main"); repo.git("merge", "-q", "--no-ff", "f"); assert repo.next() == "1.7.0" and "Merge" not in repo.r.notes(repo.r.commits("v1.6.0"))
def test_fingerprint_only_follows_what_runs_on_the_device(repo):
    repo.commit("a", "Software/control/x.py"); f = repo.r.fingerprint("2026-01"); assert len(f) == 64
    for n in ("CAD/case.py", "README.md", "Software/README.md", "Software/docs/updates.md", "Software/keys/README.md", "Software/tests/t.py", "Software/homeassistant/x.py", "Software/image/build-image.sh", "Software/install.sh"):
        repo.commit("docs: b", n); assert repo.r.fingerprint("2026-01") == f, n
    for n in ("Software/control/lang/en.json", "Software/engine/main.c", "Software/image/build.sh", "Software/keys/update.pub", "Software/system/a.service", "Software/tools/t"):
        repo.commit("fix: c", n); g = repo.r.fingerprint("2026-01"); assert g != f, n; f = g
    assert repo.r.fingerprint("2026-02") != f                                                 # Ubuntu's security updates, once a month
def test_dev_version_sorts_before_the_release(repo):
    sys.path.insert(0, str(P.parent.parent/"image")); import updatefile as u
    repo.commit("feat: a"); v = repo.r.dev(); assert v.startswith("1.6.0-dev+") and u.version("1.5.9") < u.version(v) < u.version("1.6.0"); (repo.d/"new").write_text("x"); assert repo.r.dev().endswith(".changed") and u.version(repo.r.dev())
def test_title_check(repo, monkeypatch):
    assert repo.r.check("feat(oled): x", ["fix: a", "junk"]) is None
    for bad in ("Add x", "feat x", "Feat: x", "feat(): x", "unknown: x", ""): assert "must look like" in repo.r.check(bad)
    r = subprocess.run([sys.executable, P, "check"], env={**os.environ, "TITLE": "$(touch /tmp/pwned)`id`"}, capture_output=True, text=True); assert r.returncode == 1 and "must look like" in r.stderr
