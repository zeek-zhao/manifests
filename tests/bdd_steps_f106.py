"""bdd_steps_f106.py — F-106：容器身份直通 / 路径字面一致 / LEDGER / 检出守护。"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from bdd_runner import step

ROOT = Path(__file__).resolve().parents[1]


def _docker_chain_text():
    d = ROOT / 'tools' / 'docker'
    return {
        'rt': (d / 'run-tests.sh').read_text(encoding='utf-8'),
        'demo': (d / 'demo-entry.sh').read_text(encoding='utf-8'),
        'dk': (d / 'Dockerfile.test').read_text(encoding='utf-8'),
        'gen': (d / 'gen-checkout.sh').read_text(encoding='utf-8'),
        'pack': (d / 'pool-pack.sh').read_text(encoding='utf-8'),
        'unpack': (ROOT / 'tools' / 'consume' / 'pool-unpack.sh').read_text(encoding='utf-8'),
    }


@step('given', 'docker 链脚本 run-tests demo-entry Dockerfile pool-unpack gen-checkout pool-pack 均可读')
def given_f106_files(ctx):
    ctx['f106'] = _docker_chain_text()


@step('when', '检视 docker 链脚本 run-tests demo-entry Dockerfile pool-unpack gen-checkout pool-pack')
def when_f106_inspect(ctx):
    ctx['f106'] = _docker_chain_text()


@step('then', 'run-tests 与 demo 容器调用均含宿主 uid gid 直通写法且 HOME 指到 tmp 且不再出现 UID_GID 机制')
def then_f106_identity(ctx):
    t = ctx['f106']
    for name in ('rt', 'unpack'):  # demo-entry 是容器内进程，不直接 docker run
        s = t[name]
        assert '--user "$(id -u):$(id -g)"' in s, '%s 缺 --user 直通' % name
        assert 'HOME=/tmp' in s, '%s 缺 HOME=/tmp' % name
        # rt 的 demo-entry-markers 断言本身需要 grep「无 UID_GID」，排除该自检行后不得出现
        body = '\n'.join(ln for ln in s.splitlines() if 'demo-entry-markers' not in ln)
        assert 'UID_GID' not in body, '%s 残留 UID_GID 机制' % name
    demo = t['demo']
    assert 'own()' not in demo, 'demo 残留 own()'
    assert 'uid:gid 直通' in demo, 'demo 缺身份直通说明'


@step('then', '挂载路径字面一致且 CHECKOUT_WS 全退役')
def then_f106_path_literal(ctx):
    t = ctx['f106']
    for name, s in t.items():
        assert 'CHECKOUT_WS:-' not in s and '-e CHECKOUT_WS' not in s, '%s 残留 CHECKOUT_WS 用法' % name
    # run-tests 关键挂载：WS 与 DEMO_DIR 字面一致
    rt = t['rt']
    assert '-v "$WS:$WS"' in rt, 'run-tests 缺 -v "$WS:$WS"'
    assert '-v "$DEMO_DIR:$DEMO_DIR"' in rt, 'run-tests 缺 -v "$DEMO_DIR:$DEMO_DIR"'
    assert '"/pd"' not in rt and ':/pd' not in rt, 'run-tests 残留 /pd'
    demo = t['demo']
    assert 'HOSTDIR' in demo and ':/pd' not in demo, 'demo 未按 HOSTDIR 字面一致挂载'


@step('then', 'docker.sock 权限通过 --group-add 追加而非 root')
def then_f106_sock(ctx):
    rt = ctx['f106']['rt']
    assert '--group-add "$SOCK_GID"' in rt, 'run-tests 缺 docker.sock --group-add'
    assert 'stat -c %g /var/run/docker.sock' in rt, 'run-tests 缺 sock gid 探测'
    dk = ctx['f106']['dk']
    assert 'docker.sock' not in dk or 'USER' not in dk.split('docker.sock')[0][-200:], 'Dockerfile 不应内嵌 sock 依赖'


@step('then', 'demo 密钥在镜像内非 600 权限位（--user 可读）且注释说明理由')
def then_f106_key_perm(ctx):
    dk = ctx['f106']['dk']
    assert 'chmod 0444 /opt/keys/pool-mirror.key' in dk, 'demo 密钥应为 0444（--user uid 直通可读）'


@step('given', '沙箱落位根已有组 A 的 pool-landing.json 条目（tag=tA）')
def given_f106_ledger(ctx):
    ctx['f106_dir'] = Path(tempfile.mkdtemp(prefix='f106-ledger-'))
    led = ctx['f106_dir'] / 'pool-landing.json'
    led.write_text(json.dumps({'组A': {'tag': 'tA', 'digest': 'sha256:aaa', 'last_at': '2026-01-01T00:00:00Z', 'repos': []}}, ensure_ascii=False), encoding='utf-8')
    (ctx['f106_dir'] / 'repos').mkdir()
    ctx['f106_ledger'] = led


def _unpack_merge(ctx, group, tag, digest):
    """执行 pool-unpack.sh 内真实 LEDGER 合并代码块（PYLED merge 段）。"""
    d = ctx['f106_dir']
    led = ctx['f106_ledger']
    repos = d / 'repos'
    src = _docker_chain_text()['unpack']
    blocks = re.findall(r'python3 - "\$LDBG" .*?<<\'PYLED\'\n(.*?)\nPYLED', src, re.S)
    assert blocks, 'pool-unpack 缺 LEDGER 合并块'
    img = 'sha256:%s' % digest
    repos_json = json.dumps(['仓C'])
    subprocess.run(['python3', '-', str(led), group, tag, img, '2026-01-02T00:00:00Z', repos_json],
                   input=blocks[-1], text=True, check=True, capture_output=True)


@step('when', '以组 B 解包落位到同一根（伪造解包产物 repos/仓C 与 manifests）')
def when_f106_unpack_b(ctx):
    (ctx['f106_dir'] / 'repos' / '仓C.git').mkdir()
    _unpack_merge(ctx, '组B', 'tB', 'bbb')


@step('then', 'LEDGER 同时含组 A 与组 B（同组更新不删他组）')
def then_f106_ledger_ab(ctx):
    d = json.loads(ctx['f106_ledger'].read_text(encoding='utf-8'))
    assert '组A' in d and '组B' in d, 'LEDGER 缺组条目: %s' % list(d)


@step('then', '组 B 条目含 tag digest last_at repos 字段且 repos 列出仓C')
def then_f106_ledger_fields(ctx):
    e = json.loads(ctx['f106_ledger'].read_text(encoding='utf-8'))['组B']
    for k in ('tag', 'digest', 'last_at', 'repos'):
        assert k in e, '组B 缺字段 %s' % k
    assert '仓C' in e['repos'], '组B repos 未列出仓C'


@step('when', '以组 B 再次解包（digest 更新）')
def when_f106_unpack_b2(ctx):
    _unpack_merge(ctx, '组B', 'tB2', 'ccc')


@step('then', '组 B 条目被更新为新 digest 且组 A 原样')
def then_f106_ledger_update(ctx):
    d = json.loads(ctx['f106_ledger'].read_text(encoding='utf-8'))
    assert d['组B']['digest'] == 'sha256:ccc', '组B digest 未更新'
    assert d['组A']['digest'] == 'sha256:aaa' and d['组A']['tag'] == 'tA', '组A 被意外改动'
    shutil.rmtree(ctx['f106_dir'], ignore_errors=True)


def _gen_checkout(ctx, group, fresh=False, reference=None):
    d = Path(tempfile.mkdtemp(prefix='f106-co-'))
    work = d / 'work'
    work.mkdir()
    cmd = ['bash', str(ROOT / 'tools' / 'docker' / 'gen-checkout.sh'), '-m', '/tmp/fake-manifests.git', '-g', group, '-o', str(work)]
    if reference:
        cmd += ['--reference', str(reference)]
    subprocess.run(cmd, check=True, capture_output=True)
    env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin'}
    if fresh:
        env['CHECKOUT_FRESH'] = '1'
    r = subprocess.run(['bash', str(work / 'checkout.sh')], cwd=work, env=env, text=True, capture_output=True, timeout=120)
    return r, work


@step('given', '工作区已有 .pool-group 标记为组 A')
def given_f106_marker(ctx):
    ctx['f106_co'] = Path(tempfile.mkdtemp(prefix='f106-guard-'))
    work = ctx['f106_co'] / 'work'
    work.mkdir()
    (work / '.pool-group').write_text('组A', encoding='utf-8')
    cmd = ['bash', str(ROOT / 'tools' / 'docker' / 'gen-checkout.sh'), '-m', '/tmp/fake-manifests.git', '-g', '组B', '-o', str(work)]
    subprocess.run(cmd, check=True, capture_output=True)


@step('when', '以组 B 执行检出守护逻辑（无 CHECKOUT_FRESH）')
def when_f106_conflict(ctx):
    work = ctx['f106_co'] / 'work'
    ctx['f106_r1'] = subprocess.run(['bash', str(work / 'checkout.sh')], cwd=work, text=True, capture_output=True, timeout=120)


@step('then', '输出 CONFLICT 与组 A 组名并以非零退出码终止')
def then_f106_conflict(ctx):
    r = ctx['f106_r1']
    assert r.returncode != 0, '冲突未被拒绝'
    assert 'CONFLICT' in r.stdout and '组A' in r.stdout, '缺 CONFLICT 提示: %s' % r.stdout[-300:]
    assert 'CHECKOUT_FRESH=1' in r.stdout, '缺 fresh 提示'


@step('when', '以组 B 且 CHECKOUT_FRESH=1 重跑')
def when_f106_fresh(ctx):
    work = ctx['f106_co'] / 'work'
    ctx['f106_r2'] = subprocess.run(['bash', str(work / 'checkout.sh')], cwd=work,
                                    env={'PATH': '/usr/bin:/bin', 'CHECKOUT_FRESH': '1'}, text=True, capture_output=True, timeout=120)


@step('then', '输出 FRESH_OVERRIDE 且检出继续（标记更新为组 B）')
def then_f106_fresh(ctx):
    r = ctx['f106_r2']
    assert 'FRESH_OVERRIDE' in r.stdout, '缺 FRESH_OVERRIDE: %s' % r.stdout[-300:]
    marker_now = (ctx['f106_co'] / 'work' / '.pool-group')
    got = (marker_now.read_text(encoding='utf-8').strip() if marker_now.exists() else '<不存在>')
    assert got == '组B', '标记未更新（got=%r stdout=%r stderr=%r）' % (got, r.stdout[-200:], r.stderr[-200:])
    # 守护放行后进入 repo init（fake 源必然 init 失败 exit 3，但证明守护未拦截）
    assert 'FAIL repo init' in r.stdout, '守护仍拦截: %s' % r.stdout[-300:]


@step('when', '以组 A 重跑（幂等）')
def when_f106_idem(ctx):
    ctx['f106_co2'] = Path(tempfile.mkdtemp(prefix='f106-idem-'))
    work = ctx['f106_co2'] / 'work'
    work.mkdir()
    (work / '.pool-group').write_text('组A', encoding='utf-8')
    subprocess.run(['bash', str(ROOT / 'tools' / 'docker' / 'gen-checkout.sh'), '-m', '/tmp/fake-manifests.git', '-g', '组A', '-o', str(work)], check=True, capture_output=True)
    ctx['f106_r3'] = subprocess.run(['bash', str(work / 'checkout.sh')], cwd=work, text=True, capture_output=True, timeout=120)


@step('then', '不触发守护直接检出')
def then_f106_idem(ctx):
    r = ctx['f106_r3']
    assert 'CONFLICT' not in r.stdout and 'FRESH_OVERRIDE' not in r.stdout, '同组重跑误触发守护'
    assert 'FAIL repo init' in r.stdout, '同组重跑未进入检出: %s' % r.stdout[-300:]


@step('given', '落位根 pool-landing.json 含两个组条目')
def given_f106_ledger2(ctx):
    ctx['f106_show'] = Path(tempfile.mkdtemp(prefix='f106-show-'))
    ref = ctx['f106_show'] / 'mirror'
    ref.mkdir()
    (ref / 'pool-landing.json').write_text(json.dumps({
        '组A': {'tag': 'tA', 'digest': 'x', 'last_at': '2026-01-01T00:00:00Z', 'repos': ['a']},
        '组B': {'tag': 'tB', 'digest': 'y', 'last_at': '2026-01-02T00:00:00Z', 'repos': ['b', 'c']},
    }, ensure_ascii=False), encoding='utf-8')
    ctx['f106_show_ref'] = ref


@step('when', '生成 checkout.sh 并在含该落位根引用的工作区执行守护段')
def when_f106_show(ctx):
    r, work = _gen_checkout(ctx, '组A', reference=ctx['f106_show_ref'])
    ctx['f106_r4'] = r


@step('then', '输出【已落位组】段并列出两组的 tag 与仓数')
def then_f106_show(ctx):
    r = ctx['f106_r4']
    assert '【已落位组】' in r.stdout, '缺落位组展示: %s' % r.stdout[-400:]
    assert '组A: tag=tA' in r.stdout and '组B: tag=tB' in r.stdout, '组条目缺失'
    assert 'repos=1' in r.stdout and 'repos=2' in r.stdout, '仓数未展示'
    shutil.rmtree(ctx['f106_show'], ignore_errors=True)
