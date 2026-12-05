#!/usr/bin/env python3
"""P2-7：CI 组矩阵与 tag 生成（group-pool.yml plan 步原内联 python 下沉）。

用法：GROUPS=<组列表|空> TAG_IN=<tag|空> python3 tools/ci_matrix.py plan
输出 GitHub Actions output 行：matrix={"group":[...]} / tag=YYYYMMDD
组清单唯一出处：dispatch inputs GROUPS > config/config.yaml(lists.groups) > app
"""
# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir()]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = _ROOT


def _yaml_groups():
    """config.yaml(lists.groups) 为选择单位清单（verify-groups 仍用）。"""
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
    """B2/D6：CI 矩阵改为 image 维度——image 集合由快照派生（D4：topic+other+private）。"""
    imgs = sorted({str(r.get("image") or "").strip() for r in _snapshot_repos(snapshot_path)
                   if str(r.get("image") or "").strip()})
    return imgs


def _snapshot_image_enc(snapshot_path=None):
    """B12/P0-2：{image: has_encrypted}，meta tag 仅加密桶必须（与 pool_config 同口径）。"""
    out = {}
    for r in _snapshot_repos(snapshot_path):
        im = str(r.get("image") or "").strip()
        if im:
            out[im] = out.get(im, False) or str(r.get("仓库属性", "")).strip() == "private"
    return out


def parse_groups(text):
    """组文本解析：按行、按逗号，# 注释段忽略，空段丢弃。"""
    return [
        g.strip()
        for line in text.splitlines()
        for g in line.split("#", 1)[0].strip().split(",")
        if g.strip()
    ]


def plan(groups_env, tag_env):
    """B2：输出 image 维度矩阵（D6 组与镜像解耦）。env IMAGES 可覆写，否则快照派生。

    兼容：groups_env 参数保留签名（workflow 改传 images），非空时作为 image 覆写值。
    """
    env_images = (groups_env or "").strip()
    if env_images:
        images = env_images
    else:
        imgs = _snapshot_images()
        images = ",".join(imgs) if imgs else "other"
    tag = (tag_env or "").strip() or datetime.now(timezone.utc).strftime("%Y%m%d")
    return {"image": parse_groups(images)}, tag


def verify_groups(snapshot_path=None):
    """D3 校验兜底：config.yaml lists.groups 每组在快照中须登记 ≥1 仓。

    防止「组在 CI 矩阵里、却因快照零仓从未产出」静默发生（esp/log/openharmony/
    raspberrypi/rk 历史问题）。返回 (每组建数 dict, 空组列表)。
    """
    groups = _yaml_groups()
    snap = Path(snapshot_path) if snapshot_path else (ROOT / "config" / "data" / "manifests-excel-snapshot.json")
    data = json.loads(Path(snap).read_text(encoding="utf-8"))
    counts = {g: 0 for g in groups}
    for r in data.get("repositories", []):
        gs = r.get("groups") or []
        if isinstance(gs, str):
            gs = [x.strip() for x in gs.split(",") if x.strip()]
        for g in gs:
            if g in counts:
                counts[g] += 1
    empty = [g for g, n in counts.items() if n == 0]
    return counts, empty


def verify_images(published_csv=None):
    """B2/D13：矩阵内镜像必须存在，缺失即 fail（unpublished_groups 已删除）。

    published_csv: 线上已发布镜像名（逗号分隔；CI 从 registry tags/list 产出经
    PUBLISHED_GROUPS env 传入）。矩阵 = 快照派生的 image 集合。
    返回 (已发布, 已知待发布(恒空，兼容返回签名), 意外缺失)。
    """
    matrix = set(_snapshot_images())
    published = {g.strip() for g in (published_csv or "").split(",") if g.strip()}
    known_unpub = []  # B2：unpublished_groups 删除，恒空
    missing = sorted(matrix - published)
    return sorted(published & matrix), known_unpub, missing


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "plan":
        # B2：优先 IMAGES（image 维度），兼容 GROUPS（旧 env，值语义相同=镜像列表）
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
        pub, unpub, missing = verify_images(os.environ.get("PUBLISHED_GROUPS"))
        print("IMAGES_PUBLISHED=" + ",".join(pub))
        print("IMAGES_UNPUBLISHED=" + ",".join(unpub))
        if missing:
            print("IMAGES_MISSING=" + ",".join(missing), file=sys.stderr)
            print("校验失败：矩阵内镜像缺失（B2/D13 缺失即 fail）: %s" % ",".join(missing), file=sys.stderr)
            return 4
        print("IMAGES_VERIFY_OK：%d 镜像已发布，矩阵内无缺失" % len(pub))
        return 0
    if cmd == "verify-postpush":
        # B10-4/P0：CI 全量推送后回拉校验——每个派生 image 的 base 与 -meta tag 必须真实存在。
        # 数据源必须是路由出的 image 名（快照 image 列），不是组名。
        tag_file = os.environ.get("PUBLISHED_TAGS_FILE", "")
        if tag_file and Path(tag_file).is_file():
            tags = [l.strip() for l in Path(tag_file).read_text(encoding="utf-8").splitlines() if l.strip()]
        else:
            tags = [t.strip() for t in os.environ.get("PUBLISHED_TAGS", "").split(",") if t.strip()]
        tagset = set(tags)
        imgs = _snapshot_images()
        enc_map = _snapshot_image_enc()
        missing_base, missing_meta = [], []
        for image in imgs:
            meta = image + "-meta"
            base_ok = image in tagset or any(
                t.startswith(image + "-") and not t.startswith(meta + "-") and t != meta for t in tagset)
            # B12/P0-2：meta 仅 has_encrypted=true 的桶要求；纯明文桶构建侧不产，缺 meta 不算失败。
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
