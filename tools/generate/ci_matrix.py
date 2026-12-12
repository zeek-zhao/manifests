import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = _ROOT
def _yaml_groups():
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from pool_config import groups
        return groups()
    except Exception:
        return []
def _snapshot_repos(snapshot_path=None):
    snap = Path(snapshot_path) if snapshot_path else (ROOT / "config" / "data" / "manifests-excel-snapshot.json")
    try:
        return json.loads(Path(snap).read_text(encoding="utf-8")).get("repositories", [])
    except Exception:
        return []
def _snapshot_images(snapshot_path=None):
    imgs = sorted({str(r.get("image") or "").strip() for r in _snapshot_repos(snapshot_path)
                   if str(r.get("image") or "").strip()})
    return imgs
def _snapshot_image_enc(snapshot_path=None):
    out = {}
    for r in _snapshot_repos(snapshot_path):
        im = str(r.get("image") or "").strip()
        if im:
            out[im] = out.get(im, False) or str(r.get("仓库属性", "")).strip() == "private"
    return out
def parse_groups(text):
    return [
        g.strip()
        for line in text.splitlines()
        for g in line.split("#", 1)[0].strip().split(",")
        if g.strip()
    ]
def plan(groups_env, tag_env):
    env_images = (groups_env or "").strip()
    if env_images:
        images = env_images
    else:
        imgs = _snapshot_images()
        images = ",".join(imgs) if imgs else "other"
    tag = (tag_env or "").strip() or datetime.now(timezone.utc).strftime("%Y%m%d")
    return {"image": parse_groups(images)}, tag
def verify_groups(snapshot_path=None):
    groups = _yaml_groups()
    snap = Path(snapshot_path) if snapshot_path else (ROOT / "config" / "data" / "manifests-excel-snapshot.json")
    data = json.loads(Path(snap).read_text(encoding="utf-8"))
    counts = {g: 0 for g in groups}
    for r in data.get("repositories", []):
        hit = set()
        img = str(r.get("image") or "").strip()
        if img in counts:
            hit.add(img)
        gs = r.get("groups") or []
        if isinstance(gs, str):
            gs = [x.strip() for x in gs.split(",") if x.strip()]
        for g in gs:
            if g in counts:
                hit.add(g)
        for g in hit:
            counts[g] += 1
    empty = [g for g, n in counts.items() if n == 0]
    return counts, empty
def _tag_to_image(tag):
    import re
    t = str(tag or "").strip()
    if not t:
        return ""
    t = re.sub(r"-ci(?:[0-9a-f]{7}|\d+)-\d+$", "", t)  # B16 ci<sha7>-<runid> 与 e2e 贯通回填 ci<run6>-<日期>（F-76）
    t = re.sub(r"-meta-\d{8}-\d{4}$", "", t)  # v2 分钟级 meta tag
    t = re.sub(r"-\d{8}-\d{4}$", "", t)       # v2 分钟级 tag
    t = re.sub(r"-meta-\d{8}$", "", t)
    t = re.sub(r"-\d{8}$", "", t)
    t = re.sub(r"-meta$", "", t)
    return t.strip("-")
def _retired_set(extra=None):
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from pool_config import retired_images
        base = retired_images()
    except Exception:
        base = ["smoke"]
    return set(str(x) for x in base) | set(str(x) for x in (extra or []) if str(x).strip())
def _classify_images(published_csv, allow_retired=None):
    matrix = set(_snapshot_images())
    retired = _retired_set(allow_retired)
    non_bucket = {"kit", "testenv"}
    tags = [t.strip() for t in (published_csv or "").split(",") if t.strip()]
    tagset = set(tags)
    seen_images = set()
    for t in tags:
        im = _tag_to_image(t)
        if im:
            seen_images.add(im)
    published, pending, drift = [], [], []
    for image in sorted(matrix):
        meta = image + "-meta"
        related = [t for t in tagset if t == image or t.startswith(image + "-")]
        if not related:
            pending.append(image)  # 零 tag → 首次发布场景，放行
            continue
        base_ok = image in tagset or any(
            t.startswith(image + "-") and t != meta and not t.startswith(meta + "-")
            and len(t) == len(image) + 9 and t[len(image) + 1:].isdigit() for t in tagset)
        if image in tagset:
            base_ok = True
        if base_ok:
            published.append(image)
        else:
            drift.append(image)  # 有 tag 却无主 tag（只剩 meta 或异常）→ 漂移
    outside = sorted(im for im in seen_images
                     if im and im not in non_bucket and im not in matrix and im not in retired)
    drift = sorted(set(drift) | set(outside))
    return published, pending, drift
