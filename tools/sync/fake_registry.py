#!/usr/bin/env python3
"""B20/R13：L2 假 registry——离线 OCI/ghcr 最小实现（stdlib，无第三方依赖）。

用途：CI 自验「池镜像 → 拉取 → 解密/落位 → 检出」全链，不依赖 ghcr 网络与生产密钥
（红线 4：生产 jwe.key 不入 CI）。

目录布局（root）：
  <repo_path>/manifests/<tag>.json     清单（OCI manifest，含 layers[].digest/size）
  <repo_path>/blobs/<sha256:hex>       层 blob 原始字节

支持端点：
  GET  /token                            → {"token": "fake"}
  GET  /v2/                              → 200（ping）
  GET  /v2/<repo_path>/tags/list         → {"tags": [...]}
  GET  /v2/<repo_path>/manifests/<ref>   → 清单 + Docker-Content-Digest
  HEAD 同上                              → 仅头
  GET  /v2/<repo_path>/blobs/<digest>    → blob 字节（支持 Range 续传）

CLI：
  publish --root DIR --repo manifests:sample --repo-dir BARE --origin o/x.git [--head SHA]
  serve   --root DIR [--port 0]        # 打印 FAKE_REGISTRY http://127.0.0.1:<port>
"""
import argparse
import hashlib
import json
import sys
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _sha256(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _layer_blob(root, repo_path, payload):
    """写入 blob 并返回 layer 描述（digest/size）。"""
    digest = _sha256(payload)
    bdir = Path(root) / repo_path / "blobs"
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / digest.replace(":", "_")).write_bytes(payload)
    return {"mediaType": "application/vnd.oci.image.layer.v1.tar", "digest": digest,
            "size": len(payload)}


STATS = {"blobs": 0, "manifests": 0, "blob_sizes": []}


def reset_stats():
    """B20/R11 幂等证据：清零请求计数，用于断言第二次还原零 blob 请求。"""
    STATS["blobs"] = 0
    STATS["manifests"] = 0
    STATS["blob_sizes"] = []


