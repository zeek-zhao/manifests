# -*- coding: utf-8 -*-
"""F-99 BDD 步骤：mirror-sync.sh 增量同步 + GIT_URL_PREFIX/GHCR_BASE 前缀开关。

离线沙箱自证：真 git 裸仓 fetch 只增不减；--join 自检模式逐字校验拼接；
installer 模板/checkout.sh 断言改指向不删校验。
"""
import os
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
_SYNC = _TOOLS / "consume" / "mirror-sync.sh"
_INSTALLER = _TOOLS / "consume" / "pool-installer.sh"


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@step("given", r"沙箱落位根含两仓（可达 origin 与坏 origin）与 upstream 新分支")
def given_f99_sandbox(ctx):
    tmp = tempfile.mkdtemp(prefix="f99-")
    ctx["f99"] = root = Path(tmp)
    # upstream 真仓（非 bare 工作仓 + 推到 bare 中转，模拟 origin）
    up = root / "upstream" / "acme-a"
    up.mkdir(parents=True)
    _git("init", "-b", "main", cwd=str(up))
    (up / "f.txt").write_text("v1", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "v1", cwd=str(up))
    origin = root / "origin-acme.git"
    _git("remote", "add", "origin", str(origin), cwd=str(up))
    _git("clone", "--mirror", str(up), str(origin))
    # 本地落位裸仓：clone --mirror origin（等价 installer 产物形态）
    pool = root / "pool"
    repo = pool / "acme" / "a.git"
    repo.mkdir(parents=True)
    _git("clone", "--mirror", str(origin), str(repo))
    # origin 落成 GIT_URL_PREFIX 化字面 URL（真实还原 installer 注入形态；fetch 由 insteadOf 重写可达）
    _git("remote", "set-url", "origin", "https://f99-cf.local/https://github.com/acme/a.git", cwd=str(repo))
    # 坏 origin 仓（fetch 必败）
    bad = pool / "acme" / "bad.git"
    bad.mkdir(parents=True)
    _git("init", "--bare", "-b", "main", str(bad))
    _git("remote", "add", "origin", str(root / "no-such-origin.git"), cwd=str(bad))
    # upstream 追加新分支 new-feat（同步前本地不存在 → 只增不减证据）
    _git("checkout", "-b", "new-feat", cwd=str(up))
    (up / "g.txt").write_text("v2", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "v2", cwd=str(up))
    _git("push", "-q", "origin", "new-feat", cwd=str(up))
    ctx["f99_repo"] = repo
    ctx["f99_root"] = root
    # 伪 CF 反代前缀（合法 https URL，origin 以它为字面值；fetch 时由 insteadOf 重写到本机 bare 仓）
    ctx["f99_prefix"] = PFX = "https://f99-cf.local/https://github.com"


