#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bdd_steps_f99m.py — F-99m 桶缓存/更新交互/下载透明化。"""
import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from bdd_runner import step

_ROOT = Path(__file__).resolve().parents[1]
_F99M = {}


def _installer_src():
    return (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')


def _orch_src():
    return (_ROOT / 'tools' / 'consume' / 'pool_orchestrator.py').read_text(encoding='utf-8')


def _make_tar(*members):
    """members: (name, bytes) 列表 → ustar tar bytes。"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.USTAR_FORMAT) as tf:
        for (name, data) in members:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


class _FakeRegistry:
    """进程内假 registry：猴补 pool_restore 的 ghcr_token/http_json/http_blob。
    层布局：layers=[repo层(含仓 tar), 尾层(含 pools-manifest.json)]。"""

    def __init__(self, tar_bytes, repo='alpha', path='pools/g1/alpha.tar', calls=None):
        import pool_restore as pr
        self.pr = pr
        self.tar_bytes = tar_bytes
        self.calls = calls if calls is not None else []
        self.repo_layer_digest = 'sha256:' + 'a' * 64
        self.tail_digest = 'sha256:' + 'b' * 64
        sha = hashlib.sha256(tar_bytes).hexdigest()
        self.pools_man = {'format': 'git-mirror', 'group': 'g1', 'image': 'ghcr.io/x/g1:1',
                          'repos': [{'name': repo, 'path': path, 'sha256': sha, 'head': '',
                                     'layer_index': 0}]}
        self.tail_tar = _make_tar(('pools-manifest.json', json.dumps(self.pools_man).encode()))
        self.repo_layer = _make_tar((path, tar_bytes))
        self.blobs = {self.tail_digest: self.tail_tar, self.repo_layer_digest: self.repo_layer}
        self._orig = {k: getattr(pr, k) for k in ('ghcr_token', 'http_json', 'http_blob')}

    def install(self):
        def fake_token(repo_path):
            return ('tok', 'anonymous')

        man = {'schemaVersion': 2,
               'layers': [{'digest': self.repo_layer_digest, 'mediaType': 'application/vnd.oci.image.layer.v1.tar'},
                          {'digest': self.tail_digest, 'mediaType': 'application/vnd.oci.image.layer.v1.tar'}]}

        def fake_json(url, token=None, accept=None):
            self.calls.append(('json', url))
            return man

        def fake_blob(url, token, dest, resume=True, _retry=3, label=''):
            digest = url.rsplit('/', 1)[-1]
            self.calls.append(('blob', digest))
            Path(dest).write_bytes(self.blobs[digest])

        self.pr.ghcr_token = fake_token
        self.pr.http_json = fake_json
        self.pr.http_blob = fake_blob

    def restore(self):
        for (k, v) in self._orig.items():
            setattr(self.pr, k, v)

    def forbid_repo_layer(self):
        orig = self.pr.http_blob

        def strict(url, token, dest, resume=True, _retry=3, label=''):
            digest = url.rsplit('/', 1)[-1]
            if digest == self.repo_layer_digest:
                raise AssertionError('大层 blob 不应被下载（缓存应命中）：%s' % digest)
            return orig(url, token, dest, resume=resume, _retry=_retry, label=label)

        self.pr.http_blob = strict


@step('given', '构造单层组镜像夹含仓 alpha')
def given_f99m_fixture(ctx):
    ctx['work'] = Path(tempfile.mkdtemp(prefix='f99m-'))
    ctx['cache'] = str(ctx['work'] / '.bucket-cache' / 'emb-2026')
    ctx['tar_bytes'] = _make_tar(('README', b'hello f99m\n'))
    ctx['reg'] = _FakeRegistry(ctx['tar_bytes'])


def _fetch(ctx, **kw):
    reg = ctx['reg']
    reg.calls.clear()
    reg.install()
    if kw.get('forbid_repo_layer'):
        reg.forbid_repo_layer()
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            res = reg.pr.fetch_repo_tar(
                'manifests:emb-2026', None, 'alpha', work=str(ctx['work']), quiet=False,
                cache_dir=ctx['cache'], fresh=kw.get('fresh', False))
        reg.restore()
        return ((res[2], res[3]), out.getvalue() + '\n' + err.getvalue())
    finally:
        reg.restore()


@step('when', '首次 fetch_repo_tar 带缓存目录')
def when_f99m_first(ctx):
    (ctx['first'], ctx['log1']) = _fetch(ctx)


@step('then', '仓 tar 校验通过且缓存落盘 CACHE_STORE')
def then_f99m_store(ctx):
    (entry, target) = ctx['first']
    assert Path(target).read_bytes() == ctx['tar_bytes']
    sha = entry['sha256']
    cache_file = Path(ctx['cache']) / ('%s.tar' % sha[:32])
    assert cache_file.is_file(), cache_file
    assert hashlib.sha256(cache_file.read_bytes()).hexdigest() == sha
    assert 'CACHE_STORE' in ctx['log1'], ctx['log1'][-300:]
    ctx['cache_file'] = cache_file


@step('when', '二次 fetch_repo_tar 且大层 blob 禁止下载')
def when_f99m_second(ctx):
    (ctx['second'], ctx['log2']) = _fetch(ctx, forbid_repo_layer=True)


@step('then', '缓存命中 CACHE_HIT 且返回缓存 tar 零大层网络')
def then_f99m_hit(ctx):
    (entry, target) = ctx['second']
    assert 'CACHE_HIT' in ctx['log2'], ctx['log2'][-300:]
    assert Path(target).read_bytes() == ctx['tar_bytes']
    blob_calls = [c for c in ctx['reg'].calls if c[0] == 'blob' and c[1] == ctx['reg'].repo_layer_digest]
    assert not blob_calls, '大层仍被下载：%s' % blob_calls


@step('when', '篡改缓存文件后 fetch_repo_tar')
def when_f99m_corrupt(ctx):
    ctx['cache_file'].write_bytes(b'junk-not-a-repo-tar')
    (ctx['third'], ctx['log3']) = _fetch(ctx)


@step('then', '告警损坏并重新下载成功')
def then_f99m_corrupt(ctx):
    (entry, target) = ctx['third']
    assert '缓存条目损坏' in ctx['log3'], ctx['log3'][-300:]
    assert Path(target).read_bytes() == ctx['tar_bytes']


@step('when', 'fresh=True fetch_repo_tar 且已有缓存')
def when_f99m_fresh(ctx):
    (ctx['fresh'], ctx['log4']) = _fetch(ctx, fresh=True)


@step('then', '仍走网络下载且缓存更新为最新')
def then_f99m_fresh(ctx):
    (entry, target) = ctx['fresh']
    assert 'CACHE_HIT' not in ctx['log4'], 'fresh 不应读缓存'
    blob_calls = [c for c in ctx['reg'].calls if c[0] == 'blob' and c[1] == ctx['reg'].repo_layer_digest]
    assert blob_calls, 'fresh 应重新下载大层'
    assert Path(ctx['cache_file']).read_bytes() == ctx['tar_bytes']


# ---- SC-F99M-04：pool_mirror main 统计行（进程内 fake 清单/抓取） ----

def _install_mirror_fakes(ctx):
    import pool_mirror as pm_mod
    head = ctx['head']
    pools_man = {'format': 'git-mirror', 'group': 'emb-2026', 'image': 'ghcr.io/x/emb-2026:1',
                 'repos': [{'name': 'alpha', 'origin': 'a/alpha.git', 'path': 'pools/alpha.tar',
                            'sha256': 'f' * 64, 'head': head}]}

    def fake_gpm(image):
        return ('x/y', pools_man)

    def fake_fetch(image, meta, repo, key=None, decoder='ctd-decoder', work=None,
                   quiet=False, out_dir=None, fresh=False, cache_dir=None):
        return (None, None, {'name': repo, 'head': head}, str(ctx['tmp'] / 'bare.tar'))

    pm_mod._get_pools_man = fake_gpm
    pm_mod.fetch_repo_tar = fake_fetch


def _run_mirror_main(ctx):
    import pool_mirror as pm_mod
    buf = io.StringIO()
    argv = ['--image', 'manifests:emb-2026', '--mirror-root', str(ctx['mirror']), '--jobs', '1', '--yes']
    try:
        with contextlib.redirect_stdout(buf):
            pm_mod.main(argv)
        ctx['merr'] = None
    except (RuntimeError, SystemExit) as e:
        ctx['merr'] = str(e)
    ctx['mout'] = buf.getvalue()


@step('given', 'fake 池清单与 fetch 落位单仓')
def given_f99m_mirror_fake(ctx):
    import pool_mirror as pm_mod
    tmp = Path(tempfile.mkdtemp(prefix='f99m-main-'))
    ctx['tmp'] = tmp
    ctx['mirror'] = tmp / 'mirror'
    # 裸仓 tar 夹具（_materialize 需要 HEAD + ustar 头）
    work = tmp / 'w'
    subprocess.run(['git', 'init', '-q', str(work)], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(work), 'config', 'user.email', 't@t'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(work), 'config', 'user.name', 't'], check=True, capture_output=True)
    (work / 'f.txt').write_text('x', encoding='utf-8')
    subprocess.run(['git', '-C', str(work), 'add', '.'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(work), 'commit', '-q', '-m', 's'], check=True, capture_output=True)
    head = subprocess.run(['git', '-C', str(work), 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
    ctx['head'] = head
    bare = tmp / 'bare'
    subprocess.run(['git', 'clone', '--bare', '-q', str(work), str(bare)], check=True, capture_output=True)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.USTAR_FORMAT) as tf:
        for p in sorted(bare.rglob('*')):
            if p.is_file():
                tf.add(p, arcname=str(p.relative_to(bare)))
    ctx['bare_tar'] = buf.getvalue()
    (tmp / 'bare.tar').write_bytes(ctx['bare_tar'])
    _install_mirror_fakes(ctx)


@step('when', '运行 pool_mirror main 两次且第二次存在缓存目录')
def when_f99m_run_twice(ctx):
    _run_mirror_main(ctx)
    out1 = ctx['mout']
    cache_file = ctx['mirror'] / '.bucket-cache' / 'emb-2026' / ('f' * 32 + '.tar')
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_bytes(ctx['bare_tar'])
    # 第二轮：清掉落位仓目录但保留 PoolState 之外的缓存，使 cache 预检可命中
    shutil.rmtree(ctx['mirror'] / 'o', ignore_errors=True)
    st = ctx['mirror'] / '.pool-state.json'
    if st.exists():
        st.unlink()
    _install_mirror_fakes(ctx)
    _run_mirror_main(ctx)
    ctx['out_all'] = out1 + '\n' + ctx['mout']


@step('then', '输出桶缓存命中行与桶缓存体积清理说明')
def then_f99m_stats(ctx):
    out = ctx['out_all']
    assert '桶缓存命中 1 仓' in out, out[-500:]
    assert '手动清理：rm -rf' in out, out[-500:]
    assert '.bucket-cache' in out


@step('when', '检查工具源码缓存删除路径')
def when_f99m_nodes(ctx):
    _F99M['del_lines'] = []
    mirror_src = (_ROOT / 'tools' / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8')
    restore_src = (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8')
    inst_src = _installer_src()
    for src in (mirror_src, restore_src, inst_src):
        for (i, line) in enumerate(src.splitlines(), 1):
            if re.search(r'(rmtree|unlink|rm -rf)', line) and '.bucket-cache' in line:
                _F99M['del_lines'].append((i, line.strip()))


@step('then', '无任何 rmtree/unlink/rm -rf 指向 .bucket-cache')
def then_f99m_nodes(ctx):
    assert not _F99M['del_lines'], _F99M['del_lines']


@step('given', '落位根含与不含 .bucket-cache 两种 plan 数据')
def given_f99m_plan(ctx):
    tmp = Path(tempfile.mkdtemp(prefix='f99m-plan-'))
    (tmp / 'with' / '.bucket-cache').mkdir(parents=True)
    (tmp / 'with' / '.bucket-cache' / 'x.tar').write_bytes(b'y' * 4096)
    (tmp / 'without').mkdir(parents=True)
    ctx['plan_tmp'] = tmp


@step('when', '渲染 plan 文本')
def when_f99m_plan(ctx):
    import pool_orchestrator as orch
    base = {'groups': ['g'], 'repo_count': 1, 'origins': ['a/b.git'], 'images': {'g': ['a/b.git']},
            'image_count': 1, 'volume_mb': {'g': 1.0}, 'total_volume_mb': 1.0, 'need_key': False}
    ctx['p_with'] = orch.render_plan_text(dict(base, landing_root=str(ctx['plan_tmp'] / 'with')))
    ctx['p_without'] = orch.render_plan_text(dict(base, landing_root=str(ctx['plan_tmp'] / 'without')))


@step('then', '有缓存时输出桶缓存统计行且无缓存时不输出')
def then_f99m_plan(ctx):
    assert '桶缓存: 1 个' in ctx['p_with'], ctx['p_with']
    assert '手动清理' in ctx['p_with']
    assert '桶缓存:' not in ctx['p_without'], ctx['p_without']


@step('when', '检查安装器 kit 更新询问块')
def when_f99m_kit(ctx):
    _F99M['installer'] = _installer_src()


@step('then', '默认 Y 路径保留缓存版本过旧文案且 n 沿用并提示 --force')
def then_f99m_kit(ctx):
    src = _F99M['installer']
    assert '是否更新？[Y/n]' in src, '缺少更新询问'
    assert '缓存版本过旧，已更新到' in src, '默认 Y 原文案丢失（B9-4 钉住）'
    assert src.count('缓存版本过旧，已更新到') >= 2, '默认 Y 与询问 Y 两条路径都应保留原文案'
    assert '沿用本地工具包' in src and '--force 重跑' in src, 'n 路径缺沿用与 --force 提示'


@step('when', '检查 --yes 透传链')
def when_f99m_yes(ctx):
    _F99M['installer'] = _installer_src()
    _F99M['orch'] = _orch_src()


@step('then', '安装器拼接 --yes 且 orchestrator factory 透传 pool_mirror')
def then_f99m_yes(ctx):
    assert '_YESARG="--yes"' in _F99M['installer'], '安装器未拼 --yes'
    assert '${_YESARG:+"$_YESARG"}' in _F99M['installer'], 'run 命令未带 _YESARG'
    orch = _F99M['orch']
    assert "cmd += ['--yes']" in orch, 'factory 未透传 --yes'
    assert 'yes=bool(getattr(args' in orch, 'run 未传 yes 给 factory'


@step('when', '检查安装器 manifests.git fetch 块')
def when_f99m_mfetch(ctx):
    _F99M['installer'] = _installer_src()


@step('then', 'DL_START/DL_DONE 可见且失败提示镜像前缀与沿用本地数据')
def then_f99m_mfetch(ctx):
    src = _F99M['installer']
    assert 'DL_START manifests.git' in src
    assert 'DL_DONE manifests.git' in src
    assert 'GIT_URL_PREFIX' not in src, 'F-99e 钉住：installer 不得再出现 GIT_URL_PREFIX'
    assert '可配置仓库镜像前缀后重跑' in src, '失败行缺排障 hint'
    assert 'manifests 本地镜像就绪（GitHub 暂不可达，沿用本地数据）' in src, '离线沿用文案被改'


@step('given', '本地 HTTP 服务提供 3MiB blob')
def given_f99m_http(ctx):
    payload = b'z' * (3 << 20)

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ctx['srv'] = srv
    ctx['url'] = 'http://127.0.0.1:%d/v2/x/blobs/sha256:cc' % srv.server_address[1]
    ctx['payload_len'] = len(payload)


@step('when', 'http_blob 下载该 blob')
def when_f99m_http(ctx):
    import pool_restore as pr
    dest = Path(tempfile.mkdtemp(prefix='f99m-http-')) / 'blob.bin'
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf):
            pr.http_blob(ctx['url'], None, dest, label='alpha')
        ctx['http_err'] = buf.getvalue()
        ctx['http_dest'] = dest
    finally:
        ctx['srv'].shutdown()


@step('then', 'stderr 含 DL_START 与 DL_DONE 行')
def then_f99m_http(ctx):
    err = ctx['http_err']
    assert 'DL_START alpha %s' % ctx['url'] in err, err[:400]
    assert re.search(r'DL_DONE alpha（3 MiB，\d+s）', err), err[-400:]
    assert Path(ctx['http_dest']).stat().st_size == ctx['payload_len']
