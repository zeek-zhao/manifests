#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_lfs —— LFS 双层池辅助（DSN-20261129-001）。

白名单：config/config.yaml lists.lfs_repos（行格式 组:owner/repo.git）
对象清单：git lfs ls-files --format 输出 → [{oid,size,path}]（OID 即 sha256）
对账：还原后按 OID（sha256）逐对象核对，缺失即 FAIL（不悄悄通过）。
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
import re


def parse_whitelist(lines):
    """解析白名单 → [{"group","path"}]；接受行列表或文本；# 注释行与空行跳过。"""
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
    """解析 git lfs ls-files 输出行："<oid> <标记> <size> <path>"；仅收已同步（*）对象。"""
    out = []
    for ln in ls_files_output.strip().splitlines():
        m = re.match(r"^([0-9a-f]{64})\s+([*-])\s+(\d+)\s+(.+)$", ln.strip())
        if m and m.group(2) == "*":
            out.append({"oid": m.group(1), "size": int(m.group(3)), "path": m.group(4).strip()})
    return out


def verify(manifest, restored):
    """restored: {path: sha256_of_file}；逐对象核对 OID。"""
    missing = [e["path"] for e in manifest if e["path"] not in restored]
    bad = [e["path"] for e in manifest
           if e["path"] in restored and restored[e["path"]] != e["oid"]]
    return {"ok": not missing and not bad, "missing": missing, "mismatch": bad,
            "total": len(manifest)}
