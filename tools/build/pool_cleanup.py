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
# 仓库布局下排除 kit 抽取目录 pool-tools（旧版模块会遮蔽 tools/common 权威源）
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
import argparse
import sys

from pool_build import cleanup_after_build, cleanup_history
from pool_config import KEEP_VERSIONS, cred_ghcr_token  # C1：保留版本数唯一来源


def cleanup_ci_tags(keep=2, dry_run=True, token=None):
    """B13/§11.1-cleanup：只清理 e2e 临时 ci tag（^ci[0-9]{6}-\\d{8}$），保留最新 2 个。

    - 只匹配 ci 前缀 tag，主/meta/日期/meta-日期四类一起算同一「轮次」；
    - 每轮次取 ciXXXXXX 编号降序，保留最新 keep 个轮次的全部版本，其余删除；
    - 不碰 stable / 普通日期 tag / kit；
    - 缺省 dry-run，--execute 才真删；失败只 warning 不抛（不阻塞 e2e 结论）。
    """
    import re
    import urllib.error
    import urllib.request
    tok = (token or cred_ghcr_token() or "").strip()
    if not tok:
        print("::warning::ci-tags 清理跳过：GH_PAT 未设置", file=sys.stderr)
        return []
    api = "https://api.github.com"
    headers = {"Authorization": "Bearer %s" % tok, "Accept": "application/vnd.github+json"}
    ci_re = re.compile(r"^(ci[0-9]{6})-(?:.*)$")  # ciXXXXXX-日期(/meta 变体) 前缀
    versions, page = [], 1
    while True:
        req = urllib.request.Request(
            api + "/user/packages/container/manifests/versions?per_page=100&page=%d" % page,
            headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            import json as _json
            batch = _json.load(resp)
        if not batch:
            break
        versions += batch
        page += 1
    by_run = {}
    for v in versions:
        tags = ((v.get("metadata") or {}).get("container") or {}).get("tags") or []
        runs = {m.group(1) for t in tags for m in [ci_re.match(t)] if m}
        if runs:
            run = sorted(runs)[0]
            by_run.setdefault(run, []).append(v)
    runs_sorted = sorted(by_run, reverse=True)  # ciXXXXXX 字典序≈时间序
    stale_runs = set(runs_sorted[keep:])
    plan = []
    for run in sorted(stale_runs):
        for v in by_run[run]:
            tags = ((v.get("metadata") or {}).get("container") or {}).get("tags") or []
            plan.append(("%s:%s" % (run, ",".join(tags)[:60]), v["id"]))
    print("ci-tags 清理：共 %d 轮 ci*，保留最新 %d 轮，计划删除 %d 个版本%s"
          % (len(by_run), keep, len(plan), "（dry-run）" if dry_run else ""))
    if dry_run:
        return plan
    deleted = 0
    for desc, vid in plan:
        req = urllib.request.Request(api + "/user/packages/container/manifests/versions/%d" % vid,
                                     method="DELETE", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                if resp.status == 204:
                    deleted += 1
        except Exception as e:  # 清理失败只 warning，不阻塞结论
            print("::warning::ci-tags 删除失败 %s: %s" % (desc, e), file=sys.stderr)
    print("ci-tags 已删除 %d / %d" % (deleted, len(plan)))
    return plan


def cleanup_retired(dry_run=True, token=None, retired=None):
    """B14/P0-2：清理退役镜像的遗留 tag（默认 smoke 及其 meta/日期变体）。

    只删除 tag 名命中退役名单前缀的版本，绝不碰 当前桶矩阵内镜像/kit/stable。
    缺省 dry-run，--execute 才真删；失败只 warning。retired 名单从 config.yaml 派生。
    """
    import urllib.request
    from pool_config import retired_images
    names = list(retired if retired is not None else retired_images())
    tok = (token or cred_ghcr_token() or "").strip()
    if not tok:
        print("::warning::retired 清理跳过：GH_PAT 未设置", file=sys.stderr)
        return []
    api = "https://api.github.com"
    headers = {"Authorization": "Bearer %s" % tok, "Accept": "application/vnd.github+json"}
    # F-85：前缀匹配会误伤现役桶（retired 含 rk/robot 时 startswith 命中 rk-bsp/robot-auto），
    # 改为全名语义：<name>、<name>-meta、<name>[-meta]-<YYYYMMDD[-HHMM]>（v2 分钟级）。
    import re as _re
    pats = [_re.compile(_re.escape(n) + r"(?:-meta)?(?:-\d{8}(?:-\d{4})?)?$") for n in names]
    versions, page = [], 1
    while True:
        req = urllib.request.Request(
            api + "/user/packages/container/manifests/versions?per_page=100&page=%d" % page,
            headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            import json as _json
            batch = _json.load(resp)
        if not batch:
            break
        versions += batch
        page += 1
    plan = []
    for v in versions:
        tags = ((v.get("metadata") or {}).get("container") or {}).get("tags") or []
        hit = [t for t in tags if any(pp.fullmatch(t) for pp in pats)]
        if hit:
            plan.append((",".join(hit)[:60], v["id"]))
    print("retired 清理：名单=%s，命中 %d 个版本%s"
          % (",".join(names), len(plan), "（dry-run）" if dry_run else ""))
    if dry_run:
        return plan
    deleted = 0
    for desc, vid in plan:
        req = urllib.request.Request(api + "/user/packages/container/manifests/versions/%d" % vid,
                                     method="DELETE", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                if resp.status == 204:
                    deleted += 1
        except Exception as e:  # noqa: BLE001
            print("::warning::retired 删除失败 %s: %s" % (desc, e), file=sys.stderr)
    print("retired 已删除 %d / %d" % (deleted, len(plan)))
    return plan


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

    c = sub.add_parser("ci-tags", help="B13/§11：清理 e2e 临时 ci* tag（保留最新 2 轮，dry-run 默认）")
    c.add_argument("--keep", type=int, default=2, help="保留最新 ci 轮次数（默认 2）")
    c.add_argument("--execute", action="store_true", help="真删（缺省 dry-run 只打印计划）")

    r = sub.add_parser("retired", help="B14/P0-2：清理退役镜像遗留 tag（默认 smoke；dry-run 默认）")
    r.add_argument("--names", default="", help="退役镜像名覆盖（逗号分隔；缺省从 config.yaml retired_images）")
    r.add_argument("--execute", action="store_true", help="真删（缺省 dry-run 只打印计划）")

    args = p.parse_args(argv)
    if args.cmd == "history":
        cleanup_history(keep=args.keep, dry_run=not args.execute)
    elif args.cmd == "ci-tags":
        cleanup_ci_tags(keep=args.keep, dry_run=not args.execute)
    elif args.cmd == "retired":
        names = [x.strip() for x in args.names.split(",") if x.strip()] or None
        cleanup_retired(dry_run=not args.execute, retired=names)
    else:
        if not getattr(args, "group", None):
            p.error("after-build 必须指定 --image（或 --group）")
        cleanup_after_build(args.group, keep=args.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