def verify_images(published_csv=None, allow_retired=None):
    return _classify_images(published_csv, allow_retired=allow_retired)
def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "plan":
        env_images = os.environ.get("IMAGES") or os.environ.get("GROUPS")
        matrix, tag = plan(env_images, os.environ.get("TAG_IN"))
        print("matrix=" + json.dumps(matrix, ensure_ascii=False))
        print("tag=" + tag)
        return 0
    if cmd == "verify-groups":
        counts, empty = verify_groups()
        print("GROUPS_REPO_COUNTS=" + json.dumps(counts, ensure_ascii=False))
        if empty:
            print("GROUPS_EMPTY=" + ",".join(empty), file=sys.stderr)
            print("校验失败：以下组在快照中零仓、将从不产出（D3 兜底）: %s" % ",".join(empty), file=sys.stderr)
            return 3
        print("GROUPS_VERIFY_OK：%d 组均登记有仓" % len(counts))
        return 0
    if cmd == "verify-images":
        allow = [x.strip() for x in os.environ.get("ALLOW_RETIRED", "").split(",") if x.strip()]
        pub, pending, drift = verify_images(os.environ.get("PUBLISHED_GROUPS"), allow_retired=allow)
        print("IMAGES_PUBLISHED=" + ",".join(pub))
        print("IMAGES_PENDING=" + ",".join(pending))
        print("IMAGES_DRIFT=" + ",".join(drift))
        if drift:
            all_tags = [t.strip() for t in (os.environ.get("PUBLISHED_GROUPS") or "").split(",") if t.strip()]
            drift_tags = [t for t in all_tags if _tag_to_image(t) in drift]
            print("IMAGES_MISSING=" + ",".join(drift), file=sys.stderr)  # 兼容旧日志字段名
            print("IMAGES_DRIFT_TAGS=" + ",".join(drift_tags), file=sys.stderr)
            print("校验失败：发布漂移（矩阵外镜像名或有 tag 却缺主 tag）: %s" % ",".join(drift), file=sys.stderr)
            print("  对应 tag: %s" % (", ".join(drift_tags) or "(无)"), file=sys.stderr)
            return 4
        print("IMAGES_VERIFY_OK：%d 已发布 / %d 首次待发布(PENDING 放行) / 0 漂移"
              % (len(pub), len(pending)))
        return 0
    if cmd == "verify-postpush":
        tag_file = os.environ.get("PUBLISHED_TAGS_FILE", "")
        if tag_file and Path(tag_file).is_file():
            tags = [l.strip() for l in Path(tag_file).read_text(encoding="utf-8").splitlines() if l.strip()]
        else:
            tags = [t.strip() for t in os.environ.get("PUBLISHED_TAGS", "").split(",") if t.strip()]
        tagset = set(tags)
        imgs = _snapshot_images()
        only = [t.strip() for t in os.environ.get("IMAGES", "").split(",") if t.strip()]
        if only:
            imgs = [i for i in imgs if i in only]
        enc_map = _snapshot_image_enc()
        missing_base, missing_meta = [], []
        for image in imgs:
            meta = image + "-meta"
            base_ok = image in tagset or any(
                t.startswith(image + "-") and not t.startswith(meta + "-") and t != meta for t in tagset)
            meta_required = bool(enc_map.get(image, False))
            meta_ok = (not meta_required) or (meta in tagset or any(t.startswith(meta + "-") for t in tagset))
            if not base_ok:
                missing_base.append(image)
            if not meta_ok:
                missing_meta.append(image)
        print("POSTPUSH_IMAGES=%d" % len(imgs))
        print("POSTPUSH_TAGS=%d" % len(tagset))
        print("POSTPUSH_ENCRYPTED=%s" % ",".join(i for i in imgs if enc_map.get(i)))
        if missing_base or missing_meta:
            if missing_base:
                print("POSTPUSH_MISSING_BASE=" + ",".join(missing_base), file=sys.stderr)
            if missing_meta:
                print("POSTPUSH_MISSING_META=" + ",".join(missing_meta), file=sys.stderr)
            print("回拉校验失败：推送后 ghcr 缺 base/meta tag（B10-4 任一缺失 CI 红）", file=sys.stderr)
            return 6
        print("POSTPUSH_VERIFY_OK：%d 镜像 base 齐全，加密桶 meta 齐全" % len(imgs))
        return 0
    print("用法: ci_matrix.py plan | verify-groups | verify-images | verify-postpush", file=sys.stderr)
    return 2
if __name__ == "__main__":
    raise SystemExit(main())
