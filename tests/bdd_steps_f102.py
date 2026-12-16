#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bdd_steps_f102.py — F-102 consume 侧：安装器 7 天未同步提醒 + mirror-sync 两轮幂等。"""
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from bdd_runner import step

_ROOT = Path(__file__).resolve().parents[1]
_INSTALLER = _ROOT / 'tools' / 'consume' / 'pool-installer.sh'
_SYNC = _ROOT / 'tools' / 'consume' / 'mirror-sync.sh'
_F102 = {}


def _git(*args, cwd=None):
    return subprocess.run(['git'] + list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout


@step('given', '沙箱镜像根含 pool-sync-report.txt 与安装器 7 天提醒块')
def given_f102_reminder(ctx):
    src = _INSTALLER.read_text(encoding='utf-8')
    m = re.search(r'# F-102 ①7 天未同步提醒.*?\n(?:.*?\n)*?fi\n', src)
    assert m, '安装器未找到 F-102 7 天提醒块'
    block = m.group(0)
    # 提醒块必须只打印建议命令，绝不代跑 sync（块内不得有对 mirror-sync.sh 的执行调用）
    assert not re.search(r'^\s*(bash|sh)\s+.*mirror-sync', block, re.M), '提醒块含 sync 执行调用'
    assert '604800' in block and '--repos-only' in block, '块缺阈值或建议命令'
    tmp = Path(tempfile.mkdtemp(prefix='f102-'))
    mirror = tmp / 'mirror'
    mirror.mkdir()
    (mirror / 'pool-sync-report.txt').write_text('MIRROR_SYNC_REPORT v1\n', encoding='utf-8')
    (tmp / 'remind.sh').write_text(
        'MIRROR_ROOT_ABS="%s"\n%s\n' % (mirror, block), encoding='utf-8')
    ctx['f102'] = {'tmp': tmp, 'mirror': mirror, 'sh': tmp / 'remind.sh'}


def _run_remind(ctx):
    p = subprocess.run(['bash', str(ctx['f102']['sh'])], capture_output=True, text=True, timeout=60)
    ctx['f102_out'] = p.stdout + p.stderr


@step('when', '报告 mtime 改为 9 天前并运行提醒块')
def when_f102_old(ctx):
    old = time.time() - 9 * 86400
    os.utime(str(ctx['f102']['mirror'] / 'pool-sync-report.txt'), (old, old))
    _run_remind(ctx)


@step('when', '报告 mtime 改为刚刚并运行提醒块')
def when_f102_fresh(ctx):
    os.utime(str(ctx['f102']['mirror'] / 'pool-sync-report.txt'))
    _run_remind(ctx)


@step('when', '报告删除并运行提醒块')
def when_f102_missing(ctx):
    (ctx['f102']['mirror'] / 'pool-sync-report.txt').unlink()
    _run_remind(ctx)


@step('then', '提示行出现且建议 mirror-sync\\.sh --repos-only 且不代跑')
def then_f102_warn(ctx):
    out = ctx['f102_out']
    assert '镜像上次同步为' in out and '超过 7 天' in out, out
    assert 'mirror-sync.sh --repos-only' in out, out
    # 输出仅一行提示（提醒不代跑：无 sync 执行痕迹/无 OK/FAIL 报告行）
    assert 'OK ' not in out and 'FAIL ' not in out, out


@step('then', '提示行不出现')
def then_f102_quiet(ctx):
    assert '镜像上次同步为' not in ctx['f102_out'], ctx['f102_out']


# ---- SC-F102-02：mirror-sync 两轮幂等（同沙箱连跑两轮计数一致、第二轮无 FAIL） ----

@step('given', '沙箱落位根含单可达仓（无坏 origin）')
def given_f102_sandbox(ctx):
    tmp = tempfile.mkdtemp(prefix='f102b-')
    root = Path(tmp)
    up = root / 'upstream' / 'acme-a'
    up.mkdir(parents=True)
    _git('init', '-b', 'main', cwd=str(up))
    (up / 'f.txt').write_text('v1', encoding='utf-8')
    _git('add', '.', cwd=str(up))
    env_git = ['-c', 'user.email=t@t', '-c', 'user.name=t']
    _git(*env_git, 'commit', '-m', 'v1', cwd=str(up))
    origin = root / 'origin-acme.git'
    _git('remote', 'add', 'origin', str(origin), cwd=str(up))
    _git('clone', '--mirror', str(up), str(origin))
    pool = root / 'pool'
    repo = pool / 'acme' / 'a.git'
    repo.mkdir(parents=True)
    _git('clone', '--mirror', str(origin), str(repo))
    _git('remote', 'set-url', 'origin', 'https://github.com/acme/a.git', cwd=str(repo))
    # insteadOf 重写到本机可达 origin（等价 github-proxy-config.sh 全局代理角色）
    link_root = root / 'gh' / 'acme'
    link_root.mkdir(parents=True)
    os.symlink(root / 'origin-acme.git', link_root / 'a.git')
    home = root / 'home'
    home.mkdir()
    (home / '.gitconfig').write_text(
        '[url "%s/"]\n\tinsteadOf = https://github.com\n\tinsteadOf = https://github.com/\n' % (root / 'gh'),
        encoding='utf-8')
    ctx['f102b'] = {'root': root, 'pool': pool}
    ctx['f102b_env'] = {**os.environ, 'HOME': str(home)}


def _parse_counts(report):
    return {
        'ok': len(re.findall(r'^OK ', report, re.M)),
        'skip': len(re.findall(r'^SKIP ', report, re.M)),
        'fail': len(re.findall(r'^FAIL ', report, re.M)),
    }


@step('when', '连跑两轮 mirror-sync\\.sh --repos-only')
def when_f102_twice(ctx):
    ctx['f102b_runs'] = []
    for i in range(2):
        p = subprocess.run(['bash', str(_SYNC), str(ctx['f102b']['pool']), '--repos-only'],
                           capture_output=True, text=True, env=ctx['f102b_env'], timeout=120)
        report = (ctx['f102b']['pool'] / 'pool-sync-report.txt').read_text(encoding='utf-8')
        ctx['f102b_runs'].append({'rc': p.returncode, 'report': report, 'counts': _parse_counts(report)})


@step('then', '两轮 OK/SKIP/FAIL 计数一致且第二轮无 FAIL 且均成功')
def then_f102_idempotent(ctx):
    r1, r2 = ctx['f102b_runs']
    assert r1['rc'] == 0 and r2['rc'] == 0, (r1['rc'], r2['rc'], r1['report'], r2['report'])
    assert r1['counts'] == r2['counts'], (r1['counts'], r2['counts'])
    assert r2['counts']['ok'] >= 1, r2['report']
    assert r2['counts']['fail'] == 0 and '\nFAIL ' not in ('\n' + r2['report']), r2['report']
