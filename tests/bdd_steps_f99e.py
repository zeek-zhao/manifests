# -*- coding: utf-8 -*-
"""F-99e BDD 步骤：github-proxy-config.sh（全局 insteadOf 代理，替代 GIT_URL_PREFIX）。

离线沙箱自证：隔离 HOME 真写 git 全局配置并回读校验 5 条 insteadOf；
key 全程不回显（status 掩码）；unset 精确撤销本脚本条目不碰其他配置。
"""
import os
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
_PROXY = _TOOLS / "consume" / "github-proxy-config.sh"
_INSTALLER = _TOOLS / "consume" / "pool-installer.sh"
_SYNC = _TOOLS / "consume" / "mirror-sync.sh"

_KEY = "f99e-test-key"  # 沙箱测试值，非真实凭证


def _run_proxy(home, *args, env_extra=None):
    env = dict(os.environ)
    env["HOME"] = str(home)
    env.pop("GITHUB_PROXY_HOST", None); env.pop("GITHUB_PROXY_KEY", None)
    env.update(env_extra or {})
    return subprocess.run(["bash", str(_PROXY), *args],
                          capture_output=True, text=True, env=env, timeout=60)


def _global_config(home, *args):
    return subprocess.run(["git", "config", "--global", *args], env={"HOME": str(home), "PATH": os.environ["PATH"]},
                          capture_output=True, text=True).stdout


# ---- SC-F99E-01：set → 5 条 insteadOf → status 掩码 → unset 撤销 ----

@step("given", r"隔离 HOME 沙箱（GITHUB_PROXY_HOST/GITHUB_PROXY_KEY 环境变量注入）")
def given_f99e_home(ctx):
    ctx["f99e_home"] = Path(tempfile.mkdtemp(prefix="f99e-"))
    # 环境变量传参形态（避免 key 出现在命令行/ps）；主机与 key 均走 env
    ctx["f99e_env"] = {"GITHUB_PROXY_HOST": "https://gw.f99e.example", "GITHUB_PROXY_KEY": _KEY}


@step("when", r"运行 github-proxy-config\.sh set（env 变量传参）")
def when_f99e_set(ctx):
    r = _run_proxy(ctx["f99e_home"], "set", env_extra=ctx["f99e_env"])
    ctx["f99e_set"] = r


@step("then", r"全局 git config 出现 5 条 insteadOf（gh/api/raw gist/raw codeload 五域）")
def then_f99e_five(ctx):
    assert ctx["f99e_set"].returncode == 0, ctx["f99e_set"].stderr
    assert "set-ok" in ctx["f99e_set"].stdout and "5/5" in ctx["f99e_set"].stdout, ctx["f99e_set"].stdout
    out = _global_config(ctx["f99e_home"], "--get-regexp", r"^url\..*insteadOf$")
    # git 对变量名做大小写不敏感匹配/归一，比较统一小写去重
    got = {ln.split(" ", 1)[0].lower() for ln in out.strip().splitlines() if ln}
    H = "https://gw.f99e.example"
    want = {
        "url.%s/gh/%s/https://github.com/.insteadof" % (H, _KEY),
        "url.%s/api/%s/https://api.github.com/.insteadof" % (H, _KEY),
        "url.%s/raw/%s/https://raw.githubusercontent.com/.insteadof" % (H, _KEY),
        "url.%s/raw/%s/https://gist.githubusercontent.com/.insteadof" % (H, _KEY),
        "url.%s/codeload/%s/https://codeload.github.com/.insteadof" % (H, _KEY),
    }
    assert got == want, got ^ want
    # 重写方向校验：真实 URL → 代理 URL
    v = _global_config(ctx["f99e_home"], "--get", want.pop()).strip()
    assert v == "https://github.com/", v


