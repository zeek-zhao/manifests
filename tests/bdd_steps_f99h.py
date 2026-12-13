# F-99h checkout 健壮性 / 旧版落位增量迁移 / 话术与不自动删除 — BDD steps
import re
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step
from bdd_steps_f99f import _installer_src, _checkout_tpl

_ROOT = Path(__file__).resolve().parents[1]
_F99H = {}


@step('when', '检查 checkout.sh 生成模板健壮性')
def when_f99h_tpl(ctx):
    _F99H['tpl'] = _checkout_tpl()


@step('then', '模板含 cat-file 清单自检 且 原因分析/建议动作 结构化块')
def then_f99h_tpl(ctx):
    tpl = _F99H['tpl']
    assert 'cat-file -e' in tpl and 'manifests/default.xml' in tpl, tpl[:800]
    assert '== 原因分析 ==' in tpl and '== 建议动作' in tpl, tpl[:800]
    assert 'if ! repo init' in tpl and 'if ! repo sync' in tpl, tpl[:800]
    assert '脚本来源' in tpl and '安装器镜像' in tpl, tpl[:800]  # F-99h 启动版本标识


def _render_checkout(tpl, land):
    """把 installer 生成期变量代入模板，得到可执行 checkout.sh（占位 \$ 还原为 $）。"""
    s = tpl.replace('\\$', '\x00')
    s = s.replace('$MIRROR_ROOT_ABS', str(land))
    s = s.replace('$_MBRANCH', 'main')
    s = s.replace('$GROUP_CSV', 'tools')
    s = s.replace('$VERSION', 'vX-TEST')
    s = s.replace('$IMAGE', 'ghcr.io/example/manifests')
    s = s.replace('__KIT_TOOLS__', '/nonexistent-kit-tools')
    return s.replace('\x00', '$')


@step('when', '用旧结构种子运行生成的 checkout.sh')
def when_f99h_run_old(ctx):
    tmp = Path(tempfile.mkdtemp())
    land = tmp / 'land'
    (tmp / 'dest').mkdir(parents=True)
    seed = land / 'manifests.git'
    subprocess.run(['git', 'init', '-q', '--bare', str(seed)], check=True)
    work = tmp / 'seedwork'
    subprocess.run(['git', 'init', '-q', str(work)], check=True)
    (work / 'default.xml').write_text(
        '<manifest><remote name="gh" fetch="https://github.com/"/>'
        '<default remote="gh" revision="refs/heads/master"/>'
        '<project name="a/r" path="r"/></manifest>\n', encoding='utf-8')
    env = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
           'GIT_COMMITTER_EMAIL': 't@t'}
    subprocess.run(['git', '-C', str(work), 'add', '.'], check=True, env=env)
    subprocess.run(['git', '-C', str(work), 'commit', '-qm', 'old'], check=True, env=env)
    subprocess.run(['git', '-C', str(work), 'push', '-q', str(seed), 'HEAD:main'], check=True)
    # 旧版落位特征：default.xml 在仓库根，无 manifests/ 子目录（上面正是如此）
    (land / 'repo-env.sh').write_text(':\n', encoding='utf-8')
    script = tmp / 'checkout.sh'
    script.write_text(_render_checkout(_checkout_tpl(), land), encoding='utf-8')
    p = subprocess.run(['bash', str(script), str(tmp / 'dest')],
                       capture_output=True, timeout=30)
    _F99H['rc'] = p.returncode
    _F99H['err'] = p.stderr.decode('utf-8', 'replace')


@step('then', '退出码 3 且输出含 原因分析 与 mirror-sync.sh 建议')
def then_f99h_rc3(ctx):
    assert _F99H['rc'] == 3, (_F99H['rc'], _F99H['err'])
    e = _F99H['err']
    assert '== 原因分析 ==' in e, e
    assert '旧版落位' in e or '不一致' in e, e
    assert 'mirror-sync.sh' in e, e


@step('when', '检查安装器旧版落位迁移块')
def when_f99h_mig(ctx):
    _F99H['src'] = _installer_src()


@step('then', '迁移提示与保留警告存在且无删除 manifests.git 路径')
def then_f99h_mig(ctx):
    src = _F99H['src']
    assert '检测到旧版落位' in src, src[:400]
    assert '不删除既有镜像仓' in src, src[:400]
    assert '旧种子保留在' in src, src[:400]  # 刷新失败时保留并警告，不自动删除
    # 迁移路径只 fetch 更新，不允许 rm manifests.git
    for m in re.finditer(r'rm\s+-rf?[^\n]*manifests\.git', src):
        raise AssertionError('发现删除清单镜像路径: %s' % m.group(0))


@step('when', '检查安装器提示话术')
def when_f99h_copy(ctx):
    _F99H['src'] = _installer_src()


@step('then', '话术含 checkout.sh 与 mirror-sync.sh 与 github-proxy-config.sh 推荐')
def then_f99h_copy(ctx):
    src = _F99H['src']
    assert '推荐封装脚本' in src, src[:400]
    assert 'bash $MIRROR_ROOT_ABS/checkout.sh' in src, src[:400]
    assert 'bash $MIRROR_ROOT_ABS/mirror-sync.sh' in src, src[:400]
    assert 'github-proxy-config.sh set' in src, src[:400]
    assert '附录' in src, src[:400]  # 裸 git 命令降级为附录


@step('when', '检查安装器临时文件处置')
def when_f99h_tmp(ctx):
    _F99H['src'] = _installer_src()


@step('then', 'trash 保留提示存在且无列表文件 rm 路径')
def then_f99h_tmp(ctx):
    src = _F99H['src']
    assert '.trash' in src and '未删除，已保留在' in src, src[:400]
    assert not re.search(r'rm -f "\$TOOLS_DIR"/\.(groups|list)', src), src[:400]
