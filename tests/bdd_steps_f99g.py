# F-99g GHCR 认证自适应 — BDD steps（fake registry http.server）
import io
import json
import os
import subprocess
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from bdd_runner import step

_ROOT = Path(__file__).resolve().parents[1]
_F99G = {}

BOOT_FILES = ("kit_pull.py", "pool_config.py", "pool_restore.py")
TOKEN = "f99g-test-token"


def _installer_src():
    return (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')


def _bootstrap_py():
    """提取 kit_bootstrap 内 <<'PY' heredoc 逐字面量。"""
    src = _installer_src()
    i = src.index("kit_bootstrap() {")
    j = src.index("<<'PY'", i)
    body = src[src.index('\n', j) + 1:src.index("\nPY\n", j)]
    compile(body, 'kit_bootstrap', 'exec')  # 语法自检
    return body


def _layer_targz():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tf:
        for name in BOOT_FILES:
            data = ('# %s fake\n' % name).encode('utf-8')
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


_MANIFEST = None


def _manifest_doc():
    global _MANIFEST
    if _MANIFEST is None:
        import hashlib
        blob = _layer_targz()
        _MANIFEST = {
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {"digest": "sha256:" + "0" * 64, "size": 2},
            "layers": [{"digest": "sha256:" + hashlib.sha256(blob).hexdigest(),
                        "size": len(blob),
                        "mediaType": "application/vnd.oci.image.layer.v1.tar+gzip"}],
        }
    return _MANIFEST


class _Registry:
    """可编程 fake registry：mode=anonymous200 / realm401 / realm404。"""

    def __init__(self, mode):
        self.mode = mode
        self.requests = []  # (path, has_auth, auth_value)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                auth = self.headers.get('Authorization')
                outer.requests.append((self.path, bool(auth), auth or ''))
                if self.path == '/v2/':
                    self._json({}, 200)
                    return
                if self.path.split('?', 1)[0].endswith('/token') and outer.mode in ('realm401', 'realm404'):
                    if outer.mode == 'realm404':
                        self.send_error(404)
                    else:
                        self._json({"token": TOKEN}, 200)
                    return
                if '/blobs/' in self.path:
                    body = _layer_targz()
                    self.send_response(200)
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if '/manifests/' in self.path:
                    if outer.mode == 'anonymous200':
                        self._json(_manifest_doc(), 200)
                    elif outer.mode == 'realm401':
                        if auth == 'Bearer ' + TOKEN:
                            self._json(_manifest_doc(), 200)
                        else:
                            self._unauthorized()
                    else:  # realm404：永远 401，realm 换不到 token
                        self._unauthorized()
                    return
                self.send_error(404)

            def _unauthorized(self):
                realm = outer.base + '/token'
                self.send_response(401)
                self.send_header('WWW-Authenticate',
                                 'Bearer realm="%s",service="ghcr.io",scope="repository:example/manifests:pull"' % realm)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def _json(self, obj, code):
                body = json.dumps(obj).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Docker-Content-Digest', 'sha256:' + '0' * 64)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        port = self.server.server_address[1]
        self.base = 'http://127.0.0.1:%d' % port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@step('given', r'启动 fake registry 模式 "([^"]+)"')
def _start_registry(ctx, mode):
    reg = _Registry(mode)
    _F99G['registry'] = reg
    _F99G['mode'] = mode
    _F99G['dest'] = tempfile.mkdtemp()


@step('when', r'运行 kit_bootstrap 认证流程')
def _run_bootstrap(ctx):
    reg = _F99G['registry']
    script = Path(tempfile.mkdtemp()) / 'kb.py'
    script.write_text(_bootstrap_py(), encoding='utf-8')
    env = dict(os.environ, GHCR_BASE=reg.base)
    _F99G['proc'] = subprocess.run(
        ['python3', str(script), 'ghcr.io/example/manifests:kit', _F99G['dest']],
        env=env, capture_output=True, text=True, timeout=120)


@step('then', r'bootstrap 成功且输出含 "([^"]+)"')
def _boot_ok(ctx, needle):
    p = _F99G['proc']
    assert p.returncode == 0, 'bootstrap 失败 rc=%s stderr=%s' % (p.returncode, p.stderr[-800:])
    assert needle in p.stdout, '输出缺 %r：%s' % (needle, p.stdout[-500:])


@step('then', r'bootstrap 失败且错误含 "([^"]+)"')
def _boot_fail(ctx, needle):
    p = _F99G['proc']
    assert p.returncode != 0, 'bootstrap 意外成功：%s' % p.stdout[-300:]
    assert needle in (p.stderr + p.stdout), '错误缺 %r：%s' % (needle, (p.stderr + p.stdout)[-600:])


@step('then', r'manifest 请求未携带 Authorization 头')
def _no_auth(ctx):
    reg = _F99G['registry']
    mans = [r for r in reg.requests if '/manifests/' in r[0]]
    assert mans, '无 manifest 请求'
    assert all(not r[1] for r in mans), 'manifest 请求带了 Authorization：%s' % mans


@step('then', r'manifest 请求携带 Bearer token 来自 realm')
def _with_auth(ctx):
    reg = _F99G['registry']
    mans = [r for r in reg.requests if '/manifests/' in r[0]]
    assert any(r[2] == 'Bearer ' + TOKEN for r in mans), '未见 realm token 的 Bearer 请求：%s' % mans
