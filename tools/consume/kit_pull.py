"""kit_pull —— 消费侧经 registry API 拉取 kit 镜像并解包（唯一解包路径）。

kit 镜像构建自 consumer-kit.yml：`FROM scratch` + `COPY ... /kit/`（单层，层内路径 `kit/<file>`）。
本工具复用 pool_restore 的 token/manifest/blob 网络函数，把 /kit/ 内容解到目标目录。

用法：
    python3 kit_pull.py <image-ref> <dest-dir>
    # image-ref 如 ghcr.io/zeek-zhao/manifests:kit
"""
from __future__ import annotations

import hashlib
import sys
import tarfile
import tempfile
from pathlib import Path

# 分层 bootstrap：裸名 import 兼容（仓库内多目录 / kit 扁平双布局）
import sys as _bs
from pathlib import Path as _BP
_H = _BP(__file__).resolve().parent
_CH = ("common", "generate", "sync", "build", "consume")
_TR = _H.parent if (_H.name in _CH and (_H.parent / "common").is_dir()) else _H
for _d in (_TR, *[p for p in _TR.iterdir() if p.is_dir()]):
    if str(_d) not in _bs.path:
        _bs.path.insert(0, str(_d))

from pool_config import IMAGE_REPO  # noqa: E402  (D4：owner/镜像名单一来源)
from pool_restore import GHCR_BASE, ghcr_token, http_json, http_blob  # noqa: E402

_ACCEPT = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
           "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")


def _manifest(repo_path, ref, tok):
    return http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref), tok, accept=_ACCEPT)


def _resolve_manifest(image_ref):
    """解析 kit 引用 → (repo_path, ref, tok, manifest)；索引清单取唯一非 unknown 平台层。"""
    if "/" not in image_ref.rsplit(":", 1)[0]:
        _owner_repo = IMAGE_REPO.rsplit("/", 1)[0]  # ghcr.io/<owner>
        image_ref = _owner_repo + "/" + image_ref
    repo_path = image_ref.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[-1]
    ref = image_ref.rsplit(":", 1)[1]
    tok, _mode = ghcr_token(repo_path)
    man = _manifest(repo_path, ref, tok)
    if "manifests" in man:
        cand = [m for m in man["manifests"]
                if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
        if len(cand) != 1:
            raise RuntimeError("kit 镜像 index 无法唯一定位目标 manifest（%d 候选）" % len(cand))
        man = _manifest(repo_path, cand[0]["digest"], tok)
    return repo_path, ref, tok, man


def kit_digest(image_ref: str) -> str:
    """B9-4/P0-8：远程 kit 内容的稳定 digest（层 digest 列表的 sha256）。

    installer 复用本地缓存前用它比对 .kit-digest，不一致即重取——
    杜绝老 pool-tools 被静默复用（kit 缓存只查文件存在 + checksums 仅警告）。
    """
    _repo, _ref, _tok, man = _resolve_manifest(image_ref)
    layer_digests = "|".join(str(l.get("digest", "")) for l in man.get("layers", []))
    return hashlib.sha256(layer_digests.encode("utf-8")).hexdigest()


def _extract_layer(blob, dest) -> list[str]:
    """解 kit 层 tar：剥 kit/ 或 ./ 首段目录；按成员 mode 恢复权限位（B16/T-035-02）。

    权限位是消费侧硬依赖：ctd-decoder 无执行位 → installer `test -x` 失败（consumer-kit
    回拉验证 CI 全红根因之一）。手写 write_bytes 默认 644，必须显式 chmod。
    """
    out: list[str] = []
    with tarfile.open(blob) as tf:
        for m in tf.getmembers():
            parts = Path(m.name).parts
            if len(parts) < 2 or parts[0] not in ("kit", "."):
                continue
            rel = Path(*parts[1:])
            if not rel.name:
                continue
            src = tf.extractfile(m)
            if src is None:  # 目录项
                continue
            target = Path(dest) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src.read())
            target.chmod(m.mode & 0o777)
            out.append(str(rel))
    return out


