# -*- coding: utf-8 -*-
"""F-99d BDD 步骤：WARN 静音（gitee 不参与 github 前缀核对）、FAIL 真实 stderr +
GH_PAT 认证注入（不落盘）、pool-stats.json 候选路径/--stats、checkout-branch.sh。

离线沙箱自证：insteadOf 重写可达；认证注入验证 token 不写裸仓 config；
checkout-branch 用真 git 沙箱仓验证 detached → 默认分支。
"""
import os
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
_SYNC = _TOOLS / "consume" / "mirror-sync.sh"
_CKB = _TOOLS / "consume" / "checkout-branch.sh"


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _sandbox_repo(root, rel, url, home):
    """建 bare 落位仓，origin 写字面 URL；fetch 经 HOME/.gitconfig insteadOf 重写可达。"""
    up = root / "up" / rel.replace("/", "-")
    up.mkdir(parents=True)
    _git("init", "-b", "main", cwd=str(up))
    (up / "f.txt").write_text("v1", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "v1", cwd=str(up))
    origin = root / ("origin-%s.git" % rel.replace("/", "-"))
    _git("clone", "--mirror", str(up), str(origin))
    repo = root / "pool" / rel
    repo.mkdir(parents=True)
    _git("clone", "--mirror", str(origin), str(repo))
    _git("remote", "set-url", "origin", url, cwd=str(repo))
    return repo


def _make_home(root, mapping):
    """HOME/.gitconfig：按 mapping {字面前缀: 本地目录} 写 insteadOf。"""
    home = root / "home"; home.mkdir(parents=True, exist_ok=True)
    lines = []
    for dst, src in mapping.items():
        lines.append('[url "%s/"]\n\tinsteadOf = %s\n\tinsteadOf = %s\n' % (dst, src, src + "/"))
    (home / ".gitconfig").write_text("".join(lines), encoding="utf-8")
    return home


def _run_sync(root, home, extra_env=None, args=("--repos-only",)):
    env = dict(os.environ); env["HOME"] = str(home)
    env.update(extra_env or {})
    return subprocess.run(["bash", str(_SYNC), str(root / "pool"), *args],
                          capture_output=True, text=True, env=env, timeout=120)


# ---- SC-F99D-01：WARN 静音——gitee 源不参与 github 前缀核对 ----

@step("given", r"沙箱落位根含 gitee 源仓与 github 源仓（真 origin 字面 URL）")
def given_f99d_warn(ctx):
    tmp = tempfile.mkdtemp(prefix="f99d1-")
    root = Path(tmp)
    g_repo = _sandbox_repo(root, "acme/g.git", "https://gitee.com/acme/g.git", None)
    h_repo = _sandbox_repo(root, "acme/h.git", "https://github.com/acme/h.git", None)
    # insteadOf 分主机重写：gitee→gitee-mirror/，github→gh/（fetch 可达）
    gm = root / "gitee-mirror"; hm = root / "gh"
    for rel in ("acme/g.git", "acme/h.git"):
        d = (gm if rel.endswith("g.git") else hm) / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(root / ("origin-%s.git" % rel.replace("/", "-")), d)
    home = _make_home(root, {str(gm): "https://gitee.com", str(hm): "https://github.com"})
    ctx["f99d1"] = root; ctx["f99d1_home"] = home
    ctx["f99d1_g"], ctx["f99d1_h"] = g_repo, h_repo


