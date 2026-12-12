# -*- coding: utf-8 -*-
"""F-99c BDD 步骤：落位写死 origin（真源 URL，gitee 双源仓取 gitee）+ mirror-sync 直用。

离线沙箱自证：--from-restore 零下载落位后 bare 仓带 origin；存量无 origin 仓
再跑落位（PoolState reused）补写 origin；mirror-sync 对带 origin 仓 fetch OK。
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
_MIRROR = _TOOLS / "consume" / "pool_mirror.py"
_SYNC = _TOOLS / "consume" / "mirror-sync.sh"


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _bare_upstream(root, rel, commit_msg="v1"):
    """建真 bare 上游 + 推一个提交，返回 bare 路径与 HEAD。"""
    up = root / "up" / rel
    up.mkdir(parents=True, exist_ok=True)
    _git("init", "-b", "main", cwd=str(up))
    (up / "f.txt").write_text(commit_msg, encoding="utf-8")
    _git("add", ".", cwd=str(up))
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", commit_msg, cwd=str(up))
    bare = root / ("bare-" + rel.replace("/", "_") + ".git")
    _git("clone", "--mirror", str(up), str(bare))
    return bare, _git("rev-parse", "HEAD", cwd=str(up))


def _origin_url(bare):
    r = subprocess.run(["git", "-C", str(bare), "config", "--get", "remote.origin.url"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


@step("given", r"沙箱还原产物含 gitee 仓与 github 仓 bare 与 pools-manifest 清单")
def given_f99c_restore(ctx):
    tmp = tempfile.mkdtemp(prefix="f99c-")
    root = Path(tmp)
    pool = root / "pool"; pool.mkdir(parents=True)
    # 两个真上游（后面 mirror-sync fetch 用 insteadOf 指过来）
    gb, gitee_head = _bare_upstream(root, "gitee-src")
    hb, gh_head = _bare_upstream(root, "gh-src")
    entries = [
        {"name": "weidongshan/pico-micropython.git", "path": "esp/pico",
         "origin": "weidongshan/pico-micropython.git", "head": gitee_head,
         "platform": "gitee", "encrypted": False, "sha256": "-" * 8},
        {"name": "acme/x.git", "path": "app/x",
         "origin": "acme/x.git", "head": gh_head,
         "platform": "github", "encrypted": False, "sha256": "-" * 8},
    ]
    restore = root / "restore"
    for e in entries:
        d = restore / e["origin"]
        d.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--mirror", str(gb if e["platform"] == "gitee" else hb), str(d))
        _git("remote", "remove", "origin", cwd=str(d))  # 池产物形态：无 origin（F-99c 由落位注入）
    man = {"group": "esp", "image": "embedded", "format": "git-mirror",
           "has_encrypted": False, "repos": entries}
    (restore / "pools-manifest.json").write_text(
        json.dumps(man, ensure_ascii=False), encoding="utf-8")
    url_map = {
        "weidongshan/pico-micropython.git": "https://gitee.com/weidongshan/pico-micropython.git",
        "acme/x.git": "https://github.com/acme/x.git",
    }
    (pool / ".origin-urls.json").write_text(
        json.dumps(url_map, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    ctx["f99c"] = root; ctx["f99c_pool"] = pool; ctx["f99c_restore"] = restore


@step("when", r"运行 pool_mirror\.py --from-restore 落位（--origin-urls 注入真源）")
def when_f99c_mirror(ctx):
    root = ctx["f99c"]
    r = subprocess.run(
        ["python3", str(_MIRROR), "--from-restore", str(ctx["f99c_restore"]),
         "--mirror-root", str(ctx["f99c_pool"]),
         "--origin-urls", str(ctx["f99c_pool"] / ".origin-urls.json")],
        capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    ctx["f99c_out"] = r.stdout + r.stderr


@step("then", r"落位裸仓 origin 为真源 URL（gitee 仓取 gitee、github 仓取 github）")
def then_f99c_origin(ctx):
    pool = ctx["f99c_pool"]
    g = _origin_url(pool / "weidongshan" / "pico-micropython.git")
    h = _origin_url(pool / "acme" / "x.git")
    assert g == "https://gitee.com/weidongshan/pico-micropython.git", g
    assert h == "https://github.com/acme/x.git", h


@step("when", r"删除落位仓 origin 模拟存量后重跑 pool_mirror（PoolState 复用补写）")
def when_f99c_legacy(ctx):
    pool = ctx["f99c_pool"]
    for rel in (("weidongshan", "pico-micropython.git"), ("acme", "x.git")):
        subprocess.run(["git", "-C", str(pool.joinpath(*rel)), "remote", "remove", "origin"],
                       check=True, capture_output=True, text=True)
    assert _origin_url(pool / "weidongshan" / "pico-micropython.git") == ""
    when_f99c_mirror(ctx)


@step("then", r"存量仓 origin 被补写（幂等不重复）")
def and_f99c_repair(ctx):
    pool = ctx["f99c_pool"]
    assert _origin_url(pool / "weidongshan" / "pico-micropython.git") == \
        "https://gitee.com/weidongshan/pico-micropython.git"
    assert _origin_url(pool / "acme" / "x.git") == "https://github.com/acme/x.git"
    # 幂等：origin 仅一条，不产生 origin2 之类的重复 remote
    r = subprocess.run(["git", "-C", str(pool / "acme" / "x.git"), "remote"],
                       capture_output=True, text=True)
    assert r.stdout.split() == ["origin"], r.stdout


@step("given", r"insteadOf 把 gitee 与 github 真源重写到本地上游")
def given_f99c_insteadof(ctx):
    root = ctx["f99c"]
    home = root / "home"; home.mkdir(exist_ok=True)
    gh = root / "gh"; (gh / "acme").mkdir(parents=True, exist_ok=True)
    gt = root / "gt"; (gt / "weidongshan").mkdir(parents=True, exist_ok=True)
    if not (gh / "acme" / "x.git").exists():
        os.symlink(root / "bare-gh-src.git", gh / "acme" / "x.git")
        os.symlink(root / "bare-gitee-src.git", gt / "weidongshan" / "pico-micropython.git")
    (home / ".gitconfig").write_text(
        '[url "%s/"]\n\tinsteadOf = https://github.com/\n'
        '[url "%s/"]\n\tinsteadOf = https://gitee.com/\n' % (gh, gt), encoding="utf-8")
    ctx["f99c_home"] = home


@step("when", r"运行 mirror-sync\.sh --repos-only（带 origin 裸仓）")
def when_f99c_sync(ctx):
    env = dict(os.environ); env["HOME"] = str(ctx["f99c_home"])
    r = subprocess.run(["bash", str(_SYNC), str(ctx["f99c_pool"]), "--repos-only"],
                       capture_output=True, text=True, env=env, timeout=120)
    ctx["f99c_rc"] = r.returncode
    ctx["f99c_report"] = (ctx["f99c_pool"] / "pool-sync-report.txt").read_text(encoding="utf-8")


@step("then", r"mirror-sync 对带 origin 仓 fetch OK 且无 SKIP")
def then_f99c_sync_ok(ctx):
    rep = ctx["f99c_report"]
    assert "OK weidongshan/pico-micropython.git" in rep, rep
    assert "OK acme/x.git" in rep, rep
    assert "SKIP" not in rep, rep
    assert ctx["f99c_rc"] == 0, ctx["f99c_rc"]