def pull_kit(image_ref: str, dest: str | Path) -> list[str]:
    """从 kit 镜像解包 /kit/ 内容到 dest，返回解出的文件名列表。"""
    if "/" not in image_ref.rsplit(":", 1)[0]:
        # D4：短名补全走 IMAGE_REPO 的 owner 前缀，不再写死 ghcr.io/zeek-zhao/
        _owner_repo = IMAGE_REPO.rsplit("/", 1)[0]  # ghcr.io/<owner>
        image_ref = _owner_repo + "/" + image_ref
    # T1：去掉 registry host 前缀，repo_path 必须是 owner/manifests（registry API scope 不含 host）
    repo_path = image_ref.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[-1]
    ref = image_ref.rsplit(":", 1)[1]

    tok, _mode = ghcr_token(repo_path)
    man = _manifest(repo_path, ref, tok)
    # buildx attestation index → 取非 unknown 平台唯一条目
    if "manifests" in man:
        cand = [m for m in man["manifests"]
                if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
        if len(cand) != 1:
            raise RuntimeError("kit 镜像 index 无法唯一定位目标 manifest（%d 候选）" % len(cand))
        man = _manifest(repo_path, cand[0]["digest"], tok)

    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    out: list[str] = []
    layers = man.get("layers", [])
    with tempfile.TemporaryDirectory(prefix="kit-pull-") as td:
        # B3.4：并发下载 blob（最多 4 并发，带进度提示）；http_blob 已支持断点续传。
        def _fetch(i_layer):
            i, layer = i_layer
            blob = Path(td) / ("layer%d.tar" % i)
            http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]), tok, blob)
            print("kit 层 %d/%d 下载完成" % (i + 1, len(layers)), flush=True)
            return i, layer, blob

        from concurrent.futures import ThreadPoolExecutor
        jobs = min(4, max(1, len(layers)))
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            fetched = sorted(ex.map(_fetch, enumerate(layers)), key=lambda x: x[0])

        for i, layer, blob in fetched:
            # T1/Q5/C1：digest 预校验——比对 OCI layer 声明的 sha256，损坏即拒收
            # （防镜像站缓存污染 / 传输截断把坏层解进 kit）；格式 sha256:<hex>。
            # C1：http_blob 已分块写盘，这里再分块读算 hash，全链不定长驻留内存（禁 read_bytes 整层）。
            declared = str(layer.get("digest", "")).split(":", 1)[-1]
            h = hashlib.sha256()
            with open(blob, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            actual = h.hexdigest()
            if declared and actual != declared:
                raise RuntimeError("kit 层 %d digest 校验失败（声明 %s / 实际 %s）" % (i, declared[:16], actual[:16]))
            out.extend(_extract_layer(blob, dest))
    # 2026-12-11：:kit 曾被 runnable 全量镜像（FROM testenv，路径 /opt/pool-tools/…）
    # 覆盖，解出 0 文件却报 KIT_PULL_OK → 菜单空转。空解包必须显式失败。
    if not out:
        raise RuntimeError(
            "kit 解包得到 0 文件（镜像不含 kit/ 顶层内容——疑似 :kit 被非 bootstrap 布局覆盖）；"
            "请核对 manifests:kit 应由 consumer-kit.yml（FROM scratch）产出")
    return out


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    # B9-4/P0-8：`--digest <ref>` 仅打印远程 kit digest（供 installer 比对缓存版本）。
    if len(argv) == 2 and argv[0] == "--digest":
        try:
            print(kit_digest(argv[1]))
            return 0
        except Exception as exc:
            print("kit digest 获取失败：%s: %s" % (type(exc).__name__, exc), file=sys.stderr)
            return 1
    if len(argv) != 2:
        print("用法: python3 kit_pull.py <image-ref> <dest-dir> | --digest <image-ref>", file=sys.stderr)
        return 2
    try:
        files = pull_kit(argv[0], argv[1])
    except Exception as exc:
        print("kit 拉取失败：%s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    print("KIT_PULL_OK: 解出 %d 文件 -> %s" % (len(files), argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