def publish(root, image, repo_dir, origin, head=None, encrypted=False, extra_repos=None):
    """把本地裸仓打成「池镜像」写入假 registry；返回 (image, digest)。"""
    root = Path(root)
    repo_path = image.replace("https://", "").split("/", 1)[-1].rsplit(":", 1)[0]
    tag = image.rsplit(":", 1)[1]
    repo_dir = Path(repo_dir)
    if not head:
        head = (repo_dir / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref:"):
            ref = head.split(":", 1)[1].strip()
            # F-83：CI 环境 git 默认分支可能为 master，裸仓 refs/heads/<branch> 必须真实存在，
            # 否则 FileNotFoundError（假 registry 只是镜像发布器，不得假设分支名）。
            rp = repo_dir / ref
            if not rp.exists():
                for _alt in ("refs/heads/master", "refs/heads/main"):
                    if (repo_dir / _alt).exists():
                        ref = _alt
                        break
            head = (repo_dir / ref).read_text(encoding="utf-8").strip()
    import io
    # 1) 仓 tar（bare 本体，池内路径 pools/<group>/<纯名>.tar）
    inner = io.BytesIO()
    with tarfile.open(fileobj=inner, mode="w") as tf:
        # 与构建侧同口径（pool_build.py: `tar -C <bare> -cf - .`）：bare 内容在 tar 根部
        tf.add(str(repo_dir), arcname=".")
    inner_bytes = inner.getvalue()
    pure = origin.rsplit("/", 1)[-1]
    name = pure[:-4] if pure.endswith(".git") else pure  # 与构建侧同口径：name=纯名，origin 带 .git
    group = image.rsplit(":", 1)[1]
    layer1 = io.BytesIO()
    with tarfile.open(fileobj=layer1, mode="w") as tf:
        info = tarfile.TarInfo("pools/%s/%s.tar" % (group, name))
        info.size = len(inner_bytes)
        tf.addfile(info, io.BytesIO(inner_bytes))
    # 2) 清单层（pools-manifest.json）
    # 池清单条目契约（B20/R13）：name=origin（与 restore/_match_entry 的 name 单键口径一致），
    # origin 冗余保留便于排查；path=层内 tar 位置（pools/<组>/<纯名>）。
    repos = [{"name": name, "origin": origin, "path": "pools/%s/%s.tar" % (group, name),
              "sha256": hashlib.sha256(inner_bytes).hexdigest(), "head": head,
              "image": group, "encrypted": bool(encrypted)}]
    repos += list(extra_repos or [])
    # layer_index 契约（B20/R13）：条目指向承载该仓 tar 的层下标；本实现仓 tar 恒在层 0，
    # 层 1 为 pools-manifest.json 清单层。
    for _r in repos:
        _r.setdefault("layer_index", 0)
    man_bytes = json.dumps({"group": group, "image": group, "repos": repos},
                           ensure_ascii=False).encode("utf-8")
    layer2 = io.BytesIO()
    with tarfile.open(fileobj=layer2, mode="w") as tf:
        info = tarfile.TarInfo("pools-manifest.json")
        info.size = len(man_bytes)
        tf.addfile(info, io.BytesIO(man_bytes))
    layers = [_layer_blob(root, repo_path, layer1.getvalue()),
              _layer_blob(root, repo_path, layer2.getvalue())]
    man = {"schemaVersion": 2,
           "mediaType": "application/vnd.oci.image.manifest.v1+json",
           "config": {"mediaType": "application/vnd.oci.image.config.v1+json",
                      "digest": _sha256(b"{}"), "size": 2},
           "layers": layers}
    raw = json.dumps(man).encode("utf-8")
    mdir = root / repo_path / "manifests"
    mdir.mkdir(parents=True, exist_ok=True)
    (mdir / ("%s.json" % tag)).write_bytes(raw)
    (mdir / ("%s.digest" % tag)).write_text(_sha256(raw), encoding="utf-8")
    return image, _sha256(raw)


class _Handler(BaseHTTPRequestHandler):
    root = None

    def log_message(self, *a):  # 静默（CI 日志只保留断言）
        return

    def _send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if "/blobs/" in path:
            STATS["blobs"] += 1
            try:
                _rp, _dg = path[len("/v2/"):].split("/blobs/", 1)
                _f = Path(self.root) / _rp / "blobs" / _dg.replace(":", "_")
                STATS["blob_sizes"].append(_f.stat().st_size)
            except (OSError, ValueError):
                STATS["blob_sizes"].append(-1)
        elif "/manifests/" in path:
            STATS["manifests"] += 1
        root = Path(self.root)
        if path == "/token":
            return self._send(200, json.dumps({"token": "fake"}).encode(),
                              {"Content-Type": "application/json"})
        if path in ("/v2", "/v2/"):
            return self._send(200, b"{}", {"Content-Type": "application/json"})
        if not path.startswith("/v2/"):
            return self._send(404, b'{"errors":[{"code":"NOT_FOUND"}]}')
        rest = path[len("/v2/"):]
        if rest.endswith("/tags/list"):
            rp = rest[: -len("/tags/list")]
            mdir = root / rp / "manifests"
            tags = sorted(p.stem for p in mdir.glob("*.json")) if mdir.is_dir() else []
            return self._send(200, json.dumps({"tags": tags}).encode(),
                              {"Content-Type": "application/json"})
        if "/manifests/" in rest:
            rp, ref = rest.split("/manifests/", 1)
            f = root / rp / "manifests" / ("%s.json" % ref)
            dg = root / rp / "manifests" / ("%s.digest" % ref)
            if not f.is_file():
                return self._send(404, b'{"errors":[{"code":"MANIFEST_UNKNOWN"}]}')
            raw = f.read_bytes()
            return self._send(200, raw, {
                "Content-Type": "application/vnd.oci.image.manifest.v1+json",
                "Docker-Content-Digest": dg.read_text().strip() if dg.is_file() else _sha256(raw),
            })
        if "/blobs/" in rest:
            rp, digest = rest.split("/blobs/", 1)
            f = root / rp / "blobs" / digest.replace(":", "_")
            if not f.is_file():
                return self._send(404, b'{"errors":[{"code":"BLOB_UNKNOWN"}]}')
            data = f.read_bytes()
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                start = int(rng.split("=", 1)[1].split("-", 1)[0] or 0)
                body = data[start:]
                self.send_response(206)
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(data) - 1, len(data)))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
                return None
            return self._send(200, data, {"Content-Type": "application/octet-stream"})
        return self._send(404, b'{"errors":[{"code":"NOT_FOUND"}]}')


def serve(root, port=0):
    """启动假 registry，返回 (server, thread, base_url)。port=0 自动分配。"""
    handler = type("_H", (_Handler,), {"root": str(root)})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, th, "http://127.0.0.1:%d" % srv.server_address[1]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("publish")
    p.add_argument("--root", required=True)
    p.add_argument("--repo", required=True, help="镜像引用，如 manifests:sample")
    p.add_argument("--repo-dir", required=True, help="本地裸仓目录")
    p.add_argument("--origin", required=True, help="仓 origin，如 owner/x.git")
    p.add_argument("--head", default="")
    s = sub.add_parser("serve")
    s.add_argument("--root", required=True)
    s.add_argument("--port", type=int, default=0)
    args = ap.parse_args(argv)
    if args.cmd == "publish":
        img, digest = publish(args.root, args.repo, args.repo_dir, args.origin, args.head)
        print("PUBLISHED %s %s" % (img, digest))
        return 0
    srv, _th, base = serve(args.root, args.port)
    print("FAKE_REGISTRY %s" % base, flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
