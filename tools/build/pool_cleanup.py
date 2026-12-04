#!/usr/bin/env python3
"""pool_cleanup.py — ghcr 历史版本与构建后清理 CLI（TSK-034 N4：workflow 内联 python 下沉）。

子命令：
  history      packages API 历史版本清理（TSK-032 cleanup_history）；
               缺省 dry-run 只打印计划，--execute 才真删（kit 稳定 tag 保护、组日期 keep=N、stray 全删）
  after-build  单组构建后清理（TSK-032 cleanup_after_build）：组过期日期 tag prune + ghcr stray extra tag prune

示例：
  python3 tools/pool_cleanup.py history --keep 3            # dry-run
  python3 tools/pool_cleanup.py history --keep 3 --execute  # 真删
  python3 tools/pool_cleanup.py after-build --group smoke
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
import argparse
import sys

from pool_build import cleanup_after_build, cleanup_history
from pool_config import KEEP_VERSIONS  # C1：保留版本数唯一来源（config.yaml retention.keep_versions）


def main(argv=None):
    p = argparse.ArgumentParser(description="ghcr 清理 CLI（TSK-034 N4）")
    sub = p.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("history", help="packages API 历史版本清理（缺省 dry-run）")
    h.add_argument("--keep", type=int, default=KEEP_VERSIONS, help="每组保留的最近日期版本数（默认 %d）" % KEEP_VERSIONS)
    h.add_argument("--execute", action="store_true", help="真删（缺省 dry-run 只打印计划）")

    a = sub.add_parser("after-build", help="单镜像构建后清理（D6/B2：按 image 维度）")
    # B2：--image 为主；--group 兼容底层（二者语义均为 tag 前缀，默认取 config KEEP_VERSIONS）
    a.add_argument("--image", dest="group", help="镜像名（image 维度 tag 前缀）")
    a.add_argument("--group", dest="group", help=argparse.SUPPRESS)
    a.add_argument("--keep", type=int, default=KEEP_VERSIONS, help="保留的最近日期版本数（默认 %d）" % KEEP_VERSIONS)

    args = p.parse_args(argv)
    if args.cmd == "history":
        cleanup_history(keep=args.keep, dry_run=not args.execute)
    else:
        if not getattr(args, "group", None):
            p.error("after-build 必须指定 --image（或 --group）")
        cleanup_after_build(args.group, keep=args.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
