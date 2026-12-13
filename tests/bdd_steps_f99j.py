#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bdd_steps_f99j.py — F-99j 工具包强制更新/离线复用/自更新链。"""
import re
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step
from bdd_steps_f99f import _checkout_tpl, _installer_src

_ROOT = Path(__file__).resolve().parents[1]
_F99J = {}


def _run_installer(extra_args, cwd):
    env = dict(__import__("os").environ)
    env["PYTHONPATH"] = str(_ROOT / "tests")
    return subprocess.run(
        ["bash", str(_ROOT / "tools" / "consume" / "pool-installer.sh")] + extra_args,
        cwd=str(cwd), env=env, capture_output=True, text=True, timeout=180, input="")


@step('when', '以 --force --offline 运行安装器')
def when_f99j_mutex(ctx):
    r = _run_installer(["--force", "--offline", "--list-only"], _ROOT)
    _F99J['rc'] = r.returncode
    _F99J['out'] = r.stdout + r.stderr


@step('then', '退出码 2 且提示互斥')
def then_f99j_mutex(ctx):
    assert _F99J['rc'] == 2, (_F99J['rc'], _F99J['out'][-300:])


@step('when', '检查安装器探测失败分支文案')
def when_f99j_probe(ctx):
    _F99J['src'] = _installer_src()


@step('then', '沿用提示含 --force 或改 ghcr.io 直连 且非静默输出')
def then_f99j_probe(ctx):
    src = _F99J['src']
    assert '无法比对远端 digest' in src, '缺少探测失败可见提示'
    assert '--force 或改 ghcr.io 直连' in src, '缺少强制更新入口指引'
    # 输出到 stderr/stdout 可见（echo >&2 或 echo），不允许纯赋值吞掉
    assert re.search(r'echo "无法比对远端 digest[^\n]*" >&2', src)


@step('when', '检查安装器 exec 重启块')
def when_f99j_exec(ctx):
    _F99J['src'] = _installer_src()


@step('then', '重启命令指向新 pool-tools 且原参数剔除 --force')
def then_f99j_exec(ctx):
    src = _F99J['src']
    assert 'exec bash "$TOOLS_DIR/pool-installer.sh"' in src, '缺少新版安装器 exec 重启'
    assert re.search(r'"--force" \] && continue', src), '重启参数未剔除 --force'
    assert '工具包已更新，请重跑一次安装器' in src, '缺少重启失败兜底提示'


@step('when', '以 --offline 运行安装器且无工具包')
def when_f99j_offline(ctx):
    tmp = tempfile.mkdtemp(prefix='f99j-')
    # cwd 用空临时目录：避免解析到仓库根既有 pool-tools（无工具包前置条件才成立）
    r = _run_installer(["--offline", "--landing-root", tmp, "--group", "tools", "--yes"], tmp)
    _F99J['rc'] = r.returncode
    _F99J['out'] = r.stdout + r.stderr


@step('then', '退出码 3 且提示先联网运行一次')
def then_f99j_offline(ctx):
    assert _F99J['rc'] == 3, (_F99J['rc'], _F99J['out'][-400:])
    assert '请先联网运行一次' in _F99J['out']


@step('when', '检查 checkout.sh 模板与安装器 echo 行')
def when_f99j_f97(ctx):
    src = _installer_src()
    tpl = _checkout_tpl()
    _F99J['echo_lines'] = [
        l for l in (tpl.splitlines() + src.splitlines())
        if l.strip().startswith('echo')
    ]


@step('then', '无任何 echo 输出行含 F-97')
def then_f99j_f97(ctx):
    bad = [l for l in _F99J['echo_lines'] if 'F-97' in l]
    assert not bad, bad
