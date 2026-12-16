#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bdd_steps_f99n.py — F-99n 检出对象本地命中（alternates 直写/协商 refs/统计块）。"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

_ROOT = Path(__file__).resolve().parents[1]
_F99N = {}


def _installer_src():
    return (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')


def _checkout_tpl():
    m = re.search(r'cat > "\$MIRROR_ROOT_ABS/checkout\.sh" <<CKEOF\n(.*?)\nCKEOF', _installer_src(), re.S)
    assert m, 'checkout.sh heredoc 未找到'
    return m.group(1)


@step('when', '检查 checkout.sh 模板 F-99n 标记')
def when_f99n_tpl(ctx):
    _F99N['tpl'] = _checkout_tpl()


@step('then', 'alternates 直写块与 PY99N 解析器与统计块标记齐全')
def then_f99n_tpl(ctx):
    tpl = _F99N['tpl']
    assert 'objects/info/alternates' in tpl, '缺 alternates 直写'
    assert 'PY99N' in tpl, '缺清单解析器 heredoc'
    assert "name + '.git'" in tpl, 'PO 路径应为 name+".git"（repo 的 <name>.git.git 布局）'
    assert 'refs/mirror-seed' in tpl, '缺协商 refs 预置'
    assert '【检出统计】' in tpl, '缺统计块'
    assert '[本地对象]' in tpl and '[网络回退]' in tpl, '缺来源标注'
    assert 'cat .repo/project-objects/*/*.git.git/objects/info/alternates' in tpl, '缺自查命令'
    assert "'manifests', 'repo'" in tpl, '缺自身排除'
    assert 'os.makedirs' in tpl and "'a'" in tpl, '应为创建目录+追加（不覆盖已有 alternates）'
    assert 'os.path.relpath' in tpl, '缺 F-101 相对路径化'
    assert 'alternates 相对路径化' in tpl, '缺相对化汇总行'
    assert 'dirname' in tpl, '统计块应兼容相对路径行（相对 alternates 所在目录解析）'


@step('when', '检查安装器附录裸命令')
def when_f99n_appendix(ctx):
    _F99N['installer'] = _installer_src()


@step('then', '附录以 file:// 为主且 pinned github 回退串保留')
def then_f99n_appendix(ctx):
    src = _F99N['installer']
    assert '附录（等价裸命令，本地镜像 file:// 为主）' in src, '附录文案未改 file:// 为主'
    assert 'repo init -u file://$MIRROR_ROOT_ABS/manifests.git' in src, '附录缺 file:// 主命令'
    pin = ('repo init -u https://github.com/zeek-zhao/manifests.git -b $_MBRANCH -m manifests/default.xml '
           '--reference=$MIRROR_ROOT_ABS/ --no-clone-bundle')
    assert pin in src, 'B13 钉住的 github 回退串丢失'
    assert '清单镜像缺失时等价回退' in src


@step('given', '构造镜像落位夹具（双源清单：1 仓有镜像 1 仓缺失）与 stub repo')
def given_f99n_fixture(ctx):
    tmp = Path(tempfile.mkdtemp(prefix='f99n-'))
    mirror = tmp / 'mirror'
    bin_dir = tmp / 'bin'
    ws = tmp / 'ws'
    bin_dir.mkdir(parents=True)
    (bin_dir / 'repo').write_text(
        '#!/usr/bin/env bash\n'
        'set -e\n'
        'case "$1" in\n'
        '  init)\n'
        '    shift 4  # -u <url> -b <branch>\n'
        '    mkdir -p .repo/manifests\n'
        '    git -C "$MIRROR_FIX/manifests.git" archive "$MIRROR_FIX_BRANCH" | tar -x -C .repo/manifests\n'
        '    ;;\n'
        '  sync)\n'
        '    python3 - "$MIRROR_FIX" <<\'PYSTUB\'\n'
        'import os, sys\n'
        'import xml.etree.ElementTree as ET\n'
        'mroot = ".repo/manifests"\n'
        'seen = set(); projs = []\n'
        'def parse(path):\n'
        '    if path in seen: return\n'
        '    seen.add(path)\n'
        '    try: t = ET.parse(path)\n'
        '    except Exception: return\n'
        '    for el in t.getroot().iter():\n'
        '        tag = el.tag.rsplit("}", 1)[-1]\n'
        '        if tag == "include" and el.get("name"):\n'
        '            nm = el.get("name")\n'
        '            for c in (os.path.join(mroot, nm), os.path.join(os.path.dirname(path), nm)):\n'
        '                if os.path.isfile(c): parse(c); break\n'
        '        elif tag == "project" and el.get("name"):\n'
        '            projs.append((el.get("name"), el.get("path") or el.get("name")))\n'
        'parse(os.path.join(mroot, "manifests", "default.xml"))\n'
        'for name, p in projs:\n'
        '    os.makedirs(os.path.join(".repo", "project-objects", name + ".git"), exist_ok=True)\n'
        '    os.makedirs(os.path.join(".repo", "projects", p + ".git", "refs"), exist_ok=True)\n'
        'PYSTUB\n'
        '    ;;\n'
        'esac\n',
        encoding='utf-8')
    for p in (bin_dir / 'repo',):
        p.chmod(p.stat().st_mode | stat.S_IEXEC | 0o111)
    # manifests.git：default.xml + include/group-x.xml，两个 project
    mb = tmp / 'mb'
    subprocess.run(['git', 'init', '-q', str(mb)], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(mb), 'config', 'user.email', 't@t'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(mb), 'config', 'user.name', 't'], check=True, capture_output=True)
    (mb / 'manifests').mkdir()
    (mb / 'manifests' / 'default.xml').write_text(
        '<?xml version="1.0"?>\n<manifest>\n'
        '  <remote name="github_https" fetch="https://github.com/" />\n'
        '  <include name="include/group-x.xml" />\n'
        '</manifest>\n', encoding='utf-8')
    (mb / 'manifests' / 'include').mkdir()
    (mb / 'manifests' / 'include' / 'group-x.xml').write_text(
        '<?xml version="1.0"?>\n<manifest>\n'
        '  <project path="x/alpha" remote="github_https" name="acme/alpha.git" revision="refs/heads/main" />\n'
        '  <project path="x/beta" remote="gitee_https" name="bob/beta.git" revision="refs/heads/main" />\n'
        '</manifest>\n', encoding='utf-8')
    subprocess.run(['git', '-C', str(mb), 'add', '.'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(mb), 'commit', '-q', '-m', 'm'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(mb), 'branch', '-q', '-M', 'rels-v2.16'], check=True, capture_output=True)
    # 落位镜像：manifests.git + acme/alpha.git（beta 缺失 → 网络回退）
    shutil.copytree(mb, mirror / 'manifests.git')
    subprocess.run(['git', '-C', str(mirror / 'manifests.git'), 'config', 'core.bare', 'true'], check=True, capture_output=True)
    alpha = tmp / 'alpha-src'
    subprocess.run(['git', 'init', '-q', str(alpha)], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(alpha), 'config', 'user.email', 't@t'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(alpha), 'config', 'user.name', 't'], check=True, capture_output=True)
    (alpha / 'f.txt').write_text('v1\n', encoding='utf-8')
    subprocess.run(['git', '-C', str(alpha), 'add', '.'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(alpha), 'commit', '-q', '-m', 'v1'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(alpha), 'branch', '-q', '-M', 'main'], check=True, capture_output=True)
    subprocess.run(['git', 'clone', '--bare', '-q', str(alpha), str(mirror / 'acme' / 'alpha.git')], check=True, capture_output=True)
    # 生成 checkout.sh：模拟安装器生成段（提取模板 + sed 替换）
    tpl = _checkout_tpl()
    group_csv = 'g1'
    mbranch = 'rels-v2.16'
    sh = tpl.replace('$MIRROR_ROOT_ABS', str(mirror)).replace('$_MBRANCH', mbranch).replace('$GROUP_CSV', group_csv)
    sh = sh.replace('$IMAGE', 'test:1').replace('$VERSION', 'v0')
    # 运行时变量保留 \$ 前缀 → 去掉转义
    sh = sh.replace('\\$', '$')
    sh = sh.replace('__KIT_TOOLS__', str(bin_dir))
    (mirror / 'checkout.sh').write_text(sh, encoding='utf-8')
    os.chmod(mirror / 'checkout.sh', 0o755)
    (mirror / 'repo-env.sh').write_text('export PATH="%s:$PATH"\nexport MIRROR_FIX="%s"\nexport MIRROR_FIX_BRANCH="%s"\n' % (bin_dir, mirror, mbranch), encoding='utf-8')
    (mirror / 'pool-groups.txt').write_text('g1\n', encoding='utf-8')
    ctx['f99n'] = {'tmp': tmp, 'mirror': mirror, 'ws': ws, 'bin': bin_dir}


