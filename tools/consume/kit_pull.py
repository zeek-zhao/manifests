from __future__ import annotations
import hashlib
import sys
import tarfile
import tempfile
from pathlib import Path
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
    _repo, _ref, _tok, man = _resolve_manifest(image_ref)
    layer_digests = "|".join(str(l.get("digest", "")) for l in man.get("layers", []))
    return hashlib.sha256(layer_digests.encode("utf-8")).hexdigest()
def _extract_layer(blob, dest) -> list[str]:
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
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    out: list[str] = []
    layers = man.get("layers", [])
    with tempfile.TemporaryDirectory(prefix="kit-pull-") as td:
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
            declared = str(layer.get("digest", "")).split(":", 1)[-1]
            h = hashlib.sha256()
            with open(blob, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            actual = h.hexdigest()
            if declared and actual != declared:
                raise RuntimeError("kit 层 %d digest 校验失败（声明 %s / 实际 %s）" % (i, declared[:16], actual[:16]))
            out.extend(_extract_layer(blob, dest))
    if not out:
        raise RuntimeError(
            "kit 解包得到 0 文件（镜像不含 kit/ 顶层内容——疑似 :kit 被非 bootstrap 布局覆盖）；"
            "请核对 manifests:kit 应由 consumer-kit.yml（FROM scratch）产出")
    return out
def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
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