@step("when", r"运行 mirror-sync\.sh --repos-only（GIT_URL_PREFIX 注入 \+ insteadOf 重写）")
def when_f99_sync(ctx):
    root = ctx["f99"]
    pfx = ctx["f99_prefix"]
    env = dict(os.environ)
    env["GIT_URL_PREFIX"] = pfx
    # insteadOf：把 prefix 化 URL 重写到本机 bare origin（模拟 CF 反代在网络层角色）。
    # 写进沙箱 HOME/.gitconfig（GIT_CONFIG_KEY_n 环境变量需 git>=2.31，沙箱 git 版本不定）
    link_root = root / "gh"
    link_root.mkdir(parents=True, exist_ok=True)
    dst = link_root / "acme" / "a.git"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        os.symlink(root / "origin-acme.git", dst)
    home = root / "home"; home.mkdir(parents=True, exist_ok=True)
    gc = '[url "%s/"]\n\tinsteadOf = %s\n\tinsteadOf = %s\n' % (link_root, pfx, pfx + "/")
    (home / ".gitconfig").write_text(gc, encoding="utf-8")
    env["HOME"] = str(home)
    r = subprocess.run(["bash", str(_SYNC), str(root / "pool"), "--repos-only"],
                       capture_output=True, text=True, env=env, timeout=120)
    ctx["f99_rc"] = r.returncode
    ctx["f99_report"] = (root / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")
    ctx["f99_stdout"] = r.stdout + r.stderr


@step("then", r"可达仓 fetch OK 且 upstream 新分支出现在本地（只增不减）")
def then_f99_grow(ctx):
    assert "OK acme/a.git" in ctx["f99_report"], ctx["f99_report"]
    all_refs = _git("for-each-ref", "--format=%(refname:short)", cwd=str(ctx["f99_repo"]))
    assert "new-feat" in all_refs.split(), all_refs  # 只增：远端新分支已 fetch 进本地引用
    assert "main" in all_refs.split(), all_refs  # 不减：本地分支仍在


@step("then", r"origin URL 已带 GIT_URL_PREFIX 前缀且 owner/repo 不变")
def and_f99_prefix_url(ctx):
    url = _git("config", "--get", "remote.origin.url", cwd=str(ctx["f99_repo"]))
    pfx = ctx["f99_prefix"]
    assert url.startswith(pfx + "/") and url.endswith("acme/a.git"), url
    assert url.endswith("acme/a.git"), url  # owner/repo 不变


@step("then", r"坏 origin 仓进入 FAIL 报告且整体 exit 1")
def and_f99_fail_report(ctx):
    assert "FAIL acme/bad.git" in ctx["f99_report"], ctx["f99_report"]
    assert ctx["f99_rc"] == 1, ctx["f99_rc"]


@step("then", r"本地既有分支与引用未被删除")
def and_f99_no_delete(ctx):
    refs = _git("for-each-ref", "--format=%(refname)", cwd=str(ctx["f99_repo"]))
    assert "refs/heads/main" in refs, refs


# ---- SC-F99-02：拼接防呆（--join 自检模式逐字校验） ----

def _join(*args):
    r = subprocess.run(["bash", str(_SYNC), "--join", *args],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@step("then", r"prefix_join 空前缀时 URL 原样返回（与旧版逐字节一致）")
def then_f99_empty(ctx):
    assert _join("git", "", "https://github.com/acme/a.git") == "https://github.com/acme/a.git"


@step("then", r"prefix_join CF 反代全 URL（含尾斜杠）正确拼接 owner/repo")
def and_f99_cf(ctx):
    cf = "https://cloudflare-github-proxy.example.workers.dev/https://github.com"
    want = cf + "/acme/a.git"
    assert _join("git", cf, "https://github.com/acme/a.git") == want
    assert _join("git", cf + "/", "https://github.com/acme/a.git") == want  # 尾斜杠防呆


@step("then", r"prefix_join 纯主机头自动补 https:// 且拼完整原 URL")
def and_f99_host(ctx):
    assert _join("git", "mirror.example.cn", "https://github.com/acme/a.git") == \
        "https://mirror.example.cn/https://github.com/acme/a.git"


@step("then", r"ghcr_ref 主机头替换正确（ghcr\.nju\.edu\.cn）且默认 ghcr\.io")
def and_f99_ghcr(ctx):
    assert _join("ghcr", "ghcr.nju.edu.cn", "ghcr.io/acme/manifests:t") == "ghcr.nju.edu.cn/acme/manifests:t"
    assert _join("ghcr", "ghcr.io", "ghcr.io/acme/manifests:t") == "ghcr.io/acme/manifests:t"


@step("then", r"installer 模板含 GIT_URL_PREFIX 空默认与 GHCR_BASE=ghcr\.io 且 checkout\.sh 回退读 GIT_URL_PREFIX")
def and_f99_installer(ctx):
    sh = _INSTALLER.read_text(encoding="utf-8")
    import re
    m = re.search(r'cat > "\$MIRROR_ROOT_ABS/checkout\.sh" <<CKEOF\n(.*?)\nCKEOF', sh, re.S)
    assert m, "checkout.sh heredoc 未找到"
    ck = m.group(1)
    assert 'GIT_URL_PREFIX="${GIT_URL_PREFIX:-}"' in sh, "env 模板缺 GIT_URL_PREFIX 空默认"
    assert 'GHCR_BASE="${GHCR_BASE:-ghcr.io}"' in sh, "env 模板缺 GHCR_BASE 默认"
    assert 'url.\\${GIT_URL_PREFIX}https://github.com/.insteadOf' in sh, "repo-env 缺 insteadOf 重写"
    assert 'MURL="\\${GIT_URL_PREFIX:-}https://github.com/' in ck, "checkout.sh 真仓回退未读 GIT_URL_PREFIX"


# ---- SC-F99-03（F-99b）：origin 缺失仓 XML 兜底推导 + 网络 FAIL hint ----

@step("given", r"沙箱落位根含 manifests XML 登记仓、无 origin 裸仓、xml 外仓与坏 origin 仓")
def given_f99b_xml(ctx):
    tmp = tempfile.mkdtemp(prefix="f99b-")
    root = Path(tmp); pool = root / "pool"
    up = root / "upstream" / "acme-b"
    up.mkdir(parents=True)
    _git("init", "-b", "main", cwd=str(up))
    (up / "h.txt").write_text("v1", encoding="utf-8")
    _git("add", ".", cwd=str(up)); _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "v1", cwd=str(up))
    origin = root / "origin-b.git"
    _git("clone", "--mirror", str(up), str(origin))
    repo = pool / "acme" / "b.git"
    repo.mkdir(parents=True)
    _git("clone", "--mirror", str(origin), str(repo))
    _git("remote", "remove", "origin", cwd=str(repo))  # bundle/本地种子落位形态：无 origin
    zz = pool / "zz.git"; zz.mkdir(parents=True)
    _git("init", "--bare", "-b", "main", str(zz))
    bad = pool / "bad.git"; bad.mkdir(parents=True)
    _git("init", "--bare", "-b", "main", str(bad))
    _git("remote", "add", "origin", str(root / "no-such-origin.git"), cwd=str(bad))
    man = pool / "manifests"; man.mkdir(parents=True)
    (man / "default.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n'
        '  <project name="acme/b" url="https://github.com/acme/b.git"/>\n</manifest>\n',
        encoding="utf-8")
    ctx["f99b"] = root; ctx["f99b_repo"] = repo
    link = root / "gh" / "acme"; link.mkdir(parents=True)
    os.symlink(root / "origin-b.git", link / "b.git")
    home = root / "home"; home.mkdir()
    (home / ".gitconfig").write_text(
        '[url "%s/"]\n\tinsteadOf = https://github.com/\n' % (root / "gh"), encoding="utf-8")
    ctx["f99b_home"] = home


@step("when", r"运行 mirror-sync\.sh --repos-only（F-99b：XML 兜底与 hint 生效）")
def when_f99b_sync(ctx):
    root = ctx["f99b"]
    env = dict(os.environ); env["HOME"] = str(ctx["f99b_home"])
    r = subprocess.run(["bash", str(_SYNC), str(root / "pool"), "--repos-only"],
                       capture_output=True, text=True, env=env, timeout=120)
    ctx["f99b_rc"] = r.returncode
    ctx["f99b_report"] = (root / "pool" / "pool-sync-report.txt").read_text(encoding="utf-8")


@step("then", r"xml 登记仓 origin 由映射注入且 fetch OK")
def then_f99b_xml(ctx):
    assert "OK acme/b.git" in ctx["f99b_report"], ctx["f99b_report"]
    url = _git("config", "--get", "remote.origin.url", cwd=str(ctx["f99b_repo"]))
    assert url == "https://github.com/acme/b.git", url


@step("then", r"xml 外仓报 SKIP（xml 无此 project）且 FAIL 行附 GIT_URL_PREFIX hint")
def and_f99b_skip_hint(ctx):
    rep = ctx["f99b_report"]
    assert "SKIP zz.git（xml 无此 project）" in rep, rep
    # F-99d 改指向：默认不再输出前缀 hint；FAIL 行改为带真实 fetch stderr 摘要
    assert "FAIL bad.git（fetch 失败：" in rep, rep
    assert "--- fetch stderr (bad.git) ---" in rep, rep
    assert "GIT_URL_PREFIX" not in rep, rep  # 本地路径类错误不属于认证/超时类，无 hint
    assert ctx["f99b_rc"] == 1, ctx["f99b_rc"]
