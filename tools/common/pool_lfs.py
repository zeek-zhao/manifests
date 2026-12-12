# -*- coding: utf-8 -*-
"""pool_lfs —— LFS 双层池辅助（DSN-20261129-001）。"""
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
import re

def parse_whitelist(lines):
    if isinstance(lines, str):
        lines = lines.splitlines()
    out = []
    for ln in lines:
        ln = str(ln).strip()
        if not ln or ln.startswith("#"):
            continue
        g, _, p = ln.partition(":")
        if g and p:
            out.append({"group": g.strip(), "path": p.strip()})
    return out

def objects_manifest(ls_files_output):
    out = []
    for ln in ls_files_output.strip().splitlines():
        m = re.match(r"^([0-9a-f]{64})\s+([*-])\s+(\d+)\s+(.+)$", ln.strip())
        if m and m.group(2) == "*":
            out.append({"oid": m.group(1), "size": int(m.group(3)), "path": m.group(4).strip()})
    return out

def verify(manifest, restored):
    missing = [e["path"] for e in manifest if e["path"] not in restored]
    bad = [e["path"] for e in manifest
           if e["path"] in restored and restored[e["path"]] != e["oid"]]
    return {"ok": not missing and not bad, "missing": missing, "mismatch": bad,
            "total": len(manifest)}