@step('when', '运行生成的 checkout.sh')
def when_f99n_run(ctx):
    fx = ctx['f99n']
    fx['ws'].mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env['PATH'] = str(fx['bin']) + os.pathsep + env['PATH']
    p = subprocess.run(['bash', str(fx['mirror'] / 'checkout.sh'), str(fx['ws'])],
                       capture_output=True, text=True, cwd=str(fx['tmp']), env=env, timeout=120)
    ctx['f99n']['rc'] = p.returncode
    ctx['f99n']['out'] = p.stdout
    ctx['f99n']['err'] = p.stderr


@step('then', 'alternates 指向 mirror 真身且缺镜像仓跳过且协商 refs 已预置')
def then_f99n_alternates(ctx):
    fx = ctx['f99n']
    assert fx['rc'] == 0, (fx['rc'], fx['out'][-500:], fx['err'][-500:])
    ws = fx['ws']
    alt = ws / '.repo' / 'project-objects' / 'acme' / 'alpha.git.git' / 'objects' / 'info' / 'alternates'
    assert alt.is_file(), 'alternates 未落盘'
    content = alt.read_text(encoding='utf-8')
    # F-101：alternates 行应为相对路径（相对本文件所在目录），且解析目标真实存在
    for ln in content.splitlines():
        assert ln, content
        assert not ln.startswith('/'), 'alternates 应为相对路径: %r' % ln
        tgt = os.path.normpath(os.path.join(str(alt.parent), ln))
        assert os.path.isdir(tgt), '相对行解析目标不存在: %s -> %s' % (ln, tgt)
    expect = os.path.relpath(str(fx['mirror'] / 'acme' / 'alpha.git' / 'objects'), str(alt.parent)) + '\n'
    assert content == expect, content
    beta_alt = ws / '.repo' / 'project-objects' / 'bob' / 'beta.git.git' / 'objects' / 'info' / 'alternates'
    assert not beta_alt.exists(), '缺镜像仓不应写 alternates'
    seed = ws / '.repo' / 'projects' / 'x' / 'alpha.git' / 'refs' / 'mirror-seed' / 'head'
    assert seed.is_file(), '协商 refs 未预置'
    head = seed.read_text(encoding='utf-8').strip()
    real = subprocess.run(['git', '--git-dir', str(fx['mirror'] / 'acme' / 'alpha.git'), 'rev-parse', 'HEAD'],
                          capture_output=True, text=True).stdout.strip()
    assert head == real, (head, real)


