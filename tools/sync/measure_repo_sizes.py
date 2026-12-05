#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""measure_repo_sizes.py — §1：真实仓库体积测量工具（不依赖单一 GitHub API）。

背景：GitHub API 对匿名 IP 限流（403）、gitee/gitlab 反爬、私有仓要求鉴权，
单一 API 无法覆盖全部仓。本工具提供三级测量：

  1) measured：GitHub API size>0（有 token 时）或 clone --bare 后 du -sm 实测 >0；
  2) estimated：API size=0 但 git ls-remote 可达（微型仓，按 1MB 计，size_source=api-zero）；
  3) deferred：ls-remote 要求鉴权/反爬/超时（仓库存在但测不到），
     size_source=deferred + size_reason，构建期 fetch 后用 du -sm 回填。

用法：
  python3 tools/sync/measure_repo_sizes.py --excel config/data/manifests.xlsx [--writeback]
  python3 tools/sync/measure_repo_sizes.py --excel <xlsx> --repo owner/name.git  # 单仓复核
  python3 tools/sync/measure_repo_sizes.py --check                              # 仅自检逻辑

--writeback 把 measured MB 与 size_source 写回 Excel（仓库大小(MB)/size_source/size_reason）；
不写回时只打印测量结果（dry-run 语义）。绝不编造体积：测不到一律 deferred，不写假数值。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

API = "https://api.github.com/repos/{platform}/{full}"
REMOTE = {
    "github": "https://github.com/{full}.git",
    "gitee": "https://gitee.com/{full}.git",
    "gitlab": "https://gitlab.com/{full}.git",
    "yoctoproject": "https://git.yoctoproject.org/{full}.git",
}


def api_size(full: str, platform: str, token: str = "") -> int | None:
    """GitHub API size（KB）；非 GitHub/失败返回 None。"""
    if platform != "github":
        return None
    url = API.format(platform="github", full=full)
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "manifests-size",
    })
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
        return int(data.get("size") or 0)
    except Exception:
        return None


def ls_remote_ok(full: str, platform: str) -> bool:
    """git ls-remote 存在性探测（匿名可达=True；鉴权/反爬/404=False）。"""
    url = REMOTE.get(platform, REMOTE["github"]).format(full=full)
    try:
        r = subprocess.run(["git", "ls-remote", "--exit-code", url, "HEAD"],
                           capture_output=True, timeout=25)
        return r.returncode == 0
    except Exception:
        return False


def clone_bare_mb(full: str, platform: str) -> float | None:
    """clone --bare + du -sm 实测体积（MB）；失败返回 None。绝不浅克隆（D8）。"""
    url = REMOTE.get(platform, REMOTE["github"]).format(full=full)
    with tempfile.TemporaryDirectory(prefix="measure-size-") as td:
        dest = os.path.join(td, "repo.git")
        try:
            r = subprocess.run(["git", "clone", "--bare", "-q", url, dest],
                               capture_output=True, timeout=300)
            if r.returncode != 0:
                return None
        except Exception:
            return None
        out = subprocess.run(["du", "-sm", dest], capture_output=True, text=True)
        try:
            return float(out.stdout.split()[0])
        except (ValueError, IndexError):
            return None


def measure_one(name: str, platform: str, token: str = "") -> dict:
    """单仓三级测量 → {mb, size_source(size_source), size_reason}。"""
    full = name[:-4] if str(name).endswith(".git") else name
    api_kb = api_size(full, platform, token)
    if api_kb and api_kb > 0:
        return {"mb": round(api_kb / 1024, 1), "size_source": "measured", "size_reason": ""}
    # API=0 或不可达 → ls-remote 探活
    if ls_remote_ok(full, platform):
        mb = clone_bare_mb(full, platform)
        if mb and mb > 0:
            return {"mb": round(mb, 1), "size_source": "measured", "size_reason": "clone --bare du -sm"}
        if api_kb == 0:
            return {"mb": 1, "size_source": "api-zero", "size_reason": "API size=0 微型仓（ls-remote 可达）"}
        return {"mb": 0, "size_source": "deferred", "size_reason": "ls-remote 可达但 clone 实测失败"}
    return {"mb": 0, "size_source": "deferred",
            "size_reason": "ls-remote 不可达（私有需鉴权/反爬/超时）；构建期 fetch 后 du 回填"}


