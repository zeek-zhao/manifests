#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_lfs —— LFS 双层池辅助（DSN-20261129-001）。

白名单：config/config.yaml lists.lfs_repos（行格式 组:owner/repo.git）
对象清单：git lfs ls-files --format 输出 → [{oid,size,path}]（OID 即 sha256）
对账：还原后按 OID（sha256）逐对象核对，缺失即 FAIL（不悄悄通过）。
"""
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