@step("then", r"status 输出掩码 key 且不出现明文 KEY")
def and_f99e_mask(ctx):
    r = _run_proxy(ctx["f99e_home"], "status")
    assert r.returncode == 0, r.stderr
    assert _KEY not in r.stdout, r.stdout  # 明文 key 不回显
    assert "/***/https://github.com/.insteadOf" in r.stdout, r.stdout  # 掩码形态
    # set 的 stdout 也不得出现明文 key
    assert _KEY not in ctx["f99e_set"].stdout, ctx["f99e_set"].stdout


@step("when", r"运行 github-proxy-config\.sh unset")
def when_f99e_unset(ctx):
    ctx["f99e_unset"] = _run_proxy(ctx["f99e_home"], "unset")


@step("then", r"全局 insteadOf 全部撤销且 status 回到未配置")
def then_f99e_unset(ctx):
    assert ctx["f99e_unset"].returncode == 0, ctx["f99e_unset"].stderr
    assert "unset-ok" in ctx["f99e_unset"].stdout, ctx["f99e_unset"].stdout
    out = _global_config(ctx["f99e_home"], "--get-regexp", r"^url\..*insteadOf$")
    assert _KEY not in out and not out.strip(), out  # 5 条全部撤销且 key 无残留
    assert _KEY not in ctx["f99e_unset"].stdout, ctx["f99e_unset"].stdout
    r = _run_proxy(ctx["f99e_home"], "status")
    assert "未配置" in r.stdout, r.stdout


# ---- SC-F99E-02：GIT_URL_PREFIX 全链路下线（文件断言，改指向不删校验） ----

@step("then", r"mirror-sync\.sh 不再含 prefix_join/GIT_URL_PREFIX（URL 永不改写）")
def then_f99e_sync_nopfx(ctx):
    s = _SYNC.read_text(encoding="utf-8")
    assert "prefix_join" not in s and "GIT_URL_PREFIX" not in s, "mirror-sync.sh 仍有前缀机制残留"
    assert "ghcr_ref" in s  # GHCR_BASE 镜像源替换保留


@step("then", r"installer env 模板无 GIT_URL_PREFIX 字段（旧 env 残留字段读时忽略）")
def and_f99e_env_nopfx(ctx):
    sh = _INSTALLER.read_text(encoding="utf-8")
    assert 'GIT_URL_PREFIX="${GIT_URL_PREFIX:-}"' not in sh, "env 模板仍有 GIT_URL_PREFIX 字段"
    assert "旧 env 文件若残留该前缀字段，本脚本不读取、不报错" in sh  # 兼容声明


@step("then", r"repo-env\.sh 生成段无前缀 insteadOf 拼装（仅 GH_TOKEN 认证注入保留）")
def and_f99e_repoenv(ctx):
    sh = _INSTALLER.read_text(encoding="utf-8")
    assert "${GIT_URL_PREFIX}https://github.com/.insteadOf" not in sh.replace("\\", ""), "repo-env 仍有前缀 insteadOf 拼装"
    gh_head = "url.https://x-access-token:" + "$" + "{GH" + "_TOKEN"  # heredoc 内 $\{GH_TOKEN\} 或 $\{GH_TOKEN:-\} 两种写法均认可
    sh2 = sh.replace("\\", "")
    assert gh_head in sh2 and "x-access-token:" in sh2, sh2[sh2.find("repo-env")][:200] if "repo-env" in sh2 else "repo-env 段缺失"
    assert "@github.com/.insteadOf" in sh2  # GH_TOKEN 注入保留


@step("then", r"checkout\.sh MURL 为纯真仓 URL（无前缀变量拼接）")
def and_f99e_murl(ctx):
    import re
    sh = _INSTALLER.read_text(encoding="utf-8")
    m = re.search(r'cat > "\$MIRROR_ROOT_ABS/checkout\.sh" <<CKEOF\n(.*?)\nCKEOF', sh, re.S)
    assert m, "checkout.sh heredoc 未找到"
    ck = m.group(1)
    assert 'GIT_URL_PREFIX' not in ck, "checkout.sh 仍有前缀拼接"
    assert 'MURL="https://github.com/zeek-zhao/manifests.git"' in ck