@step("when", r"运行 mirror-sync 且 GIT_URL_PREFIX 留空（直连模式）")
def when_f99d_empty(ctx):
    r = _run_sync(ctx["f99d1"], ctx["f99d1_home"], {"GIT_URL_PREFIX": ""})  # F-99e：变量已下线，传不传都应无影响
    ctx["f99d1_rep"] = (ctx["f99d1"] / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")
    ctx["f99d1_rc"] = r.returncode


@step("then", r"两仓均无 WARN 且 fetch OK（gitee 不参与前缀核对）")
def then_f99d_no_warn(ctx):
    rep = ctx["f99d1_rep"]
    assert "WARN" not in rep, rep
    assert "OK acme/g.git" in rep and "OK acme/h.git" in rep, rep
    assert ctx["f99d1_rc"] == 0, ctx["f99d1_rc"]


@step("when", r"再设 GIT_URL_PREFIX 为 CF 前缀重跑（F-99e：该机制已下线应被忽略）")
def when_f99d_pfx(ctx):
    r = _run_sync(ctx["f99d1"], ctx["f99d1_home"],
                  {"GIT_URL_PREFIX": "https://cf.example/https://github.com"})
    ctx["f99d1_rep"] = (ctx["f99d1"] / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")


@step("then", r"两仓 origin 保持真仓字面 URL 且无 WARN（前缀机制已下线）")
def then_f99d_warn_split(ctx):
    rep = ctx["f99d1_rep"]
    assert "WARN" not in rep, rep  # 前缀核对已删：设了也不看、不 WARN
    assert "OK acme/g.git" in rep and "OK acme/h.git" in rep, rep
    assert _git("config", "--get", "remote.origin.url", cwd=str(ctx["f99d1_g"])) == "https://gitee.com/acme/g.git"
    assert _git("config", "--get", "remote.origin.url", cwd=str(ctx["f99d1_h"])) == "https://github.com/acme/h.git"


# ---- SC-F99D-02：FAIL 真实 stderr + GH_PAT 注入（不落盘） ----

@step("given", r"沙箱落位根含坏 origin 仓、github 私有仓与 pool-restore\.env（GH_PAT）")
def given_f99d_auth(ctx):
    tmp = tempfile.mkdtemp(prefix="f99d2-")
    root = Path(tmp)
    pool = root / "pool"
    bad = pool / "bad.git"; bad.mkdir(parents=True)
    _git("init", "--bare", "-b", "main", str(bad))
    _git("remote", "add", "origin", "https://f99-unreachable.invalid/acme/x.git", cwd=str(bad))
    # github 形态 URL 仓：走 GH_PAT 注入路径；fetch 经 insteadOf 重写可达
    h_repo = _sandbox_repo(root, "acme/p.git", "https://github.com/acme/p.git", None)
    hm = root / "gh"; d = hm / "acme" / "p.git"; d.parent.mkdir(parents=True)
    os.symlink(root / ("origin-%s.git" % "acme/p.git".replace("/", "-")), d)
    home = _make_home(root, {str(hm): "https://github.com"})
    (pool / "pool-restore.env").write_text("GH_PAT=f99d-test-token\n", encoding="utf-8")
    ctx["f99d2"] = root; ctx["f99d2_home"] = home; ctx["f99d2_bad"] = bad; ctx["f99d2_h"] = h_repo


@step("when", r"运行 mirror-sync（GH_PAT 注入 \+ stderr 捕获）")
def when_f99d_auth(ctx):
    r = _run_sync(ctx["f99d2"], ctx["f99d2_home"])
    ctx["f99d2_rep"] = (ctx["f99d2"] / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")
    ctx["f99d2_rc"] = r.returncode


@step("then", r"FAIL 行带真实 fetch stderr 摘要且报告含 stderr 段")
def then_f99d_stderr(ctx):
    rep = ctx["f99d2_rep"]
    assert "FAIL bad.git（fetch 失败：" in rep, rep
    assert "--- fetch stderr (bad.git) ---" in rep, rep
    assert ctx["f99d2_rc"] == 1, ctx["f99d2_rc"]


@step("then", r"认证类错误才附 GH_PAT/github-proxy hint（本地可达仓不受影响）")
def and_f99d_hint_class(ctx):
    rep = ctx["f99d2_rep"]
    # bad.git 的 stderr 为域名解析失败（Could not resolve host → 认证/网络类）→ hint 出现一次
    assert rep.count("hint: 认证/网络类错误") == 1, rep
    assert "OK acme/p.git" in rep, rep  # github 仓带 PAT 头 fetch OK


@step("then", r"GH_PAT 未写裸仓 config 也未落盘（extraHeader 仅临时）")
def and_f99d_no_leak(ctx):
    out = subprocess.run(["git", "-C", str(ctx["f99d2_h"]), "config", "--list", "--local"],
                         capture_output=True, text=True).stdout
    assert "f99d-test-token" not in out, out  # token 不进裸仓 config
    assert "extraHeader" not in out, out
    envf = ctx["f99d2"] / "pool" / "pool-restore.env"
    assert "GH_PAT=f99d-test-token" in envf.read_text(encoding="utf-8")  # 仅 env 文件原样保留


@step("then", r"auth-check 自检组装 Authorization 头且往返一致（不打印 token）")
def and_f99d_authcheck(ctx):
    r = subprocess.run(["bash", str(_SYNC), "--auth-check", "f99d-test-token"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip().startswith("auth-header-ok"), r.stdout + r.stderr
    assert "f99d-test-token" not in r.stdout, r.stdout  # 不回显 token


# ---- SC-F99D-03：pool-stats.json 候选路径与 --stats 显式指定 ----

@step("given", r"沙箱落位根无 pool-stats\.json")
def given_f99d_stats(ctx):
    tmp = tempfile.mkdtemp(prefix="f99d3-")
    root = Path(tmp); (root / "pool").mkdir(parents=True)
    ctx["f99d3"] = root


@step("when", r"运行 mirror-sync --images-only（无登记表）")
def when_f99d_nostats(ctx):
    r = _run_sync(ctx["f99d3"], Path(tempfile.mkdtemp()), args=("--images-only",))
    ctx["f99d3_rep"] = (ctx["f99d3"] / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")


@step("then", r"IMAGE-SKIP 行列出候选路径与 --stats 提示")
def then_f99d_skipmsg(ctx):
    rep = ctx["f99d3_rep"]
    assert "IMAGE-SKIP 未找到 pool-stats.json" in rep, rep
    assert str(ctx["f99d3"] / "pool" / "pool-tools" / "pool-stats.json") in rep, rep  # 候选1
    assert str(ctx["f99d3"] / "pool" / "pool-stats.json") in rep, rep  # 候选2（mirror 根）
    assert "可用 --stats <路径> 显式指定" in rep, rep


@step("when", r"以 --stats 显式指定登记表重跑（无 image 条目）")
def when_f99d_stats_ok(ctx):
    stats = ctx["f99d3"] / "elsewhere" / "pool-stats.json"
    stats.parent.mkdir(parents=True, exist_ok=True)
    stats.write_text('{"web": {"no_image": true}}', encoding="utf-8")
    r = _run_sync(ctx["f99d3"], Path(tempfile.mkdtemp()),
                  args=("--images-only", "--stats", str(stats)))
    ctx["f99d3_rep"] = (ctx["f99d3"] / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")
    ctx["f99d3_out"] = r.stdout + r.stderr  # 完成/汇总行只打 stdout（与 repos 段一致）
    ctx["f99d3_rc"] = r.returncode


@step("then", r"不再 IMAGE-SKIP 且 images 段完成（OK=0 FAIL=0）")
def then_f99d_stats_run(ctx):
    rep = ctx["f99d3_rep"]
    assert "IMAGE-SKIP" not in rep, rep
    assert "== images 完成: OK=0 FAIL=0 ==" in ctx["f99d3_out"], ctx["f99d3_out"]
    assert ctx["f99d3_rc"] == 0, ctx["f99d3_rc"]


# ---- SC-F99D-04：checkout-branch.sh 一键转默认分支 ----

@step("given", r"沙箱检出根含 detached 仓、已在分支仓、含 origin/HEAD 的仓、dest\-branch 仓与无 origin 仓")
def given_f99d_ckb(ctx):
    tmp = tempfile.mkdtemp(prefix="f99d4-")
    root = Path(tmp)
    # upstream 两个分支，默认分支=main（clone 后 origin/HEAD → main）
    up = root / "up"; up.mkdir(parents=True)
    _git("init", "-b", "main", cwd=str(up))
    (up / "a.txt").write_text("1", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "1", cwd=str(up))
    _git("checkout", "-b", "dev", cwd=str(up))
    (up / "b.txt").write_text("2", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "2", cwd=str(up))
    _git("checkout", "-b", "master", "main", cwd=str(up))
    (up / "m.txt").write_text("m1", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "m1", cwd=str(up))
    _git("checkout", "main", cwd=str(up))
    origin = root / "origin.git"; _git("clone", "--mirror", str(up), str(origin))
    # d1：repo sync 形态 detached HEAD
    d1 = root / "projects" / "d1"; d1.mkdir(parents=True)
    _git("clone", "--no-checkout", str(origin), str(d1))
    _git("-C", str(d1), "checkout", "--detach", "HEAD")
    # d2：已在分支 keep-branch（不应被动）
    d2 = root / "projects" / "d2"; d2.mkdir(parents=True)
    _git("clone", str(origin), str(d2))
    _git("-C", str(d2), "checkout", "-b", "keep-branch")
    # d3：无 origin/HEAD（符号引用被删）→ 回退候选序 master/main 里的 main
    d3 = root / "projects" / "d3"; d3.mkdir(parents=True)
    _git("clone", "--no-checkout", str(origin), str(d3))
    _git("-C", str(d3), "checkout", "--detach", "HEAD")
    _git("-C", str(d3), "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    # d4：detached 且移除 origin（默认分支解析全失败）→ FAIL 但不影响其余
    d4 = root / "projects" / "d4"; d4.mkdir(parents=True)
    _git("clone", "--no-checkout", str(origin), str(d4))
    _git("-C", str(d4), "checkout", "--detach", "HEAD")
    _git("-C", str(d4), "remote", "remove", "origin")
    # d5：manifest dest-branch=master（经 include 递归）优先于 origin/HEAD(→main)
    d5 = root / "projects" / "d5"; d5.mkdir(parents=True)
    _git("clone", "--no-checkout", str(origin), str(d5))
    _git("-C", str(d5), "checkout", "--detach", "HEAD")
    mr = root / "projects" / ".repo" / "manifests"; mr.mkdir(parents=True)
    (mr / "default.xml").write_text(
        '<manifest><include name="inc.xml"/>\n'
        '  <project name="d1" path="d1" dest-branch="dev"/>\n</manifest>\n', encoding="utf-8")
    (mr / "inc.xml").write_text(
        '<manifest><project name="d5" path="d5" dest-branch="master"/></manifest>\n', encoding="utf-8")
    ctx["f99d4"] = root
    ctx["f99d4_dirs"] = {"d1": d1, "d2": d2, "d3": d3, "d4": d4, "d5": d5}


@step("when", r"运行 checkout-branch\.sh")
def when_f99d_ckb(ctx):
    r = subprocess.run(["bash", str(_CKB), str(ctx["f99d4"] / "projects")],
                       capture_output=True, text=True, timeout=120)
    ctx["f99d4_out"] = r.stdout + r.stderr
    ctx["f99d4_rc"] = r.returncode


@step("then", r"detached 仓转到默认分支并 track origin（git pull 可用）")
def then_f99d_ckb_ok(ctx):
    d = ctx["f99d4_dirs"]
    assert _git("symbolic-ref", "--short", "HEAD", cwd=str(d["d1"])) == "dev"  # default.xml dest-branch 优先
    assert _git("rev-parse", "--abbrev-ref", "@{upstream}", cwd=str(d["d1"])).startswith("origin/")
    assert _git("symbolic-ref", "--short", "HEAD", cwd=str(d["d3"])) == "main"  # 无 dest-branch → origin/HEAD 回退候选序
    assert "OK d1" in ctx["f99d4_out"], ctx["f99d4_out"]
    assert "OK d2（已在分支 keep-branch" in ctx["f99d4_out"], ctx["f99d4_out"]  # 已在分支不动
    assert "ahead=" in ctx["f99d4_out"] and "behind=" in ctx["f99d4_out"], ctx["f99d4_out"]  # 逐仓 ahead/behind，不出空值


@step("then", r"dest\-branch 清单优先于 origin/HEAD（include 递归生效）")
def then_f99d_dest_branch(ctx):
    d = ctx["f99d4_dirs"]
    assert _git("symbolic-ref", "--short", "HEAD", cwd=str(d["d5"])) == "master", ctx["f99d4_out"]
    # origin/HEAD 指向 main，而 dest-branch=master 胜出 → 优先级正确
    assert "detached → master" in ctx["f99d4_out"], ctx["f99d4_out"]


@step("then", r"无远端引用仓 FAIL 不影响其余（整体 exit 1）")
def and_f99d_ckb_fail(ctx):
    assert "FAIL d4" in ctx["f99d4_out"], ctx["f99d4_out"]
    assert ctx["f99d4_rc"] == 1, ctx["f99d4_rc"]
