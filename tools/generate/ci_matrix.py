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
# 仓库布局下排除 kit 抽取目录 pool-tools（旧版模块会遮蔽 tools/common 权威源）
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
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
        # B18：config lists.groups = 活跃桶集合（image 维度）。private 等属性桶在
        # groups 字段中不存在，须同时按 image 列计数，否则属性桶恒判零仓组。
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
    """把 ghcr tag 归一到 image 名；非本池 tag（kit/日期孤立/meta）返回 image 或 ''。

    <image> / <image>-YYYYMMDD / <image>-meta / <image>-meta-YYYYMMDD → <image>。
    <image>-ci<sha7>-<runid>（B16/红线 7 验证产物，F-68）→ <image>。
    裸 image 名（BDD 传入）原样返回。
    """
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
    """B14/P0-2：退役镜像集合 = config.yaml(retired_images) + 调用方额外传入。"""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from pool_config import retired_images
        base = retired_images()
    except Exception:
        base = ["smoke"]
    return set(str(x) for x in base) | set(str(x) for x in (extra or []) if str(x).strip())


def _classify_images(published_csv, allow_retired=None):
    """B13/P0-3 + B14/P0-2：区分「首次引导 PENDING」与「发布漂移 DRIFT」。

    输入 register tags/list 原始 tag 全集（也兼容裸 image 名逗号串）。
    返回 (published, pending, drift)：
    - published：矩阵内主 tag（<image> 或 <image>-YYYYMMDD）已存在；
    - pending ：矩阵内一个 tag 都没有（从未发布，本次要发，放行）；
    - drift   ：矩阵外镜像名，或矩阵内有 tag 但主 tag 缺失（只剩 meta / 格式异常）。

    B14/P0-2：退役镜像（smoke 等）的遗留 tag 不再计入 drift——它们是历史下线桶，
    不是本次要构建的桶，被判"矩阵外漂移"会让 O6 永远红，other/private 永不发布。
    retired 名单从 config.yaml 派生，allow_retired 供 CLI/测试追加。
    """
    matrix = set(_snapshot_images())
    retired = _retired_set(allow_retired)
    # B16/F-63：非桶镜像白名单——合法存在但不参与桶矩阵发布校验的镜像 tag。
    # kit=消费工具链（原有硬编码），testenv=测试环境镜像（B16/MS-2 testenv.yml 推送）。
    non_bucket = {"kit", "testenv"}
    tags = [t.strip() for t in (published_csv or "").split(",") if t.strip()]
    tagset = set(tags)
    # 每个 tag 归一到 image（含矩阵外的）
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
        # 兼容裸 image 名（BDD 传入）：related 仅含 image 本身即视为 base_ok
        if image in tagset:
            base_ok = True
        if base_ok:
            published.append(image)
        else:
            drift.append(image)  # 有 tag 却无主 tag（只剩 meta 或异常）→ 漂移
    # 矩阵外镜像名（如 esp32）→ 漂移；退役白名单（smoke）遗留 tag 与非桶镜像（kit/testenv）忽略。
    outside = sorted(im for im in seen_images
                     if im and im not in non_bucket and im not in matrix and im not in retired)
    drift = sorted(set(drift) | set(outside))
    return published, pending, drift


def verify_images(published_csv=None, allow_retired=None):
    """B13/P0-3 + B14/P0-2：bootstrap 语义——零 tag=PENDING 放行，异常=DRIFT 拦截。

    兼容旧三元组返回签名：(published, pending, drift)。
    drift 非空才表示真正的发布漂移（调用方据此 rc≠0）。
    retired（退役桶）的遗留 tag 从 drift 中排除。
    """
    return _classify_images(published_csv, allow_retired=allow_retired)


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
        # B13/P0-3：三段输出——PENDING（首次引导，放行）/ DRIFT（真漂移，拦截）。
        # B14/P0-2：--allow-retired 追加退役白名单；O6 打印 drift 的具体 tag 列表（不再只打镜像名）。
        allow = [x.strip() for x in os.environ.get("ALLOW_RETIRED", "").split(",") if x.strip()]
        pub, pending, drift = verify_images(os.environ.get("PUBLISHED_GROUPS"), allow_retired=allow)
        print("IMAGES_PUBLISHED=" + ",".join(pub))
        print("IMAGES_PENDING=" + ",".join(pending))
        print("IMAGES_DRIFT=" + ",".join(drift))
        # bootstrap 开关：false（默认）只放行 PENDING，DRIFT 仍拦截；true 语义相同（PENDING 本就放行）。
        if drift:
            # B14/P0-2：把矩阵外 drift 镜像对应的具体 tag 列出来，一眼看出是不是历史遗留。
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
        # B10-4/P0：CI 全量推送后回拉校验——每个派生 image 的 base 与 -meta tag 必须真实存在。
        # 数据源必须是路由出的 image 名（快照 image 列），不是组名。
        tag_file = os.environ.get("PUBLISHED_TAGS_FILE", "")
        if tag_file and Path(tag_file).is_file():
            tags = [l.strip() for l in Path(tag_file).read_text(encoding="utf-8").splitlines() if l.strip()]
        else:
            tags = [t.strip() for t in os.environ.get("PUBLISHED_TAGS", "").split(",") if t.strip()]
        tagset = set(tags)
        imgs = _snapshot_images()
        # 骨架/分桶发布：IMAGES env 限定本轮校验范围（未设则全量矩阵）
        only = [t.strip() for t in os.environ.get("IMAGES", "").split(",") if t.strip()]
        if only:
            imgs = [i for i in imgs if i in only]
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
