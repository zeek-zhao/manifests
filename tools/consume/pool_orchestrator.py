#!/usr/bin/env python3
"""pool_orchestrator.py — B4 编排层：业务逻辑三段 plan → apply → verify。

pool-installer.sh 降为启动器（bootstrap + 参数透传），交互/计划/执行逻辑下沉到本模块：

  plan(selection, ...)  计划阶段**零下载**：输出组数/仓数/所需镜像/体积/是否需私钥/落位目录；
                        一次判定是否需私钥，杜绝逐组重复弹窗（B4.2/E2）。
  apply(plan, executor) 执行：通过注入的 executor 回调逐镜像落位（零 IO 可测，真实 executor
                        由 installer 提供，调用 pool_mirror/pool_restore）。
  verify(plan, landed)  校验：已落位 origin 集合是否覆盖计划集合，打印缺漏。

stdin EOF 友好（B4.3）：交互入口由 installer 处理（read || exit 0），本模块不直接读 stdin。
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
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional


def _origin(repo: Dict) -> str:
    """B0 主键：origin（owner/repo.git），退 name（快照当前无独立 origin 列）。"""
    return str(repo.get("origin") or repo.get("name") or "").strip()


def _size_mb(repo: Dict) -> float:
    try:
        return float(repo.get("仓库大小(MB)") or 0)
    except (TypeError, ValueError):
        return 0.0


def _is_private(repo: Dict) -> bool:
    """D3：私有仓进 private 镜像；需私钥判定兼容『仓库属性=private』与『image=private』。"""
    return str(repo.get("仓库属性") or "").strip() == "private" or str(repo.get("image") or "").strip() == "private"


def plan(selection: Iterable[str], repositories: List[Dict],
         image_route: Optional[Dict[str, str]] = None,
         landing_root: str = "mirror") -> Dict:
    """B4.2：计划阶段零下载。

    selection: 所选组名（如 ["robot","vue"]）。
    repositories: 快照 repositories（含 groups/image/仓库属性/origin 或 name/仓库大小(MB)）。
    image_route: {origin: image}（B3.2 路由）；缺省按仓库的 image 字段。
    返回计划 dict：groups/repos/images/volume_mb/need_key/landing_root/origins。
    """
    sel = set(g.strip() for g in (selection or []) if str(g).strip())
    selected = [r for r in repositories if sel & set(r.get("groups") or [])]
    origins = [_origin(r) for r in selected]
    route = image_route or {}
    images: Dict[str, List[str]] = defaultdict(list)
    volume: Dict[str, float] = defaultdict(float)
    need_key = False
    for r in selected:
        origin = _origin(r)
        image = route.get(origin) or str(r.get("image") or "other") or "other"
        images[image].append(origin)
        volume[image] += _size_mb(r)
        if _is_private(r):
            need_key = True  # 私钥一次判定（E2：key 只问一次）
    return {
        "groups": sorted(sel),
        "repo_count": len(selected),
        "origins": sorted(set(origins)),
        "images": {k: sorted(set(v)) for k, v in sorted(images.items())},
        "image_count": len(images),
        "volume_mb": {k: round(v, 1) for k, v in sorted(volume.items())},
        "total_volume_mb": round(sum(volume.values()), 1),
        "need_key": need_key,
        "landing_root": str(landing_root),
    }


def plan_from_snapshot(groups: Iterable[str], snapshot_path: str,
                       landing_root: str = "mirror") -> Dict:
    """从快照 JSON 生成计划（installer --dry-run 调用，零网络零下载）。"""
    data = json_load(snapshot_path)
    return plan(groups, data.get("repositories", []), landing_root=landing_root)


def json_load(path: str) -> Dict:
    import json
    return json.loads(Path(path).read_text(encoding="utf-8"))


def render_plan_text(plan_data: Dict) -> str:
    """把计划渲染成人类可读文本——B4.2 计划阶段输出的字段都在这里。"""
    lines = [
        "== 还原计划（零下载）==",
        "选中组数: %d" % len(plan_data.get("groups", [])),
        "组: %s" % (", ".join(plan_data.get("groups", [])) or "(无)"),
        "仓库数: %d" % plan_data.get("repo_count", 0),
        "所需镜像(%d): %s" % (plan_data.get("image_count", 0),
                             ", ".join(plan_data.get("images", {}).keys()) or "(无)"),
    ]
    for image, mb in sorted(plan_data.get("volume_mb", {}).items()):
        lines.append("  - %s: %.1f MB（%d 仓）" % (
            image, mb, len(plan_data.get("images", {}).get(image, []))))
    lines.append("总体积: %.1f MB" % plan_data.get("total_volume_mb", 0))
    lines.append("是否需要私钥: %s" % ("是（含私有仓，一次询问 key）" if plan_data.get("need_key") else "否（全公开仓，无需 key）"))
    lines.append("落位目录: %s" % plan_data.get("landing_root", "mirror"))
    return "\n".join(lines)


def apply(plan_data: Dict, executor: Callable[[str, List[str], bool], None]) -> List[str]:
    """B4.1：执行阶段——逐镜像调用 executor(image, origins, need_key)。

    executor 注入（零 IO 可测）；真实 executor 由 installer 提供，调用 pool_mirror。
    need_key 作为单一标志传给 executor（由 installer 在实施前一次性取得 key），
    每个镜像只调用一次 executor，杜绝逐组重复弹窗（B4.2/E2）。
    返回已执行的镜像列表。
    """
    done = []
    need_key = bool(plan_data.get("need_key"))
    for image, origins in sorted(plan_data.get("images", {}).items()):
        executor(image, origins, need_key)
        done.append(image)
    return done


def verify(plan_data: Dict, landed_origins: Iterable[str]) -> Dict:
    """B4.1/B6：校验阶段——已落位 origin 覆盖计划集合；返回完整性报告。"""
    want = set(plan_data.get("origins", []))
    got = set(landed_origins or [])
    missing = sorted(want - got)
    return {"ok": not missing, "planned": len(want), "landed": len(got & want),
            "missing": missing}


def main(argv=None):
    import argparse
    import json
    p = argparse.ArgumentParser(description="B4 编排三段（plan 零下载 / apply / verify）")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("plan")
    pl.add_argument("--groups", default="", help="逗号分隔组名")
    pl.add_argument("--snapshot", required=True, help="快照 JSON 路径")
    pl.add_argument("--landing-root", default="mirror")
    pl.add_argument("--text", action="store_true", help="输出人类可读文本而非 JSON")

    ap = sub.add_parser("apply")
    ap.add_argument("--plan", required=True, help="计划 JSON 路径（installer 落位用）")

    vf = sub.add_parser("verify")
    vf.add_argument("--plan", required=True, help="计划 JSON 路径")
    vf.add_argument("--landed", default="", help="逗号分隔已落位 origin")

    args = p.parse_args(argv)
    if args.cmd == "plan":
        result = plan_from_snapshot(
            [g.strip() for g in args.groups.split(",") if g.strip()],
            args.snapshot, landing_root=args.landing_root)
        print(render_plan_text(result) if args.text else json.dumps(result, ensure_ascii=False, indent=2))
    elif args.cmd == "apply":
        # 真实落位由 installer 注入 executor；CLI 仅打印提示，避免误触发下载（B4.2 零下载）。
        data = json_load(args.plan)
        print("apply: %d 镜像待落位（真实执行由 pool-installer.py executor 注入完成）" % data.get("image_count", 0))
    elif args.cmd == "verify":
        data = json_load(args.plan)
        landed = [x.strip() for x in args.landed.split(",") if x.strip()]
        print(json.dumps(verify(data, landed), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