@step('then', '统计块含仓数与本地命中回退分布与自查命令')
def then_f99n_stats(ctx):
    out = ctx['f99n']['out']
    assert '【检出统计】' in out, out[-600:]
    assert '仓数 2' in out, out[-600:]
    assert '[本地对象]' in out and 'acme/alpha.git [本地对象]' in out, out[-600:]
    assert 'bob/beta.git [网络回退]' in out, out[-600:]
    assert '本地对象命中 1 / 网络回退 1' in out, out[-600:]
    assert '.repo 体积' in out and '耗时' in out, out[-600:]
    assert '自查: cat .repo/project-objects' in out, out[-600:]


@step('when', '检查 checkout.sh 删除路径')
def when_f99n_nodes(ctx):
    _F99N['tpl'] = _checkout_tpl()


@step('then', '无 rm -rf/unlink 指向 .repo/project-objects 或 .repo/projects 或 mirror 落位')
def then_f99n_nodes(ctx):
    tpl = _F99N['tpl']
    for (i, line) in enumerate(tpl.splitlines(), 1):
        if re.search(r'rm\s+-rf|unlink|shutil\.rmtree', line):
            assert '.repo/project-objects' not in line and '.repo/projects' not in line, (i, line)
    assert 'rm -rf' not in tpl or all('.repo' not in l for l in tpl.splitlines() if 'rm -rf' in l), '模板出现 .repo 删除'


@step('when', '整体搬迁 mirror 与工作区到新路径')
def when_f99n_mv(ctx):
    fx = ctx['f99n']
    newp = Path(str(fx['tmp']) + '-moved')
    os.rename(str(fx['tmp']), str(newp))
    fx['tmp'] = newp
    fx['mirror'] = newp / 'mirror'
    fx['ws'] = newp / 'ws'


@step('then', '搬迁后相对 alternates 仍解析到镜像真身')
def then_f99n_after_mv(ctx):
    fx = ctx['f99n']
    alt = fx['ws'] / '.repo' / 'project-objects' / 'acme' / 'alpha.git.git' / 'objects' / 'info' / 'alternates'
    lines = [l for l in alt.read_text(encoding='utf-8').splitlines() if l]
    assert lines, 'alternates 为空'
    for ln in lines:
        assert not ln.startswith('/'), '搬迁后仍应只有相对行: %r' % ln
        tgt = os.path.normpath(os.path.join(str(alt.parent), ln))
        assert tgt == str(fx['mirror'] / 'acme' / 'alpha.git' / 'objects'), (tgt,)
        assert os.path.isdir(tgt), '搬迁后相对引用失效: %s' % tgt
