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
    """config.yaml(lists.groups) 为唯一权威清单源；失败回退空（由调用方回退 app）。"""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from pool_config import groups
        return groups()
    except Exception:
        return []


def parse_groups(text):
    """组文本解析：按行、按逗号，# 注释段忽略，空段丢弃。"""
    return [
        g.strip()
        for line in text.splitlines()
        for g in line.split("#", 1)[0].strip().split(",")
        if g.strip()
    ]


def plan(groups_env, tag_env):
    env_groups = (groups_env or "").strip()
    if env_groups:
        groups = env_groups
    else:
        # 唯一权威源：config.yaml(lists.groups)；无 env 且无 YAML 时回退 app
        ygroups = _yaml_groups()
        groups = ",".join(ygroups) if ygroups else "app"
    tag = (tag_env or "").strip() or datetime.now(timezone.utc).strftime("%Y%m%d")
    return {"group": parse_groups(groups)}, tag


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
    """O6 校验兜底：每组须「有镜像」或「显式 unpublished」。

    published_csv: 线上已发布组（逗号分隔；由 CI 从 registry tags/list 产出后经
    PUBLISHED_GROUPS env 传入）。本地无网络时可省略——此时只校验声明完整性。
    返回 (已发布, 已知待发布, 意外缺失) 三组列表。
    """
    groups = _yaml_groups()
    try:
        import yaml
        cfg = yaml.safe_load((ROOT / "config" / "config.yaml").read_text(encoding="utf-8")) or {}
        unpublished = set(cfg.get("lists", {}).get("unpublished_groups") or [])
    except Exception:
        unpublished = set()
    published = {g.strip() for g in (published_csv or "").split(",") if g.strip()}
    known_unpub = sorted(set(groups) & unpublished)
    missing = sorted(set(groups) - published - unpublished)
    return sorted(published & set(groups)), known_unpub, missing


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "plan":
        matrix, tag = plan(os.environ.get("GROUPS"), os.environ.get("TAG_IN"))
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
            print("校验失败：以下组既无镜像、也未显式声明 unpublished（O6 兜底）: %s" % ",".join(missing), file=sys.stderr)
            return 4
        print("IMAGES_VERIFY_OK：%d 组已发布 / %d 组已知待发布，无意外缺失" % (len(pub), len(unpub)))
        return 0
    print("用法: ci_matrix.py plan | verify-groups | verify-images", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