def _self_check() -> int:
    """离线自检：验证三级判定分支（不打网络）。"""
    import unittest.mock as mock
    with mock.patch.object(sys.modules[__name__], "api_size", return_value=2048):
        assert measure_one("o/a.git", "github") == {"mb": 2.0, "size_source": "measured", "size_reason": ""}
    with mock.patch.object(sys.modules[__name__], "api_size", return_value=0), \
         mock.patch.object(sys.modules[__name__], "ls_remote_ok", return_value=True), \
         mock.patch.object(sys.modules[__name__], "clone_bare_mb", return_value=None):
        assert measure_one("o/m.git", "github")["size_source"] == "api-zero"
    with mock.patch.object(sys.modules[__name__], "api_size", return_value=None), \
         mock.patch.object(sys.modules[__name__], "ls_remote_ok", return_value=False):
        assert measure_one("o/p.git", "github")["size_source"] == "deferred"
    print("measure_repo_sizes self-check OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--excel", type=Path, help="工作簿路径（repos sheet）")
    ap.add_argument("--repo", help="仅测量该仓 owner/name.git")
    ap.add_argument("--token", default=os.environ.get("GH_TOKEN", os.environ.get("GITHUB_TOKEN", "")),
                    help="GitHub token（默认读 GH_TOKEN/GITHUB_TOKEN）")
    ap.add_argument("--jobs", type=int, default=4, help="并发测量数（默认 4）")
    ap.add_argument("--writeback", action="store_true", help="把结果写回 Excel")
    ap.add_argument("--check", action="store_true", help="离线自检三级判定（不打网络）")
    args = ap.parse_args(argv)

    if args.check:
        return _self_check()
    if args.repo:
        print(json.dumps(measure_one(args.repo, "github", args.token), ensure_ascii=False))
        return 0
    if not args.excel:
        ap.error("需要 --excel / --repo / --check 之一")

    from openpyxl import load_workbook
    wb = load_workbook(args.excel)
    ws = wb["repos"]
    hdr = {str(ws.cell(row=1, column=c).value or "").strip(): c for c in range(1, ws.max_column + 1)}
    for col in ("仓库大小(MB)", "size_source", "size_reason"):
        if col not in hdr:
            ap.error(f"repos 表缺列 {col}（请先 --writeback generator 补列）")

    rows = []
    for r in range(3, ws.max_row + 1):
        name = str(ws.cell(row=r, column=hdr["name"]).value or "").strip()
        if not name or name == "合计":
            if name == "合计":
                break
            continue
        platform = str(ws.cell(row=r, column=hdr["platform"]).value or "").strip()
        rows.append((r, name, platform))

    results: dict[int, dict] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futures = {ex.submit(measure_one, name, platform, args.token): (r, name)
                   for r, name, platform in rows}
        for fut in as_completed(futures):
            r, name = futures[fut]
            try:
                results[r] = fut.result()
            except Exception as exc:
                results[r] = {"mb": 0, "size_source": "deferred", "size_reason": str(exc)[:80]}

    counts: dict[str, int] = {}
    for r in sorted(results):
        res = results[r]
        counts[res["size_source"]] = counts.get(res["size_source"], 0) + 1
        name = next(n for rr, n, _ in rows if rr == r)
        print("%s -> %s MB [%s] %s" % (name, res["mb"], res["size_source"], res["size_reason"]))
        if args.writeback:
            ws.cell(row=r, column=hdr["仓库大小(MB)"],
                    value=res["mb"] if res["mb"] > 0 else None)
            ws.cell(row=r, column=hdr["size_source"], value=res["size_source"])
            ws.cell(row=r, column=hdr["size_reason"], value=res["size_reason"])
    print("汇总:", json.dumps(counts, ensure_ascii=False))
    if args.writeback:
        wb.save(args.excel)
        print("已写回", args.excel)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
