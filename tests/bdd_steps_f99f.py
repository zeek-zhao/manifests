# F-99f 镜像源菜单制 + checkout-branch 查找序 — BDD steps
import re
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

_ROOT = Path(__file__).resolve().parents[1]
_F99F = {}


def _installer_src():
    return (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')


def _menu_inc():
    """提取 installer 中 ===F99F-MENU-BEGIN/END=== 之间整段（候选数组+norm+ghcr_menu+主流程分支）。"""
    src = _installer_src()
    i = src.index('===F99F-MENU-BEGIN===')
    i = src.index('\n', i) + 1  # 跳过标记行（含中文说明，不能进 bash）
    j = src.index('===F99F-MENU-END===', i)
    return src[i:j]


def _checkout_tpl():
    """提取 installer 中 checkout.sh 生成模板（CKEOF heredoc）。"""
    src = _installer_src()
    i = src.index('<<CKEOF')
    i = src.index('\n', src.index('CKEOF', i)) + 1
    j = src.index('\nCKEOF', i)
    return src[i:j]


def _run_menu(ctx, stdin_lines, env_base=None):
    inc = _menu_inc()
    tmp = Path(tempfile.mkdtemp())
    envf = tmp / 'pool-restore.env'
    envf.write_text('GHCR_BASE="%s"\n' % (env_base or ''), encoding='utf-8')
    inc_p = tmp / 'menu.inc'
    inc_p.write_text(inc, encoding='utf-8')
    script = tmp / 'run-menu.sh'
    script.write_text(
        '#!/usr/bin/env bash\nset -u\nMIRROR=""; LIST_ONLY=0; ASSUME_YES=0; GROUP_ARG=""; MIRROR_ROOT_ABS="%s"\n'
        'source "%s"\necho "SEL=$GHCR_BASE"\n' % (tmp, inc_p),
        encoding='utf-8')
    p = subprocess.run(['bash', str(script)], input=stdin_lines.encode() if stdin_lines else b'',
                       capture_output=True, timeout=30)
    _F99F['rc'] = p.returncode
    _F99F['out'] = p.stdout.decode('utf-8', 'replace')
    _F99F['err'] = p.stderr.decode('utf-8', 'replace')


@step('when', '运行 GHCR 镜像源菜单 输入 "(.*)"')
def when_f99f_menu(ctx, stdin):
    _run_menu(ctx, stdin.replace('\\n', '\n'))


@step('when', '已有 pool-restore.env GHCR_BASE "(.*)" 再运行菜单 输入 "(.*)"')
def when_f99f_menu_prev(ctx, base, stdin):
    _run_menu(ctx, stdin.replace('\\n', '\n'), env_base=base)


@step('then', '菜单显示 6 个候选且首项标注 回车=默认')
def then_f99f_menu_show(ctx):
    assert _F99F['rc'] == 0, _F99F['err']
    e = _F99F['err']
    assert '1) ghcr.io 直连（官方，默认）（回车=默认）' in e, e
    for k in ('2)', '3)', '4)', '5)', '6)'):
        assert re.search(re.escape(k) + r' \S+', e), e
    assert 'ghcr.m.daocloud.io' in e and 'docker.1ms.run' in e and 'hub.rat.dev' in e


@step('then', '所选镜像源为 "?([^"\\s]+)"?')
def then_f99f_sel(ctx, base):
    m = re.search(r'SEL=(\S+)', _F99F['out'])
    assert m and m.group(1) == base, (_F99F['out'], base)


@step('then', '菜单输出含 "(.*)"')
def then_f99f_out(ctx, needle):
    assert needle in _F99F['err'], _F99F['err']


@step('then', '非法输入重问一次后落默认 "(.*)"')
def then_f99f_invalid(ctx, base):
    assert '无效编号' in _F99F['err'], _F99F['err']
    assert _F99F['err'].count('选择镜像源编号') == 2, _F99F['err']
    then_f99f_sel(ctx, base)


@step('then', '首选标记 上次选择 且所选镜像源为 "(.*)"')
def then_f99f_prev(ctx, base):
    assert '（上次选择，回车=此项）' in _F99F['err'], _F99F['err']
    then_f99f_sel(ctx, base)


@step('when', '检查 checkout.sh 生成模板')
def when_f99f_cbtpl(ctx):
    _F99F['cb'] = _checkout_tpl()


@step('then', '查找序含 同目录/pool-tools/kit工具目录 且失败提示列已查路径')
def then_f99f_cblist(ctx):
    cb = _F99F.get('cb') or _checkout_tpl()
    assert '_CB_SELF/checkout-branch.sh' in cb and '_CB_SELF/pool-tools/checkout-branch.sh' in cb
    assert '__KIT_TOOLS__/checkout-branch.sh' in cb
    assert ('已查: ${_CB_LIST[*]}' in cb) or ('已查: \\${_CB_LIST[*]}' in cb)


@step('when', '检查 installer 镜像源菜单分支')
def when_f99f_branch(ctx):
    _F99F['br'] = _installer_src()


@step('then', 'installer 不含连通性探测 probe')
def then_f99f_noprobe(ctx):
    br = _F99F.get('br') or _installer_src()
    assert not re.search(r'^probe\(\)', br, re.M) and 'curl -sm 8' not in br, '菜单制下不应保留连通性探测'


@step('then', 'MIRROR 非空时跳过菜单直接 GHCR_BASE=mirror 且防呆补 scheme')
def then_f99f_mirrorskip(ctx):
    br = _F99F.get('br') or _installer_src()
    i = br.index('if [ -n "$MIRROR" ]')
    seg = br[i:i + 300]
    assert '跳过菜单' in seg and 'https://$(_norm_base "$MIRROR")' in seg
    assert 'case "$GHCR_BASE" in https://*|http://*)' in br


@step('then', '模板 GHCR_BASE 行透传菜单结果')
def then_f99f_env_pass(ctx):
    src = _installer_src()
    assert 'GHCR_BASE="${GHCR_BASE:-ghcr.io}"' in src
    assert 'POOL_GHCR_BASE="${GHCR_BASE:-}"' in src
