#!/usr/bin/env python3
"""B13/§11.1-prepare + B14/P0-4：由 images（桶名）反查覆盖它们的最小组，再展开组所需 image 闭包。

输出：{"images":[...闭包桶...], "target_images":[...原始目标桶...], "groups":[...], "repo_count":N, "total_mb":M}
B14/P0-4 核心修复：旧版 images 只输出原始目标桶，但反查出的组横跨更多桶（esp,other,private
→ 13 组横跨 12 桶），build 只传 3 桶 → consume 预检 rc=5 必然失败。现改为：
  1) 目标桶 → 反查最小组集合；
  2) 由这些组展开"闭包桶"= 组内所有仓实际 image 集合；
  3) images 输出闭包桶（build 用闭包，consume 不再缺桶）；
  4) total_mb 按闭包仓统计（旧版只统计目标桶，磁盘预算失真）。

quick 默认：单桶 esp（2 仓 / 48MB / 1 桶），--images 自定义入口；full 由 workflow 传全量。
判定：total_mb > 6000 直接 rc=3（runner 仅 ~14GB）。
"""
# --- toolchain bootstrap ---
import sys as _bs
from pathlib import Path as _BP
_H = _BP(__file__).resolve().parent
_T = _H.parent if _H.name in ("tests", "common", "consume", "build", "generate", "sync") else _H
for _d in (_T, *[p for p in _T.iterdir() if p.is_dir()]):
    if str(_d) not in _bs.path:
        _bs.path.insert(0, str(_d))
_ROOT = _T.parent if _T.name == "tools" else _T
# --- end ---
import argparse
import json
import sys
from pathlib import Path

DEFAULT_SNAPSHOT = _ROOT / "config" / "data" / "manifests-excel-snapshot.json"
MAX_MB = 6000
DEFAULT_IMAGES = ["esp"]  # B14/P0-4：quick 默认单桶 esp（旧默认 esp,other,private 必然红）


def build_plan(images, snapshot=None, max_mb=MAX_MB):
    """images: 目标桶名列表；返回计划 dict（images=闭包桶，target_images=原始目标）。"""
    snap = Path(snapshot) if snapshot else DEFAULT_SNAPSHOT
    data = json.loads(Path(snap).read_text(encoding="utf-8"))
    repos = data.get("repositories", [])
    targets = set(i.strip() for i in images if i and i.strip()) or set(DEFAULT_IMAGES)

    # 1) 目标桶 → 反查覆盖它们的最小组集合（仓 image ∈ targets 的仓所属组并集）。
    groups = sorted({g for r in repos
                     if str(r.get("image") or "").strip() in targets
                     for g in (r.get("groups") or [])})

    # 2) 由这些组展开闭包仓 + 闭包桶（组内所有仓，不再只统计目标桶）。
    closure = [r for r in repos if any(g in (r.get("groups") or []) for g in groups)]
    closure_images = sorted({str(r.get("image") or "").strip() for r in closure
                             if str(r.get("image") or "").strip()})

    total_mb = 0.0
    for r in closure:
        v = r.get("仓库大小(MB)")
        try:
            total_mb += float(v) if v is not None else 0.0
        except (TypeError, ValueError):
            pass
    return {
        "images": closure_images or sorted(targets),   # build 用闭包桶（P0-4 核心）
        "target_images": sorted(targets),
        "groups": groups,
        "repo_count": len(closure),
        "total_mb": round(total_mb, 1),
        "over_budget": total_mb > max_mb,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="B13/B14 e2e 计划生成（输出 image 闭包）")
    p.add_argument("--images", default="", help="逗号分隔目标桶名（默认 esp；这是 --images 自定义入口）")
    p.add_argument("--snapshot", default="")
    p.add_argument("--max-mb", type=float, default=MAX_MB,
                   help="预算门禁上限 MB（默认 %d；full 模式可放宽到 runner 上限）" % MAX_MB)
    a = p.parse_args(argv)
    images = [x.strip() for x in a.images.split(",") if x.strip()]
    plan = build_plan(images, a.snapshot, max_mb=a.max_mb)
    print(json.dumps(plan, ensure_ascii=False))
    return 3 if plan["over_budget"] else 0


if __name__ == "__main__":
    sys.exit(main())
