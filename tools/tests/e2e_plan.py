#!/usr/bin/env python3
"""B13/§11.1-prepare：由 images（桶名）反查覆盖它们的最小组合，输出 e2e 计划 JSON。

输出：{"images":[...], "groups":[...], "repo_count":N, "total_mb":M}
判定：total_mb > 6000 直接 rc=3（runner 仅 ~14GB，quick 模式需更小）。

组反查口径：快照 repositories 中 image ∈ 目标桶的仓，其 groups 并集即覆盖这些桶的最小组集合。
（一个仓可属多组，取并集保证目标桶内每仓都被某个选中组覆盖。）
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


def build_plan(images, snapshot=None):
    """images: 桶名列表；返回计划 dict。"""
    snap = Path(snapshot) if snapshot else DEFAULT_SNAPSHOT
    data = json.loads(Path(snap).read_text(encoding="utf-8"))
    repos = data.get("repositories", [])
    targets = set(i.strip() for i in images if i and i.strip())
    if not targets:
        targets = {"esp", "other", "private"}  # 默认小样本
    selected = [r for r in repos if str(r.get("image") or "").strip() in targets]
    groups = sorted({g for r in selected for g in (r.get("groups") or [])})
    total_mb = 0.0
    for r in selected:
        v = r.get("仓库大小(MB)")
        try:
            total_mb += float(v) if v is not None else 0.0
        except (TypeError, ValueError):
            pass
    return {
        "images": sorted(targets),
        "groups": groups,
        "repo_count": len(selected),
        "total_mb": round(total_mb, 1),
        "over_budget": total_mb > MAX_MB,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="B13 e2e 计划生成")
    p.add_argument("--images", default="", help="逗号分隔桶名（默认 esp,other,private）")
    p.add_argument("--snapshot", default="")
    a = p.parse_args(argv)
    images = [x.strip() for x in a.images.split(",") if x.strip()]
    plan = build_plan(images, a.snapshot)
    print(json.dumps(plan, ensure_ascii=False))
    return 3 if plan["over_budget"] else 0


if __name__ == "__main__":
    sys.exit(main())
