#!/usr/bin/env python3
"""mirror_place.py - 七件事-⑦：mirror 日常使用与增量同步（幂等放置）

子命令：
  place                从还原产物（mirror-root）按子集放置到工作目录；
                       目标目录已存在则不覆盖（幂等），不存在才放置
  assert-no-overwrite  断言已存在目录未被后续放置改动（mtime 与基线一致）
  sync-upstream        工作目录内 repo forall 拉上游最新（离线则保持现状，--online-optional）
  refresh              mirror 本身增量刷新（对 restore 产物重新 pool_mirror）

用法：
  python3 tools/consume/mirror_place.py place --from RESTORE_DIR --to WORK --subset topic:demo
  python3 tools/consume/mirror_place.py assert-no-overwrite --root WORK --baseline BASE.json
"""
from __future__ import annotations

# --- toolchain layering bootstrap（与池内其他工具一致）---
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

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _snapshot(root: Path) -> dict:
    """目录/文件基线：相对路径 -> [size, mtime_ns]，用于覆盖检测。"""
    if root.is_file():
        st = root.stat()
        return {root.name: [st.st_size, st.st_mtime_ns]}
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            st = p.stat()
            out[str(p.relative_to(root))] = [st.st_size, st.st_mtime_ns]  # list：JSON 往返后仍可比
    return out


def _match_subset(name: str, subset: str) -> bool:
    """subset 形如 topic:demo / name:foo / all。这里按名称前缀匹配 topic 组目录。"""
    if subset in ("all", ""):
        return True
    kind, _, val = subset.partition(":")
    if kind == "name":
        return name == val
    if kind == "topic":
        return name.startswith(val)
    return False


def cmd_place(a: argparse.Namespace) -> int:
    src, dst = Path(a.frm).resolve(), Path(a.to).resolve()
    if not src.is_dir():
        print(f"错误：来源不存在 {src}", file=sys.stderr)
        return 2
    dst.mkdir(parents=True, exist_ok=True)
    placed, skipped = [], []
    for entry in sorted(src.iterdir()):
        if not _match_subset(entry.name, a.subset):
            continue
        target = dst / entry.name
        if target.exists():
            skipped.append(entry.name)      # 幂等规则：存在不覆盖
            continue
        if entry.is_dir():
            shutil.copytree(entry, target, symlinks=True)
        else:
            shutil.copy2(entry, target)
        placed.append(entry.name)
    print(f"place: 放置 {len(placed)} {placed}；已存在跳过(不覆盖) {len(skipped)} {skipped}")
    # 写基线供 assert-no-overwrite 使用
    baseline = {}
    for name in placed + skipped:
        d = dst / name
        if d.is_dir():
            baseline[name] = _snapshot(d)
        elif d.is_file():
            st = d.stat()
            baseline[name] = {str(d.relative_to(dst)): [st.st_size, st.st_mtime_ns]}
    Path(a.root or dst).mkdir(parents=True, exist_ok=True)
    (dst / ".mirror-place-baseline.json").write_text(
        json.dumps(baseline, ensure_ascii=False), encoding="utf-8")
    return 0


def cmd_assert(a: argparse.Namespace) -> int:
    root = Path(a.root).resolve()
    baseline_path = root / ".mirror-place-baseline.json"
    if not baseline_path.is_file():
        print("错误：无基线文件，先运行 place", file=sys.stderr)
        return 2
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    dirty = []
    for name, snap in baseline.items():
        d = root / name
        if not d.exists():
            dirty.append(name)
            continue
        if _snapshot(d) != snap:
            dirty.append(name)
    if dirty:
        print(f"FAIL 覆盖检测：被改动目录 {dirty}")
        return 1
    print(f"PASS 幂等放置：{len(baseline)} 个目录均未被覆盖")
    return 0


def cmd_sync_upstream(a: argparse.Namespace) -> int:
    root = Path(a.root).resolve()
    if not (root / ".repo").is_dir():
        print(f"错误：{root} 不是 repo 工作区（缺 .repo/）", file=sys.stderr)
        return 2
    if a.online_optional:
        # 离线容忍：mirror 化配置下网络不可达不视为失败
        rc = subprocess.run(["repo", "sync", "-c", "-j4"], cwd=root).returncode
        print(f"sync-upstream: repo sync rc={rc}（离线容忍）")
        return 0
    return subprocess.run(["repo", "sync", "-c", "-j4"], cwd=root).returncode


def cmd_refresh(a: argparse.Namespace) -> int:
    print("refresh: 请使用 pool_mirror.py --mirror-dir %s --fresh 增量刷新 mirror 本体" % a.mirror_dir)
    return subprocess.run([sys.executable, str(_HERE / "pool_mirror.py"),
                           "--mirror-dir", a.mirror_dir, "--fresh"]).returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("place")
    pl.add_argument("--from", dest="frm", required=True)
    pl.add_argument("--to", required=True)
    pl.add_argument("--subset", default="all", help="all / topic:<前缀> / name:<名>")
    pl.add_argument("--root", default=None)

    asr = sub.add_parser("assert-no-overwrite")
    asr.add_argument("--root", required=True)

    su = sub.add_parser("sync-upstream")
    su.add_argument("--root", required=True)
    su.add_argument("--online-optional", action="store_true",
                    help="离线环境网络失败不算失败")

    rf = sub.add_parser("refresh")
    rf.add_argument("--mirror-dir", required=True)

    a = ap.parse_args()
    return {"place": cmd_place, "assert-no-overwrite": cmd_assert,
            "sync-upstream": cmd_sync_upstream, "refresh": cmd_refresh}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
